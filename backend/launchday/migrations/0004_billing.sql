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
