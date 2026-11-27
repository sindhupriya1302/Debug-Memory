import time
import uuid
import logging
from typing import List, Optional
from fastapi import APIRouter, HTTPException, Query
from app.schemas.incident import (
    DiagnoseRequest, DiagnoseResponse,
    FollowUpRequest, FollowUpResponse,
    IncidentSummary, UpvoteResponse,
    FixResolution
)
from app.services.embeddings import TraceNormalizer, EmbeddingService
from app.services.cache import SemanticCache
from app.services.retrieval import HybridRetrievalEngine
from app.services.agent import DebugAgent

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["DebugMemory"])

# Singleton services instances
embedding_service = EmbeddingService(dimension=1536)
semantic_cache = SemanticCache()
hybrid_engine = HybridRetrievalEngine()
debug_agent = DebugAgent()

# In-memory storage for active session tracking & dashboard records
incidents_db = {}
fixes_db = {}
sessions_db = {}

@router.post("/diagnose", response_model=DiagnoseResponse)
async def diagnose_incident(req: DiagnoseRequest):
    """
    Main Ingestion & Diagnosis Pipeline:
    1. Normalize trace (strip memory addresses, timestamps, home paths)
    2. Generate vector embedding (1536-dim)
    3. Redis Semantic Cache Check (>= 0.96 similarity & matching runtime) -> < 50ms
    4. In-memory hybrid retrieval (PostgreSQL query integration is pending)
    5. Novel Error: Rule-based diagnosis agent with strict FixResolution
    6. Persist to DB and update cache
    """
    start_time = time.perf_counter()
    
    # 1. Normalize Trace & Extract Error Type
    normalized_trace = TraceNormalizer.normalize(req.raw_stack_trace)
    error_type = TraceNormalizer.extract_error_type(req.raw_stack_trace)
    
    # 2. Embedding
    query_embedding = embedding_service.get_embedding(normalized_trace)
    
    incident_id = str(uuid.uuid4())
    runtime = req.environment.runtime_name
    
    # 3. Step 1: Redis Semantic Cache Check
    cache_hit = await semantic_cache.get_cached_fix(runtime, query_embedding)
    if cache_hit:
        cached_fix, sim, _cached_incident_id = cache_hit
        latency_ms = (time.perf_counter() - start_time) * 1000.0
        logger.info(f"[CACHE HIT] Returning verified fix in {latency_ms:.2f}ms (similarity: {sim:.3f})")
        
        # Save incident record for traceability
        cached_fix_id = str(uuid.uuid4())
        fixes_db[cached_fix_id] = {
            "fix_id": cached_fix_id,
            "incident_id": incident_id,
            "source": "cache",
            "fix": cached_fix,
            "upvotes": 0,
            "is_verified": False
        }
        incidents_db[incident_id] = {
            "incident_id": incident_id,
            "command": req.command,
            "exit_code": req.exit_code,
            "error_type": error_type,
            "raw_stack_trace": req.raw_stack_trace,
            "normalized_trace": normalized_trace,
            "environment": req.environment.model_dump(),
            "git_context": req.git_context,
            "created_at": time.time(),
            "fix_id": cached_fix_id,
            "source": "cache",
            "fix": cached_fix
        }
        
        return DiagnoseResponse(
            incident_id=incident_id,
            fix_id=cached_fix_id,
            source="cache",
            latency_ms=round(latency_ms, 2),
            fix=cached_fix
        )

    # 4. Step 2: PostgreSQL Hybrid Retrieval Check
    hybrid_hit = await hybrid_engine.search(
        normalized_trace=normalized_trace,
        error_type=error_type,
        query_embedding=query_embedding,
        environment=req.environment
    )
    if hybrid_hit:
        retrieved_fix, fused_score, past_id = hybrid_hit
        latency_ms = (time.perf_counter() - start_time) * 1000.0
        logger.info(f"[HYBRID RETRIEVAL HIT] Found past fix (score: {fused_score:.3f})")
        
        # Warm the semantic cache
        await semantic_cache.store_fix(runtime, incident_id, query_embedding, retrieved_fix)
        
        fix_id = str(uuid.uuid4())
        fixes_db[fix_id] = {
            "fix_id": fix_id,
            "incident_id": incident_id,
            "source": "database_hybrid",
            "fix": retrieved_fix,
            "upvotes": 1,
            "is_verified": True
        }
        
        incidents_db[incident_id] = {
            "incident_id": incident_id,
            "command": req.command,
            "exit_code": req.exit_code,
            "error_type": error_type,
            "raw_stack_trace": req.raw_stack_trace,
            "normalized_trace": normalized_trace,
            "environment": req.environment.model_dump(),
            "git_context": req.git_context,
            "created_at": time.time(),
            "fix_id": fix_id,
            "source": "database_hybrid",
            "fix": retrieved_fix
        }
        
        return DiagnoseResponse(
            incident_id=incident_id,
            fix_id=fix_id,
            source="database_hybrid",
            latency_ms=round(latency_ms, 2),
            fix=retrieved_fix
        )

    # 5. Step 3: Novel Error -> Stateful Tool-Calling Agent
    logger.info("[CACHE/RETRIEVAL MISS] Invoking rule-based diagnosis agent for novel diagnosis")
    agent_fix = await debug_agent.diagnose(
        command=req.command,
        exit_code=req.exit_code,
        error_type=error_type,
        normalized_trace=normalized_trace,
        environment=req.environment,
        git_context=req.git_context or {}
    )
    
    latency_ms = (time.perf_counter() - start_time) * 1000.0
    
    # 6. Persist Incident & Fix
    fix_id = str(uuid.uuid4())
    fixes_db[fix_id] = {
        "fix_id": fix_id,
        "incident_id": incident_id,
        "source": "agent",
        "fix": agent_fix,
        "upvotes": 0,
        "is_verified": False
    }
    
    record = {
        "incident_id": incident_id,
        "command": req.command,
        "exit_code": req.exit_code,
        "error_type": error_type,
        "raw_stack_trace": req.raw_stack_trace,
        "normalized_trace": normalized_trace,
        "embedding": query_embedding,
        "environment": req.environment.model_dump(),
        "git_context": req.git_context,
        "created_at": time.time(),
        "fix_id": fix_id,
        "source": "agent",
        "fix": agent_fix,
        "upvotes": 0,
        "is_verified": False
    }
    incidents_db[incident_id] = record
    
    # Seed hybrid engine so future similar queries find this fix
    hybrid_engine.seed_in_memory_record(record)
    
    # Cache in Redis
    await semantic_cache.store_fix(runtime, incident_id, query_embedding, agent_fix)
    
    return DiagnoseResponse(
        incident_id=incident_id,
        fix_id=fix_id,
        source="agent",
        latency_ms=round(latency_ms, 2),
        fix=agent_fix
    )

