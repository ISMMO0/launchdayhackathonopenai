-- Orchestration, plan revisions and monitoring. Additive only: no MVP table or row is rewritten.
ALTER TABLE projects ADD COLUMN request TEXT;
ALTER TABLE projects ADD COLUMN brief TEXT;
ALTER TABLE runs ADD COLUMN outcome TEXT;
ALTER TABLE runs ADD COLUMN clarification TEXT;
ALTER TABLE project_companies ADD COLUMN notes TEXT;
ALTER TABLE project_companies ADD COLUMN added_by TEXT;
ALTER TABLE facts ADD COLUMN details TEXT;
ALTER TABLE facts ADD COLUMN slot TEXT;
ALTER TABLE facts ADD COLUMN origin TEXT;
ALTER TABLE facts ADD COLUMN created_at TEXT;
ALTER TABLE facts ADD COLUMN verified_at TEXT;
ALTER TABLE facts ADD COLUMN superseded_by INTEGER REFERENCES facts(id);
ALTER TABLE events ADD COLUMN job_id TEXT;
ALTER TABLE events ADD COLUMN dedupe TEXT;
CREATE UNIQUE INDEX events_dedupe ON events(run_id, dedupe) WHERE dedupe IS NOT NULL;

-- One row per completed stage of a research run or refresh job. The primary key makes replays idempotent.
CREATE TABLE run_stages (
    run_id TEXT NOT NULL,
    stage TEXT NOT NULL,
    key TEXT NOT NULL DEFAULT '',
    output TEXT,
    skill TEXT,
    skill_version TEXT,
    skill_sha256 TEXT,
    model TEXT,
    at TEXT NOT NULL,
    PRIMARY KEY (run_id, stage, key)
);
CREATE TABLE plan_revisions (
    id INTEGER PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id),
    revision INTEGER NOT NULL,
    source_id TEXT NOT NULL UNIQUE,
    trigger TEXT NOT NULL CHECK (trigger IN ('research', 'watch', 'upgrade')),
    markdown TEXT NOT NULL,
    structure TEXT NOT NULL,
    change_summary TEXT,
    provenance TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (project_id, revision)
);
CREATE TABLE jobs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id),
    kind TEXT NOT NULL CHECK (kind IN ('watch', 'upgrade')),
    trigger TEXT NOT NULL CHECK (trigger IN ('manual', 'schedule')),
    status TEXT NOT NULL CHECK (status IN
        ('running', 'complete', 'no_change', 'partial', 'failed', 'interrupted', 'cancelled')),
    message TEXT,
    summary TEXT,
    revision INTEGER,
    started_at TEXT NOT NULL,
    finished_at TEXT
);
-- Persistent lock: at most one active refresh job per project, across processes and restarts.
CREATE UNIQUE INDEX jobs_active ON jobs(project_id) WHERE status = 'running';
CREATE INDEX jobs_project ON jobs(project_id, started_at);
CREATE TABLE fact_changes (
    id INTEGER PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES jobs(id),
    link_id INTEGER NOT NULL REFERENCES project_companies(id),
    change TEXT NOT NULL CHECK (change IN ('observed', 'changed')),
    before_fact_id INTEGER REFERENCES facts(id),
    after_fact_id INTEGER NOT NULL REFERENCES facts(id),
    at TEXT NOT NULL
);
CREATE TABLE monitors (
    project_id TEXT NOT NULL REFERENCES projects(id),
    agent TEXT NOT NULL CHECK (agent IN ('watch', 'upgrade')),
    enabled INTEGER NOT NULL DEFAULT 0,
    next_due_at TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (project_id, agent)
);
