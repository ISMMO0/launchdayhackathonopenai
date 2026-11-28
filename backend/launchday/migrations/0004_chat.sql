-- Project research chat. Additive only: no earlier table or row is rewritten.
-- Sourced web notes saved by the chat fallback. They are project-scoped notes, not competitor facts.
CREATE TABLE knowledge (
    id INTEGER PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id),
    statement TEXT NOT NULL,
    evidence_note TEXT NOT NULL,
    source_url TEXT NOT NULL,
    source_title TEXT,
    source_method TEXT NOT NULL,
    retrieved_at TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (project_id, source_url, statement)
);
CREATE INDEX knowledge_project ON knowledge(project_id, id);
-- One user row and at most one assistant row per submission id, which makes a resubmission a replay.
CREATE TABLE chat_messages (
    id INTEGER PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id),
    request_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    origin TEXT CHECK (origin IN ('saved_data', 'web_research', 'no_evidence', 'error', 'plan_update')),
    citations TEXT,
    question_hash TEXT,
    fingerprint TEXT,
    cacheable INTEGER NOT NULL DEFAULT 0,
    cached_from INTEGER REFERENCES chat_messages(id),
    plan_revision INTEGER,
    created_at TEXT NOT NULL,
    UNIQUE (project_id, request_id, role)
);
CREATE INDEX chat_messages_project ON chat_messages(project_id, id);
CREATE INDEX chat_messages_cache ON chat_messages(project_id, question_hash, fingerprint, created_at) WHERE cacheable = 1;
