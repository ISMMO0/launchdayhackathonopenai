CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    idea TEXT NOT NULL,
    location TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL UNIQUE REFERENCES projects(id),
    mode TEXT NOT NULL CHECK (mode IN ('demo', 'live')),
    status TEXT NOT NULL CHECK (status IN ('running', 'complete', 'partial', 'failed', 'interrupted')),
    analysis TEXT,
    message TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT
);
CREATE TABLE IF NOT EXISTS companies (
    id INTEGER PRIMARY KEY,
    domain TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS project_companies (
    id INTEGER PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id),
    company_id INTEGER NOT NULL REFERENCES companies(id),
    position INTEGER NOT NULL,
    name TEXT NOT NULL,
    website TEXT NOT NULL,
    discovery TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'researched', 'unverified')),
    pin TEXT,
    UNIQUE (project_id, company_id)
);
CREATE TABLE IF NOT EXISTS facts (
    id INTEGER PRIMARY KEY,
    link_id INTEGER NOT NULL REFERENCES project_companies(id),
    kind TEXT NOT NULL,
    statement TEXT NOT NULL,
    evidence_note TEXT NOT NULL,
    observed_date TEXT,
    source_url TEXT NOT NULL,
    source_title TEXT,
    source_method TEXT NOT NULL,
    retrieved_at TEXT
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id),
    stage TEXT NOT NULL,
    message TEXT NOT NULL,
    at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS geocodes (
    cache_key TEXT PRIMARY KEY,
    result TEXT,
    checked_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS facts_link ON facts(link_id);
CREATE INDEX IF NOT EXISTS events_run ON events(run_id, id);

CREATE TABLE IF NOT EXISTS billing_customers (
    email TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS billing_checkouts (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL,
    customer_id TEXT NOT NULL,
    plan_id TEXT NOT NULL,
    payment_id TEXT UNIQUE,
    status TEXT NOT NULL,
    subscription_id TEXT UNIQUE,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS billing_subscriptions (
    customer_id TEXT PRIMARY KEY,
    email TEXT NOT NULL,
    mollie_subscription_id TEXT NOT NULL UNIQUE,
    plan_id TEXT NOT NULL,
    status TEXT NOT NULL,
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    last_payment_id TEXT
);
