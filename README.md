# DebugMemory — Context-Aware Terminal & Stack-Trace Incident Resolution Agent

**DebugMemory** is a developer-platform prototype designed to reduce repeated debugging work. It intercepts failed terminal commands, normalizes and embeds stack traces, deduplicates errors via a sub-50ms Redis-compatible semantic cache (in-memory fallback by default), uses an in-memory hybrid retrieval fallback, and runs a rule-based diagnosis agent with strict Pydantic v2 structured outputs.

---

## 📁 Project Architecture & Folder Structure

```
DebugMemory/
├── docker-compose.yml              # PostgreSQL (pgvector 16), Redis 7, FastAPI Backend, React Frontend
├── init.sql                        # DDL with pgvector HNSW index, tsvector full-text index & tables
├── pyproject.toml                  # dm CLI tool packaging & entrypoints
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   └── app/
│       ├── main.py                 # FastAPI application entrypoint & middleware
│       ├── api/v1/routes.py        # /diagnose, /sessions/{id}/ask, /incidents, /fixes/{id}/upvote
│       ├── core/config.py          # Settings & environment configurations
│       ├── models/db_models.py     # SQLAlchemy 2.0 relational & vector models
│       ├── schemas/incident.py     # Pydantic v2 FixResolution strict output contracts
│       └── services/
│           ├── embeddings.py       # Regex trace normalizer (strips hex, timestamps, homes) & vectorizer
│           ├── cache.py            # Redis-compatible semantic cache (in-memory fallback by default) with scoped cosine similarity (>= 0.96)
│           ├── retrieval.py        # In-memory hybrid ranking (PostgreSQL query integration is pending)
│           └── agent.py            # Rule-based diagnosis with local knowledge tools (no live LLM calls)
├── cli/
│   └── dm/
│       ├── main.py                 # Typer + Rich CLI (`dm run`, `dm verify`, `dm ask`)
│       └── context.py              # Environment detector & Git status/diff extractor
├── evals/
│   ├── dataset.json                # 30-case benchmark (Python, C++, Docker, SQL)
│   └── run_evals.py                # Automated evaluation suite verifying metrics
└── frontend/
    ├── Dockerfile
    ├── index.html
    ├── package.json
    ├── vite.config.js
    └── src/
        └── main.jsx                # React 18 + Tailwind incident dashboard & upvote UI
```

---

## 🚀 Quickstart

### 1. Start Services via Docker Compose
```bash
docker compose up -d
```
- **Backend API**: `http://localhost:8000/docs`
- **Dashboard UI**: `http://localhost:3000`
- **Postgres (pgvector)**: `localhost:5432`
- **Redis Cache**: `localhost:6379`

### 2. Install & Use the Terminal CLI (`dm`)
```bash
pip install -e .
```
- **Intercept terminal crashes**:
  ```bash
  dm run -- python app.py
  ```
- **Upvote and verify a working fix**:
  ```bash
  dm verify <incident_id_or_fix_id>
  ```
- **Continue a stateful debugging session**:
  ```bash
  dm ask <incident_id> "The port is still busy after stopping container, what next?"
  ```

---

## Current implementation status

- Redis is connected at backend startup when reachable; otherwise the semantic cache falls back to process-local memory.
- Incident, fix, and session records are currently stored in process memory. They are lost when the backend restarts.
- `init.sql` provisions PostgreSQL/pgvector tables and indexes, but the API does not yet persist to or query PostgreSQL.
- Diagnosis is rule-based; `GEMINI_API_KEY` and `OPENAI_API_KEY` are configuration placeholders, not active LLM integrations.
- The frontend includes demo incidents and sample incident records when the API has no records; those are illustrative, not production telemetry.

## 📊 Evaluation & Benchmark Targets
Run the 30-case benchmark:
```bash
python evals/run_evals.py
```
- **Pydantic Schema Pass Rate**: target 100% (run the benchmark to measure)
- **Tool-Selection Accuracy**: > 90% (the current benchmark's tool metric is a dataset-label check, not measured runtime tool selection)
- **Hybrid Retrieval Recall / MRR**: > 0.85
- **Semantic Cache Hit Latency**: < 50ms
