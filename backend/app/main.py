import logging
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.db import engine
from app.models.db_models import Base
from app.core.config import settings
from sqlalchemy import event
from pgvector.asyncpg import register_vector
from app.api.v1.routes import router as api_v1_router
from app.api.v1.routes import semantic_cache, diagnosis_llm

logger = logging.getLogger(__name__)
try:
    from redis.asyncio import Redis
except ImportError:  # Allows local/offline operation without the optional Redis client.
    Redis = None

redis_client = None

app = FastAPI(
    title="DebugMemory API",
    description="Context-Aware Terminal & Stack-Trace Incident Resolution Service",
    version="1.0.0"
)

# Enable CORS for local Vite dashboard & CLI clients
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.API_CORS_ORIGINS.split(",") if origin.strip()],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_v1_router)


@event.listens_for(engine.sync_engine, "connect")
def register_pgvector(dbapi_connection, connection_record):
    if engine.url.get_backend_name() == "postgresql":
        dbapi_connection.run_async(register_vector)


@app.on_event("startup")
async def connect_redis():
    """Use Redis when configured and reachable; otherwise keep the in-memory cache."""
    global redis_client
    if settings.AUTO_CREATE_TABLES:
        async with engine.begin() as conn:
            if engine.url.get_backend_name() == "postgresql":
                await conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
            await conn.run_sync(Base.metadata.create_all)
            if engine.url.get_backend_name() == "postgresql":
                await conn.exec_driver_sql("ALTER TABLE incidents ADD COLUMN IF NOT EXISTS source VARCHAR(50) NOT NULL DEFAULT 'agent'")
                await conn.exec_driver_sql("ALTER TABLE incidents ADD COLUMN IF NOT EXISTS latest_fix_id UUID")
                await conn.exec_driver_sql("ALTER TABLE incidents ADD COLUMN IF NOT EXISTS diagnosis_metadata JSONB NOT NULL DEFAULT '{}'::jsonb")
                await conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS idx_incidents_latest_fix_id ON incidents (latest_fix_id)")
            else:
                def add_sqlite_columns(sync_conn):
                    from sqlalchemy import inspect
                    columns = {column["name"] for column in inspect(sync_conn).get_columns("incidents")}
                    additions = {
                        "source": "VARCHAR(50) NOT NULL DEFAULT 'agent'",
                        "latest_fix_id": "CHAR(32)",
                        "diagnosis_metadata": "JSON NOT NULL DEFAULT '{}'",
                    }
                    for column, definition in additions.items():
                        if column not in columns:
                            sync_conn.exec_driver_sql(f"ALTER TABLE incidents ADD COLUMN {column} {definition}")
                await conn.run_sync(add_sqlite_columns)
    if Redis is None:
        logger.warning("Redis client is not installed; using in-memory semantic cache")
        return
    try:
        redis_client = Redis.from_url(
            os.getenv("REDIS_URL", "redis://localhost:6379/0"),
            decode_responses=True,
        )
        await redis_client.ping()
        semantic_cache.redis = redis_client
        logger.info("Connected semantic cache to Redis")
    except Exception as exc:
        logger.warning("Redis unavailable; using in-memory semantic cache: %s", exc)
        if redis_client is not None:
            await redis_client.aclose()
        redis_client = None
        semantic_cache.redis = None


@app.on_event("shutdown")
async def close_redis():
    global redis_client
    if redis_client is not None:
        await redis_client.aclose()
        redis_client = None
        semantic_cache.redis = None
    await engine.dispose()


@app.get("/health")
async def health_check():
    from sqlalchemy import text
    from app.db import SessionLocal
    try:
        async with SessionLocal() as session:
            await session.execute(text("SELECT 1"))
        database = "connected"
        status = "healthy"
    except Exception as exc:
        logger.warning("Database health check failed: %s", exc)
        database = "unavailable"
        status = "degraded"
    return {"status": status, "service": "DebugMemory API", "database": database,
            "semantic_cache": "redis" if redis_client is not None else "in-memory",
            "hybrid_retrieval": "database-backed",
            "llm": "configured" if diagnosis_llm.configured else "fallback",
            "llm_provider": settings.LLM_PROVIDER}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
