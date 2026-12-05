-- PostgreSQL 16 + pgvector Initialization Script for DebugMemory

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- Table: environments
CREATE TABLE IF NOT EXISTS environments (
    env_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    os_name VARCHAR(100) NOT NULL,
    runtime_name VARCHAR(100) NOT NULL,
    runtime_version VARCHAR(100) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_environment UNIQUE (os_name, runtime_name, runtime_version)
);

-- Table: incidents
CREATE TABLE IF NOT EXISTS incidents (
    incident_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    env_id UUID REFERENCES environments(env_id) ON DELETE SET NULL,
    command TEXT NOT NULL,
    exit_code INTEGER NOT NULL,
    error_type VARCHAR(255) NOT NULL,
    raw_stack_trace TEXT NOT NULL,
    normalized_trace TEXT NOT NULL,
    git_context JSONB DEFAULT '{}'::jsonb,
    trace_embedding vector(1536),
    source VARCHAR(50) NOT NULL DEFAULT 'agent',
    latest_fix_id UUID,
    diagnosis_metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    tsv_trace tsvector GENERATED ALWAYS AS (to_tsvector('english', error_type || ' ' || normalized_trace)) STORED,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Table: resolved_fixes
CREATE TABLE IF NOT EXISTS resolved_fixes (
    fix_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    incident_id UUID NOT NULL REFERENCES incidents(incident_id) ON DELETE CASCADE,
    source VARCHAR(50) NOT NULL DEFAULT 'agent', -- 'agent', 'cache', 'human'
    root_cause TEXT NOT NULL,
    confidence_score FLOAT NOT NULL CHECK (confidence_score >= 0.0 AND confidence_score <= 1.0),
    shell_commands JSONB NOT NULL DEFAULT '[]'::jsonb,
    code_changes JSONB NOT NULL DEFAULT '[]'::jsonb,
    verification_step TEXT NOT NULL,
    is_verified BOOLEAN DEFAULT FALSE,
    upvotes INTEGER DEFAULT 0,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Table: agent_sessions
CREATE TABLE IF NOT EXISTS agent_sessions (
    session_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    incident_id UUID NOT NULL REFERENCES incidents(incident_id) ON DELETE CASCADE,
    messages JSONB NOT NULL DEFAULT '[]'::jsonb,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Indexes for performance
-- HNSW Vector Index on trace_embedding using cosine distance
CREATE INDEX IF NOT EXISTS idx_incidents_trace_embedding 
    ON incidents USING hnsw (trace_embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

-- GIN Full-Text Index on tsv_trace
CREATE INDEX IF NOT EXISTS idx_incidents_tsv_trace 
    ON incidents USING gin (tsv_trace);

-- Foreign Key & Filter Indexes
CREATE INDEX IF NOT EXISTS idx_incidents_env_id ON incidents(env_id);
CREATE INDEX IF NOT EXISTS idx_incidents_latest_fix_id ON incidents(latest_fix_id);
CREATE INDEX IF NOT EXISTS idx_resolved_fixes_incident_id ON resolved_fixes(incident_id);
CREATE INDEX IF NOT EXISTS idx_resolved_fixes_upvotes ON resolved_fixes(upvotes DESC);
CREATE INDEX IF NOT EXISTS idx_agent_sessions_incident_id ON agent_sessions(incident_id);