@router.post("/sessions/{incident_id}/ask", response_model=FollowUpResponse)
async def ask_followup(incident_id: str, req: FollowUpRequest):
    """Multi-turn debugging turn connected to a past incident."""
    incident = incidents_db.get(incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")
        
    session_id = sessions_db.get(incident_id, {}).get("session_id", str(uuid.uuid4()))
    reply = await debug_agent.multi_turn_reply(incident, req.message)
    
    if incident_id not in sessions_db:
        sessions_db[incident_id] = {
            "session_id": session_id,
            "incident_id": incident_id,
            "turns": []
        }
    sessions_db[incident_id]["turns"].append({"user": req.message, "agent": reply})
    
    return FollowUpResponse(
        incident_id=incident_id,
        session_id=session_id,
        reply=reply,
        suggested_fix=incident.get("fix")
    )

@router.get("/incidents", response_model=List[IncidentSummary])
async def list_incidents(
    runtime: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=100)
):
    """Paginated incident and fix feed for the web dashboard."""
    results = []
    for inc in list(incidents_db.values())[-limit:]:
        env = inc.get("environment", {})
        if runtime and env.get("runtime_name", "").lower() != runtime.lower():
            continue
            
        fix_id = inc.get("fix_id")
        fix_info = fixes_db.get(fix_id, {})
        
        results.append(IncidentSummary(
            incident_id=inc["incident_id"],
            command=inc["command"],
            exit_code=inc["exit_code"],
            error_type=inc["error_type"],
            os_name=env.get("os_name", "Linux"),
            runtime_name=env.get("runtime_name", "Unknown"),
            runtime_version=env.get("runtime_version", "1.0"),
            created_at=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(inc.get("created_at", time.time()))),
            fix_count=1 if fix_id else 0,
            latest_fix=inc.get("fix"),
            upvotes=fix_info.get("upvotes", 0),
            is_verified=fix_info.get("is_verified", False)
        ))
    return results

@router.post("/fixes/{fix_id}/upvote", response_model=UpvoteResponse)
async def upvote_fix(fix_id: str):
    """Mark a fix as verified and increment its ranking upvotes."""
    if fix_id not in fixes_db:
        # Check if it was an incident_id reference
        found_fix = None
        for f in fixes_db.values():
            if f.get("incident_id") == fix_id:
                found_fix = f
                break
        if not found_fix:
            raise HTTPException(status_code=404, detail="Fix not found")
        fix_record = found_fix
    else:
        fix_record = fixes_db[fix_id]

    fix_record["upvotes"] = fix_record.get("upvotes", 0) + 1
    fix_record["is_verified"] = True

    # Also update incident record
    inc_id = fix_record.get("incident_id")
    if inc_id in incidents_db:
        incidents_db[inc_id]["upvotes"] = fix_record["upvotes"]
        incidents_db[inc_id]["is_verified"] = True

    return UpvoteResponse(
        fix_id=fix_record.get("fix_id", fix_id),
        upvotes=fix_record["upvotes"],
        is_verified=True,
        message="Fix successfully verified and upvoted! Future hybrid rankings will prioritize this solution."
    )
