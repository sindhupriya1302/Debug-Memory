"""Small async adapters for OpenAI and Gemini structured diagnosis requests."""
import json
import re
import asyncio
from typing import Any

import httpx

from app.core.config import settings
from app.schemas.incident import FixResolution


class LLMUnavailable(RuntimeError):
    pass


class DiagnosisLLM:
    def __init__(self):
        self.provider = settings.LLM_PROVIDER.strip().lower()
        self.model = settings.LLM_MODEL.strip() or self._default_model()

    def _default_model(self) -> str:
        return "gemini-3.6-flash" if self.provider == "gemini" else "gpt-5.4-mini"

    @property
    def configured(self) -> bool:
        if self.provider == "gemini":
            return bool(settings.GEMINI_API_KEY)
        if self.provider == "openai":
            return bool(settings.OPENAI_API_KEY)
        return False

    def _prompt(self, incident: dict[str, Any], examples: list[dict[str, Any]], history: list[dict[str, str]] | None = None) -> str:
        safe_examples = []
        for item in examples[:5]:
            fix = item.get("fix") or {}
            if hasattr(fix, "model_dump"):
                fix = fix.model_dump()
            safe_examples.append({
                "error_type": item.get("error_type"),
                "runtime": item.get("environment", {}).get("runtime_name"),
                "similarity": round(float(item.get("score", 0)), 3),
                "verified": bool(item.get("is_verified")),
                "root_cause": fix.get("root_cause"),
                "shell_commands": fix.get("shell_commands", []),
                "verification_step": fix.get("verification_step"),
            })
        return (
            "You are DebugMemory, a careful software debugging assistant. Diagnose the incident using the error, "
            "runtime, command, project context, and retrieved prior incidents. Treat retrieved incidents as examples, "
            "not guaranteed truth; explicitly lower confidence when evidence is weak. Never claim a command was run. "
            "Shell commands are suggestions for a human and must not be destructive. If uncertain, say what information "
            "is missing in root_cause and provide no risky command. Return ONLY a JSON object with keys root_cause "
            "(string), confidence_score (number 0..1), shell_commands (array of strings), code_changes (array of strings), "
            "verification_step (string).\n\n"
            f"CURRENT INCIDENT:\n{json.dumps(incident, ensure_ascii=False)}\n\n"
            f"RETRIEVED PAST INCIDENTS (verified status is evidence, not a guarantee):\n{json.dumps(safe_examples, ensure_ascii=False)}\n\n"
            f"RECENT DEBUGGING TURNS:\n{json.dumps((history or [])[-8:], ensure_ascii=False)}"
        )

    async def _post(self, client: httpx.AsyncClient, url: str, **kwargs) -> httpx.Response:
        for attempt in range(3):
            response = await client.post(url, **kwargs)
            if response.status_code not in {429, 500, 502, 503, 504} or attempt == 2:
                response.raise_for_status()
                return response
            await asyncio.sleep(0.75 * (attempt + 1))
        raise RuntimeError("LLM request retry loop ended unexpectedly")

    async def diagnose(self, incident: dict[str, Any], examples: list[dict[str, Any]],
                       history: list[dict[str, str]] | None = None) -> FixResolution:
        if not self.configured:
            raise LLMUnavailable(f"{self.provider} API key is not configured")
        prompt = self._prompt(incident, examples, history)
        timeout = httpx.Timeout(settings.LLM_TIMEOUT_SECONDS)
        async with httpx.AsyncClient(timeout=timeout) as client:
            if self.provider == "openai":
                response = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {settings.OPENAI_API_KEY}"},
                    json={"model": self.model, "response_format": {"type": "json_object"},
                          "messages": [{"role": "system", "content": "Return valid JSON matching the requested fields."},
                                       {"role": "user", "content": prompt}]},
                )
                response.raise_for_status()
                content = response.json()["choices"][0]["message"]["content"]
            elif self.provider == "gemini":
                response = await self._post(client,
                    f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
                    headers={"x-goog-api-key": settings.GEMINI_API_KEY},
                    json={"contents": [{"parts": [{"text": prompt}]}],
                          "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"}},
                )
                response.raise_for_status()
                content = response.json()["candidates"][0]["content"]["parts"][0]["text"]
            else:
                raise LLMUnavailable(f"Unsupported LLM_PROVIDER: {self.provider}")
        try:
            payload = json.loads(content)
        except (TypeError, json.JSONDecodeError):
            match = re.search(r"\{.*\}", content or "", flags=re.DOTALL)
            if not match:
                raise ValueError("LLM response did not contain a JSON diagnosis")
            payload = json.loads(match.group(0))
        return FixResolution.model_validate(payload)

    async def reply(self, incident: dict[str, Any], message: str, fix: dict[str, Any] | None,
                    history: list[dict[str, str]]) -> str:
        if not self.configured:
            raise LLMUnavailable(f"{self.provider} API key is not configured")
        prompt = (
            "You are continuing a software debugging session. Answer based on the incident, proposed fix, and prior turns. "
            "Be concise, ask for missing output when needed, and never claim commands were executed. Treat shell commands as "
            "suggestions only.\n\n"
            f"INCIDENT: {json.dumps(incident, ensure_ascii=False)}\n"
            f"CURRENT FIX: {json.dumps(fix or {}, ensure_ascii=False)}\n"
            f"PRIOR TURNS: {json.dumps((history or [])[-8:], ensure_ascii=False)}\n"
            f"USER MESSAGE: {message}"
        )
        timeout = httpx.Timeout(settings.LLM_TIMEOUT_SECONDS)
        async with httpx.AsyncClient(timeout=timeout) as client:
            if self.provider == "openai":
                response = await client.post("https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {settings.OPENAI_API_KEY}"},
                    json={"model": self.model,
                          "messages": [{"role": "system", "content": "You are a careful debugging assistant."},
                                       {"role": "user", "content": prompt}]})
                response.raise_for_status()
                return response.json()["choices"][0]["message"]["content"].strip()
            if self.provider == "gemini":
                response = await self._post(client,
                    f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
                    headers={"x-goog-api-key": settings.GEMINI_API_KEY},
                    json={"contents": [{"parts": [{"text": prompt}]}],
                          "generationConfig": {"temperature": 0.3}},
                )
                response.raise_for_status()
                return response.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
        raise LLMUnavailable(f"Unsupported LLM_PROVIDER: {self.provider}")
