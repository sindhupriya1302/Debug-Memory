import time
import uuid
import logging
import httpx
import re
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, desc, func, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models.db_models import EnvironmentModel, IncidentModel, ResolvedFixModel, AgentSessionModel
from app.schemas.incident import (
    DiagnoseRequest, DiagnoseResponse, FollowUpRequest, FollowUpResponse,
    IncidentSummary, IncidentDetail, UpvoteResponse, FixResolution, HealthResponse,
)
from app.services.embeddings import TraceNormalizer, EmbeddingService
from app.services.cache import SemanticCache
from app.services.retrieval import HybridRetrievalEngine
from app.services.agent import DebugAgent
from app.services.llm import DiagnosisLLM
from app.core.config import settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["DebugMemory"])
embedding_service = EmbeddingService(dimension=1536)
semantic_cache = SemanticCache(similarity_threshold=settings.CACHE_SIMILARITY_THRESHOLD)
hybrid_engine = HybridRetrievalEngine(confidence_cutoff=settings.HYBRID_CONFIDENCE_THRESHOLD)
debug_agent = DebugAgent()
diagnosis_llm = DiagnosisLLM()


def _safe_provider_error(exc: Exception) -> str:
    message = str(exc)
    for secret in (settings.OPENAI_API_KEY, settings.GEMINI_API_KEY):
        if secret:
            message = message.replace(secret, "[redacted]")
    message = re.sub(r"([?&](?:key|api_key)=)[^&\s]+", r"\1[redacted]", message, flags=re.IGNORECASE)
    return message[:500]


def _fix(row: ResolvedFixModel) -> FixResolution:
    return FixResolution(root_cause=row.root_cause, confidence_score=row.confidence_score,
                         shell_commands=row.shell_commands or [], code_changes=row.code_changes or [],
                         verification_step=row.verification_step)


async def _store(session: AsyncSession, req: DiagnoseRequest, normalized: str, error_type: str,
                 embedding: list[float], fix: FixResolution, source: str, verified: bool = False,
                 diagnosis_metadata: dict | None = None):
    env_data = req.environment.model_dump()
    env = (await session.execute(select(EnvironmentModel).where(
        EnvironmentModel.os_name == env_data["os_name"],
        EnvironmentModel.runtime_name == env_data["runtime_name"],
        EnvironmentModel.runtime_version == env_data["runtime_version"],
    ))).scalar_one_or_none()
    if env is None:
        env = EnvironmentModel(**env_data)
        session.add(env)
        await session.flush()
    incident = IncidentModel(
        env_id=env.env_id, command=req.command, exit_code=req.exit_code, error_type=error_type,
        raw_stack_trace=req.raw_stack_trace, normalized_trace=normalized, git_context=req.git_context or {},
        trace_embedding=embedding, source=source, diagnosis_metadata=diagnosis_metadata or {},
    )
    session.add(incident)
    await session.flush()
    fixrow = ResolvedFixModel(incident_id=incident.incident_id, source=source,
        root_cause=fix.root_cause, confidence_score=fix.confidence_score,
        shell_commands=fix.shell_commands, code_changes=fix.code_changes,
        verification_step=fix.verification_step, is_verified=verified,
        upvotes=1 if verified else 0)
    session.add(fixrow)
    await session.flush()
    incident.latest_fix_id = fixrow.fix_id
    await session.commit()
    return incident, fixrow


