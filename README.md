# DebugMemory

DebugMemory captures failed commands, creates a structured diagnosis, and keeps incidents, fixes, verification votes, and follow-up turns in persistent storage. The browser dashboard and `dm` CLI use the same API.

## Run locally

Requirements: Python 3.10+ and Node.js 20+.

```powershell
python -m pip install -e .
python -m pip install -r backend/requirements.txt
cd backend
python -m uvicorn app.main:app --reload --port 8000
```

In another terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:3000. The local API uses `backend/debugmemory.db` (SQLite) by default, so it works without Docker, PostgreSQL, Redis, or an LLM key. The API docs are at http://localhost:8000/docs. Run a failure through the CLI with `dm run -- python app.py`; use `dm verify <incident-or-fix-id>` and `dm ask <incident-id> "what happened after trying the fix?"` to continue the same flow.

## Run with PostgreSQL and Redis

```powershell
docker compose up --build
```

The dashboard is at http://localhost:3000 and the API at http://localhost:8000. Compose uses PostgreSQL with pgvector for indexed nearest-neighbor candidate search and Redis for the optional semantic cache. If Redis is unavailable, the API remains usable and reports the in-memory cache status. The API runs additive schema updates on startup for fields introduced by this version.

Copy `backend/.env.example` to `backend/.env`, then set an API key to enable model-backed diagnosis. Choose `LLM_PROVIDER=openai` with `OPENAI_API_KEY`, or `LLM_PROVIDER=gemini` with `GEMINI_API_KEY`; `LLM_MODEL` can override the default model for that provider. Settings can also be supplied as environment variables. Without a key, the local rule-based fallback remains available. `DATABASE_URL` defaults to SQLite locally and is set to PostgreSQL by Compose.

## How diagnosis works

The API normalizes a trace and checks a runtime-scoped semantic cache. With a provider key configured, it gets a 1536-dimensional embedding from OpenAI or Gemini; otherwise it uses deterministic local token hashing. The embedding model is stored with the incident, and retrieval/cache comparisons never mix incompatible embedding spaces. Only user-verified fixes enter the cache for direct reuse. On a cache miss, it retrieves similar persisted incidents; a high-confidence verified database match can be reused, while other retrieved examples are sent to the configured LLM as RAG context. The LLM returns a structured diagnosis validated with Pydantic. If no key is configured or a provider call fails, the local rule-based agent remains as a fallback. Follow-up questions use the same configured provider when available. Suggested commands are displayed for a person to review and are never executed by the backend.

API routes include `POST /api/v1/diagnose`, `GET /api/v1/incidents`, `GET /api/v1/incidents/{id}`, `POST /api/v1/sessions/{id}/ask`, `POST /api/v1/fixes/{id}/upvote`, and `GET /health`.

## Evaluation

Run `python evals/run_evals.py` from the repository root. This benchmark covers the current in-process normalizer, cache, ranker, and rule-based agent. Its “tool selection” result checks dataset labels, so it is not a measure of live tool choice or production diagnosis quality.
