CREATE TABLE IF NOT EXISTS prototypes (
    project_id TEXT PRIMARY KEY REFERENCES projects(id),
    status TEXT NOT NULL CHECK (status IN ('building', 'ready', 'failed')),
    site TEXT
);