@router.post("/diagnose", response_model=DiagnoseResponse)
async def diagnose_incident(req: DiagnoseRequest, session: AsyncSession = Depends(get_session)):
    started = time.perf_counter()
    normalized = TraceNormalizer.normalize(req.raw_stack_trace)
    error_type = TraceNormalizer.extract_error_type(req.raw_stack_trace)
    embedding, embedding_model = await embedding_service.get_embedding_async(normalized)
    runtime = req.environment.runtime_name
    cache_hit = await semantic_cache.get_cached_fix(runtime, embedding, embedding_model)
    source = "llm"
    verified = False
    fix = None
    provider = None
    model = None
    retrieved = []
    metadata = {"strategy": "rag", "provider": None, "model": None, "retrieved_incidents": [],
                "cache_similarity": None, "embedding_model": embedding_model}
    if cache_hit:
        fix, cache_similarity, cached_id = cache_hit
        source, verified = "verified_cache", True
        metadata.update({"strategy": "verified_cache", "cache_similarity": round(cache_similarity, 4),
                         "matched_incident": cached_id, "verified": True})
    else:
        # A database-backed search always sees previously resolved incidents across restarts.
        query = (select(IncidentModel, ResolvedFixModel, EnvironmentModel)
            .join(ResolvedFixModel, ResolvedFixModel.fix_id == IncidentModel.latest_fix_id)
            .outerjoin(EnvironmentModel, IncidentModel.env_id == EnvironmentModel.env_id))
        if session.bind.dialect.name == "postgresql":
            # Let pgvector's HNSW index preselect a bounded candidate set; sparse and
            # community signals are fused by the shared ranker below.
            embedding_field = IncidentModel.diagnosis_metadata["embedding_model"].as_string()
            model_filter = embedding_field == embedding_model
            if embedding_model == "hashing-v1":
                model_filter = or_(model_filter, embedding_field.is_(None))
            query = query.where(IncidentModel.trace_embedding.is_not(None), model_filter).order_by(
                IncidentModel.trace_embedding.cosine_distance(embedding)).limit(200)
        else:
            query = query.order_by(desc(IncidentModel.created_at)).limit(500)
        rows = (await session.execute(query)).all()
        candidate_records = []
        for incident, fixrow, env in rows:
            if not incident.trace_embedding:
                continue
            stored_embedding_model = (incident.diagnosis_metadata or {}).get("embedding_model", "hashing-v1")
            if stored_embedding_model != embedding_model:
                continue
            candidate_records.append({
                "incident_id": str(incident.incident_id), "error_type": incident.error_type,
                "normalized_trace": incident.normalized_trace, "embedding": incident.trace_embedding,
                "environment": {"os_name": env.os_name if env else "", "runtime_name": env.runtime_name if env else "", "runtime_version": env.runtime_version if env else ""},
                "fix": _fix(fixrow), "upvotes": fixrow.upvotes or 0, "is_verified": bool(fixrow.is_verified),
            })
        # Rank stored examples, using high confidence verified matches directly.
        hybrid_engine._incidents_store = candidate_records
        examples = await hybrid_engine.search_candidates(normalized, error_type, embedding, req.environment, limit=5)
        retrieved = [item["incident_id"] for item in examples]
        metadata["retrieved_incidents"] = [{"incident_id": item["incident_id"], "score": round(item["score"], 4),
                                             "verified": item["is_verified"]} for item in examples]
        confident = next((item for item in examples if item["score"] >= hybrid_engine.confidence_cutoff and item["is_verified"]), None)
        if confident:
            fix = confident["fix"]
            source, verified = "database_hybrid", True
            metadata.update({"strategy": "verified_retrieval", "matched_incident": confident["incident_id"], "verified": True})
        else:
            incident_context = {
                "command": req.command, "exit_code": req.exit_code, "error_type": error_type,
                "raw_stack_trace": req.raw_stack_trace[:16000], "normalized_trace": normalized[:12000],
                "environment": req.environment.model_dump(), "git_context": req.git_context or {},
            }
            if diagnosis_llm.configured:
                try:
                    fix = await diagnosis_llm.diagnose(incident_context, examples)
                    provider, model = diagnosis_llm.provider, diagnosis_llm.model
                    metadata.update({"strategy": "llm_rag", "provider": provider, "model": model})
                except (httpx.HTTPError, ValueError, KeyError, IndexError) as exc:
                    logger.exception("LLM diagnosis failed; using local fallback")
                    metadata["llm_error"] = _safe_provider_error(exc)
                    source = "agent_fallback"
                    fix = await debug_agent.diagnose(req.command, req.exit_code, error_type, normalized,
                                                     req.environment, req.git_context or {})
            else:
                metadata["llm_unavailable"] = f"{diagnosis_llm.provider} API key is not configured"
                source = "agent_fallback"
                fix = await debug_agent.diagnose(req.command, req.exit_code, error_type, normalized,
                                                 req.environment, req.git_context or {})
    _, fixrow = await _store(session, req, normalized, error_type, embedding, fix, source, verified, metadata)
    # Only fixes confirmed by a user or reused from a confirmed record enter the direct cache.
    if verified:
        await semantic_cache.store_fix(runtime, str(fixrow.incident_id), embedding, fix, verified=True,
                                       embedding_model=embedding_model)
    return DiagnoseResponse(incident_id=str(fixrow.incident_id), fix_id=str(fixrow.fix_id), source=source,
                            latency_ms=round((time.perf_counter() - started) * 1000, 2), fix=fix,
                            provider=provider, model=model, retrieved_incidents=retrieved)


