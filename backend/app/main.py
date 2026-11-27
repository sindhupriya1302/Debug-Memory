import logging
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.v1.routes import router as api_v1_router
from app.api.v1.routes import semantic_cache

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
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_v1_router)


@app.on_event("startup")
async def connect_redis():
    """Use Redis when configured and reachable; otherwise keep the in-memory cache."""
    global redis_client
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


@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "service": "DebugMemory Backend",
        "semantic_cache": "redis" if redis_client is not None else "in-memory",
        "hybrid_retrieval": "in-memory (PostgreSQL integration pending)"
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
