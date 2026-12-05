from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from datetime import datetime

class FixResolution(BaseModel):
    """Strict structured output schema enforced for LLM diagnosis and API responses."""
    root_cause: str = Field(description="1-2 sentence technical explanation of the issue")
    confidence_score: float = Field(ge=0.0, le=1.0, description="Confidence score between 0.0 and 1.0")
    shell_commands: List[str] = Field(default_factory=list, description="Exact executable terminal commands to fix the issue")
    code_changes: List[str] = Field(default_factory=list, description="Targeted file/code edits or unified diff snippets")
    verification_step: str = Field(description="Single command or step to confirm resolution")

class EnvironmentInfo(BaseModel):
    os_name: str
    runtime_name: str
    runtime_version: str

class DiagnoseRequest(BaseModel):
    command: str
    exit_code: int
    raw_stack_trace: str
    environment: EnvironmentInfo
    git_context: Optional[Dict[str, Any]] = Field(default_factory=dict)

class ManualIncidentRequest(BaseModel):
    command: str
    exit_code: int = 1
    raw_stack_trace: str
    environment: EnvironmentInfo
    git_context: Optional[Dict[str, Any]] = Field(default_factory=dict)

class DiagnoseResponse(BaseModel):
    incident_id: str
    fix_id: Optional[str] = None
    source: str  # 'cache', 'database_hybrid', 'agent'
    latency_ms: float
    fix: FixResolution
    created_at: datetime = Field(default_factory=datetime.utcnow)
    provider: Optional[str] = None
    model: Optional[str] = None
    retrieved_incidents: List[str] = Field(default_factory=list)

class FollowUpRequest(BaseModel):
    message: str

class FollowUpResponse(BaseModel):
    incident_id: str
    session_id: str
    reply: str
    suggested_fix: Optional[FixResolution] = None

class IncidentSummary(BaseModel):
    incident_id: str
    command: str
    exit_code: int
    error_type: str
    os_name: str
    runtime_name: str
    runtime_version: str
    created_at: datetime
    fix_count: int
    latest_fix: Optional[FixResolution] = None
    upvotes: int = 0
    is_verified: bool = False
    fix_id: Optional[str] = None
    source: str = "agent"
    raw_stack_trace: Optional[str] = None
    diagnosis_metadata: Dict[str, Any] = Field(default_factory=dict)

class IncidentDetail(IncidentSummary):
    git_context: Dict[str, Any] = Field(default_factory=dict)
    follow_ups: List[Dict[str, str]] = Field(default_factory=list)

class HealthResponse(BaseModel):
    status: str
    service: str
    database: str
    semantic_cache: str
    hybrid_retrieval: str

class UpvoteResponse(BaseModel):
    fix_id: str
    upvotes: int
    is_verified: bool
    message: str
