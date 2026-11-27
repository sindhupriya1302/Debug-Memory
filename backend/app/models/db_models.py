import uuid
from datetime import datetime
from sqlalchemy import Column, String, Integer, Float, Boolean, Text, ForeignKey, DateTime
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()

class EnvironmentModel(Base):
    __tablename__ = "environments"

    env_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    os_name = Column(String(100), nullable=False)
    runtime_name = Column(String(100), nullable=False)
    runtime_version = Column(String(100), nullable=False)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    incidents = relationship("IncidentModel", back_populates="environment")

class IncidentModel(Base):
    __tablename__ = "incidents"

    incident_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    env_id = Column(UUID(as_uuid=True), ForeignKey("environments.env_id", ondelete="SET NULL"), nullable=True)
    command = Column(Text, nullable=False)
    exit_code = Column(Integer, nullable=False)
    error_type = Column(String(255), nullable=False)
    raw_stack_trace = Column(Text, nullable=False)
    normalized_trace = Column(Text, nullable=False)
    git_context = Column(JSONB, default=dict)
    # trace_embedding vector(1536) handled in Postgres DDL
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    environment = relationship("EnvironmentModel", back_populates="incidents")
    fixes = relationship("ResolvedFixModel", back_populates="incident", cascade="all, delete-orphan")
    sessions = relationship("AgentSessionModel", back_populates="incident", cascade="all, delete-orphan")

class ResolvedFixModel(Base):
    __tablename__ = "resolved_fixes"

    fix_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    incident_id = Column(UUID(as_uuid=True), ForeignKey("incidents.incident_id", ondelete="CASCADE"), nullable=False)
    source = Column(String(50), default="agent")  # 'agent', 'cache', 'database_hybrid', 'human'
    root_cause = Column(Text, nullable=False)
    confidence_score = Column(Float, nullable=False)
    shell_commands = Column(JSONB, default=list)
    code_changes = Column(JSONB, default=list)
    verification_step = Column(Text, nullable=False)
    is_verified = Column(Boolean, default=False)
    upvotes = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

    incident = relationship("IncidentModel", back_populates="fixes")

class AgentSessionModel(Base):
    __tablename__ = "agent_sessions"

    session_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    incident_id = Column(UUID(as_uuid=True), ForeignKey("incidents.incident_id", ondelete="CASCADE"), nullable=False)
    messages = Column(JSONB, default=list)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)

    incident = relationship("IncidentModel", back_populates="sessions")
