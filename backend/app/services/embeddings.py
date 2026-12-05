import re
import hashlib
import logging
import asyncio
import numpy as np
from typing import List
import httpx
from app.core.config import settings

logger = logging.getLogger(__name__)

class TraceNormalizer:
    r"""
    Normalizes stack traces to ensure deterministic semantic matching.
    Strips ephemeral metadata:
    - Memory addresses (e.g., 0x7ffd582a, 0x00007ff819a3b000)
    - Timestamps (e.g., 2026-11-23 23:45:12, ISO8601 strings)
    - File system user home directories (e.g., /home/username/, C:\Users\Username\)
    - Ephemeral line/column number variations where appropriate
    """
    
    @staticmethod
    def normalize(trace: str) -> str:
        if not trace:
            return ""
        
        normalized = trace
        
        # 1. Strip Memory Addresses (0x[0-9a-fA-F]+)
        normalized = re.sub(r'0x[0-9a-fA-F]{4,16}', '<HEX_ADDR>', normalized)
        
        # 2. Strip Timestamps (ISO8601, standard datetime, bracketed logs)
        normalized = re.sub(r'\d{4}-\d{2}-\d{2}[T\s]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?', '<TIMESTAMP>', normalized)
        normalized = re.sub(r'\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{1,2}\s+\d{2}:\d{2}:\d{2}\b', '<TIMESTAMP>', normalized)
        
        # 3. Strip User home directories (POSIX & Windows)
        normalized = re.sub(r'(?:/home|/Users)/[a-zA-Z0-9._-]+', '<HOME_DIR>', normalized)
        normalized = re.sub(r'[A-Za-z]:\\Users\\[a-zA-Z0-9._-]+', '<HOME_DIR>', normalized)
        
        # 4. Strip ephemeral process/PID markers (e.g. pid: 12345 or [pid 12345])
        normalized = re.sub(r'\b(?:pid|PID|process)\s*[:=]?\s*\d+\b', 'pid:<PID>', normalized)
        
        # 5. Clean up multiple whitespaces
        normalized = re.sub(r'[ \t]+', ' ', normalized)
        lines = [line.strip() for line in normalized.splitlines() if line.strip()]
        return "\n".join(lines)

    @staticmethod
    def extract_error_type(trace: str) -> str:
        """Heuristically extract primary error type (e.g., ModuleNotFoundError, SEGFAULT, ConnectionRefusedError)."""
        if not trace:
            return "UnknownError"
            
        # Common language patterns
        patterns = [
            r'([A-Za-z0-9_]+Error):',
            r'([A-Za-z0-9_]+Exception):',
            r'(Segmentation fault|SIGSEGV|SIGABRT|Bus error)',
            r'(Undefined reference|fatal error|cannot find -l[a-zA-Z0-9_]+)',
            r'(NullPointerException|ClassNotFoundException|SQLException)',
            r'([A-Za-z0-9_]+Violation):',
            r'(error\[E\d+\])', # Rust
        ]
        
        for pat in patterns:
            match = re.search(pat, trace)
            if match:
                return match.group(1)
                
        # Fallback to first line or generic
        first_line = trace.strip().splitlines()[-1] if trace.strip() else ""
        if len(first_line) < 40 and any(kw in first_line.lower() for kw in ["error", "fatal", "failed", "exception"]):
            return first_line
            
        return "RuntimeIncident"


class EmbeddingService:
    """
    Generates deterministic 1536-dimensional embeddings for stack traces.
    Uses token hashing with feature binning & normalization when running offline/local,
    matching dimensions with OpenAI / standard vector models (1536 dim).
    """
    def __init__(self, dimension: int = 1536):
        self.dimension = dimension

    def get_embedding(self, text: str) -> List[float]:
        # High quality deterministic hashing into a unit vector
        vec = np.zeros(self.dimension, dtype=np.float32)
        words = re.findall(r'\b[A-Za-z_][A-Za-z0-9_]*\b', text.lower())
        
        if not words:
            vec[0] = 1.0
            return vec.tolist()
            
        for i, word in enumerate(words):
            # n-gram contextual weight
            digest = hashlib.blake2b(word.encode("utf-8"), digest_size=8).digest()
            h = int.from_bytes(digest, "big", signed=False)
            idx1 = h % self.dimension
            idx2 = (h >> 16) % self.dimension
            sign1 = 1.0 if (h & 1) else -1.0
            sign2 = 1.0 if (h & 2) else -1.0
            weight = 1.0 + (1.0 / (i + 1))
            vec[idx1] += sign1 * weight
            vec[idx2] += sign2 * (weight * 0.5)

        # Normalize to unit length (for cosine distance)
        norm = np.linalg.norm(vec)
        if norm > 0:
            vec = vec / norm
        return vec.tolist()

    async def get_embedding_async(self, text: str) -> tuple[List[float], str]:
        """Use provider embeddings when configured; fall back to deterministic local vectors."""
        provider = settings.LLM_PROVIDER.strip().lower()
        timeout = httpx.Timeout(settings.LLM_TIMEOUT_SECONDS)
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                if provider == "openai" and settings.OPENAI_API_KEY:
                    model = "text-embedding-3-small"
                    response = await client.post(
                        "https://api.openai.com/v1/embeddings",
                        headers={"Authorization": f"Bearer {settings.OPENAI_API_KEY}"},
                        json={"model": model, "input": text[:24000], "dimensions": self.dimension},
                    )
                    response.raise_for_status()
                    values = response.json()["data"][0]["embedding"]
                    if len(values) == self.dimension:
                        return values, f"openai:{model}:{self.dimension}"
                elif provider == "gemini" and settings.GEMINI_API_KEY:
                    model = "gemini-embedding-001"
                    response = None
                    for attempt in range(3):
                        response = await client.post(
                        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:embedContent",
                        headers={"x-goog-api-key": settings.GEMINI_API_KEY},
                        json={"model": f"models/{model}",
                              "content": {"parts": [{"text": text[:24000]}]},
                              "taskType": "SEMANTIC_SIMILARITY",
                              "outputDimensionality": self.dimension},
                        )
                        if response.status_code not in {429, 500, 502, 503, 504} or attempt == 2:
                            break
                        await asyncio.sleep(0.75 * (attempt + 1))
                    assert response is not None
                    response.raise_for_status()
                    values = response.json()["embedding"]["values"]
                    if len(values) == self.dimension:
                        return values, f"gemini:{model}:{self.dimension}"
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
            logger.warning("Embedding API failed; using local token-hash embeddings: %s", exc)
        return self.get_embedding(text), "hashing-v1"

    @staticmethod
    def cosine_similarity(v1: List[float], v2: List[float]) -> float:
        a = np.array(v1, dtype=np.float32)
        b = np.array(v2, dtype=np.float32)
        norm_a = np.linalg.norm(a)
        norm_b = np.linalg.norm(b)
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return float(np.dot(a, b) / (norm_a * norm_b))