def _summary(incident, fixrow, env):
    fix = _fix(fixrow) if fixrow else None
    return IncidentSummary(
        incident_id=str(incident.incident_id), command=incident.command, exit_code=incident.exit_code,
        error_type=incident.error_type, os_name=env.os_name if env else "Unknown",
        runtime_name=env.runtime_name if env else "Unknown", runtime_version=env.runtime_version if env else "Unknown",
        created_at=incident.created_at or datetime.now(timezone.utc), fix_count=1 if fix else 0,
        latest_fix=fix, upvotes=fixrow.upvotes or 0 if fixrow else 0,
        is_verified=bool(fixrow.is_verified) if fixrow else False,
        fix_id=str(fixrow.fix_id) if fixrow else None, source=incident.source or "agent",
        raw_stack_trace=incident.raw_stack_trace,
        diagnosis_metadata=incident.diagnosis_metadata or {},
    )


async def _load_incident(session, incident_id: str):
    try:
        iid = uuid.UUID(incident_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Incident not found")
    row = (await session.execute(select(IncidentModel, EnvironmentModel).outerjoin(
        EnvironmentModel, IncidentModel.env_id == EnvironmentModel.env_id).where(IncidentModel.incident_id == iid))).first()
    if not row:
        raise HTTPException(status_code=404, detail="Incident not found")
    incident, env = row
    fixrow = (await session.execute(select(ResolvedFixModel).where(
        ResolvedFixModel.fix_id == incident.latest_fix_id))).scalar_one_or_none()
    return incident, fixrow, env


@router.get("/incidents", response_model=list[IncidentSummary])
async def list_incidents(runtime: Optional[str] = Query(None), limit: int = Query(50, ge=1, le=100),
                         session: AsyncSession = Depends(get_session)):
    stmt = select(IncidentModel, ResolvedFixModel, EnvironmentModel).outerjoin(
        ResolvedFixModel, ResolvedFixModel.fix_id == IncidentModel.latest_fix_id).outerjoin(
        EnvironmentModel, IncidentModel.env_id == EnvironmentModel.env_id)
    if runtime:
        stmt = stmt.where(func.lower(EnvironmentModel.runtime_name) == runtime.lower())
    rows = (await session.execute(stmt.order_by(desc(IncidentModel.created_at)).limit(limit))).all()
    return [_summary(*row) for row in rows]


@router.get("/incidents/{incident_id}", response_model=IncidentDetail)
async def get_incident(incident_id: str, session: AsyncSession = Depends(get_session)):
    incident, fixrow, env = await _load_incident(session, incident_id)
    summary = _summary(incident, fixrow, env).model_dump()
    sessionrow = (await session.execute(select(AgentSessionModel).where(
        AgentSessionModel.incident_id == incident.incident_id))).scalar_one_or_none()
    summary["git_context"] = incident.git_context or {}
    summary["follow_ups"] = sessionrow.messages if sessionrow else []
    return IncidentDetail(**summary)


@router.post("/sessions/{incident_id}/ask", response_model=FollowUpResponse)
async def ask_followup(incident_id: str, req: FollowUpRequest, session: AsyncSession = Depends(get_session)):
    incident, fixrow, env = await _load_incident(session, incident_id)
    context = {"command": incident.command, "environment": {"runtime_name": env.runtime_name if env else "runtime"},
               "fix": _fix(fixrow).model_dump() if fixrow else None}
    sessionrow = (await session.execute(select(AgentSessionModel).where(
        AgentSessionModel.incident_id == incident.incident_id))).scalar_one_or_none()
    prior_turns = sessionrow.messages if sessionrow else []
    try:
        if diagnosis_llm.configured:
            reply = await diagnosis_llm.reply(context, req.message, context.get("fix"), prior_turns)
        else:
            reply = await debug_agent.multi_turn_reply(context, req.message)
    except (httpx.HTTPError, ValueError, KeyError, IndexError) as exc:
        logger.exception("LLM follow-up failed; using local fallback")
        reply = await debug_agent.multi_turn_reply(context, req.message)
    if not sessionrow:
        sessionrow = AgentSessionModel(incident_id=incident.incident_id, messages=[])
        session.add(sessionrow)
    sessionrow.messages = (sessionrow.messages or []) + [{"user": req.message, "agent": reply}]
    await session.commit()
    return FollowUpResponse(incident_id=incident_id, session_id=str(sessionrow.session_id), reply=reply,
                            suggested_fix=_fix(fixrow) if fixrow else None)


@router.post("/fixes/{fix_id}/upvote", response_model=UpvoteResponse)
async def upvote_fix(fix_id: str, session: AsyncSession = Depends(get_session)):
    try:
        key = uuid.UUID(fix_id)
        fixrow = (await session.execute(select(ResolvedFixModel).where(ResolvedFixModel.fix_id == key))).scalar_one_or_none()
        if fixrow is None:
            incident = (await session.execute(select(IncidentModel).where(IncidentModel.incident_id == key))).scalar_one_or_none()
            if incident:
                fixrow = (await session.execute(select(ResolvedFixModel).where(ResolvedFixModel.fix_id == incident.latest_fix_id))).scalar_one_or_none()
    except ValueError:
        fixrow = None
    if not fixrow:
        raise HTTPException(status_code=404, detail="Fix not found")
    fixrow.upvotes = (fixrow.upvotes or 0) + 1
    fixrow.is_verified = True
    await session.commit()
    incident = (await session.execute(select(IncidentModel).where(
        IncidentModel.incident_id == fixrow.incident_id))).scalar_one_or_none()
    env = None
    if incident and incident.env_id:
        env = (await session.execute(select(EnvironmentModel).where(
            EnvironmentModel.env_id == incident.env_id))).scalar_one_or_none()
    if incident and env and incident.trace_embedding:
        await semantic_cache.store_fix(env.runtime_name, str(incident.incident_id),
                                       incident.trace_embedding, _fix(fixrow), verified=True,
                                       embedding_model=(incident.diagnosis_metadata or {}).get("embedding_model", "hashing-v1"))
    return UpvoteResponse(fix_id=str(fixrow.fix_id), upvotes=fixrow.upvotes, is_verified=True,
                          message="Fix marked verified. Thanks for confirming it worked.")


@router.get("/health", response_model=HealthResponse)
async def health(session: AsyncSession = Depends(get_session)):
    await session.execute(select(1))
    return HealthResponse(status="healthy", service="DebugMemory API", database="connected",
                          semantic_cache="redis" if semantic_cache.redis else "in-memory",
                          hybrid_retrieval="PostgreSQL-backed")
