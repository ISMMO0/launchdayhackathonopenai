-- Accounts (same as SQLite 0005_accounts.sql). Existing projects keep user_id NULL and are visible to no account
-- until an operator assigns them (cli.py claim-projects).
CREATE TABLE users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
-- Only a SHA-256 of each session token is stored. The token itself lives in an HttpOnly cookie.
CREATE TABLE sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE INDEX sessions_user ON sessions(user_id);
ALTER TABLE projects ADD COLUMN user_id TEXT REFERENCES users(id);
CREATE INDEX projects_user ON projects(user_id, created_at);
