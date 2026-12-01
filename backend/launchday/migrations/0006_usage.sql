-- Per-account and per-address usage, counted over sliding windows for rate limits. Old rows are pruned.
CREATE TABLE usage_events (
    id INTEGER PRIMARY KEY,
    subject TEXT NOT NULL,
    action TEXT NOT NULL,
    at TEXT NOT NULL
);
CREATE INDEX usage_events_window ON usage_events(subject, action, at);
