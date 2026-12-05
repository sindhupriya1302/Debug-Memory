import json
import logging
from typing import Optional, Tuple, List
from app.schemas.incident import FixResolution
from app.services.embeddings import EmbeddingService

logger = logging.getLogger(__name__)

class SemanticCache:
    """
    Redis Semantic Cache Layer:
    Stores normalized trace embeddings alongside serialized FixResolution payloads.
    Performs fast cosine similarity comparison scoped by runtime (python, cpp, docker, sql)
    to serve recurring errors in < 50ms without LLM latency or API cost.
    """
    def __init__(self, redis_client=None, similarity_threshold: float = 0.96):
        self.redis = redis_client
        self.similarity_threshold = similarity_threshold
        # In-memory fallback if Redis is unavailable or in offline/test mode
        self._memory_cache = {}

    def _get_key(self, runtime: str) -> str:
        return f"debugmemory:cache:{runtime.lower()}"

    async def get_cached_fix(
        self, 
        runtime: str, 
        query_embedding: List[float],
        embedding_model: str = "hashing-v1",
    ) -> Optional[Tuple[FixResolution, float, str]]:
        """
        Scan cache entries for the given runtime and return hit if cosine similarity >= threshold.
        Returns: Tuple of (FixResolution, similarity, cached_incident_id) or None
        """
        runtime_key = runtime.lower()

        # Check in-memory store (or Redis if connected)
        items = []
        if self.redis:
            try:
                raw_keys = await self.redis.keys(f"{self._get_key(runtime_key)}:*")
                for k in raw_keys:
                    val = await self.redis.get(k)
                    if val:
                        items.append(json.loads(val))
            except Exception as e:
                logger.warning(f"Redis lookup failed, falling back to local memory: {e}")
                items = self._memory_cache.get(runtime_key, [])
        else:
            items = self._memory_cache.get(runtime_key, [])

        best_sim = -1.0
        best_hit = None

        for item in items:
            cached_emb = item.get("embedding")
            if (not cached_emb or not item.get("verified", False)
                    or item.get("embedding_model", "hashing-v1") != embedding_model):
                continue
            sim = EmbeddingService.cosine_similarity(query_embedding, cached_emb)
            if sim > best_sim:
                best_sim = sim
                best_hit = item

        if best_hit and best_sim >= self.similarity_threshold:
            fix_dict = best_hit["fix"]
            return FixResolution(**fix_dict), best_sim, best_hit.get("incident_id", "cached")

        return None

    async def store_fix(
        self, 
        runtime: str, 
        incident_id: str, 
        embedding: List[float], 
        fix: FixResolution,
        verified: bool = False,
        embedding_model: str = "hashing-v1",
    ):
        """Store embedding and resolution payload scoped by runtime."""
        runtime_key = runtime.lower()
        payload = {
            "incident_id": incident_id,
            "runtime": runtime_key,
            "embedding": embedding,
            "fix": fix.model_dump(),
            "verified": verified,
            "embedding_model": embedding_model,
        }

        if self.redis:
            try:
                key = f"{self._get_key(runtime_key)}:{incident_id}"
                await self.redis.set(key, json.dumps(payload), ex=86400 * 7) # 7 days TTL
            except Exception as e:
                logger.warning(f"Redis store failed, saving to local memory: {e}")

        # Always update memory cache for robustness
        if runtime_key not in self._memory_cache:
            self._memory_cache[runtime_key] = []
        self._memory_cache[runtime_key].append(payload)
