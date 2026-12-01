import pytest
"""Billing checks use provider doubles only; no payment requests are made."""
import asyncio
from datetime import date
from unittest.mock import AsyncMock
from fastapi.testclient import TestClient
from support import signed_in
from launchday.billing import BillingService, MollieGateway, PLANS, next_month
from launchday.config import Settings
from launchday.main import create_app
from launchday.store import Store


def settings(tmp_path, **overrides):
    return Settings(_env_file=None, research_mode="demo", research_db=tmp_path / "research.db", **overrides)


def test_disabled_billing_preserves_chat(tmp_path):
    with signed_in(create_app(settings(tmp_path))) as client:
        assert client.get("/api/billing/plans").json()["configured"] is False
        assert client.post("/api/billing/checkout", json={"plan_id": "starter"}).status_code == 503
        assert client.post("/api/billing/webhook", data={"id": "tr_example"}).status_code == 503
        routes = client.get("/openapi.json").json()["paths"]
        assert "/api/projects/{project_id}/chat" in routes
        assert "/api/projects/{project_id}/chat/{message_id}/plan" in routes


@pytest.mark.sqlite_only
def test_billing_chat_migrations_coexist(tmp_path):
    store = Store(tmp_path / "research.db")
    store.initialize()
    with store.connect(write=True) as db:
        db.execute("INSERT INTO billing_customers VALUES ('a@example.org', 'c_example')")
    store.initialize()
    with store.connect() as db:
        versions = {r[0] for r in db.execute("SELECT version FROM schema_migrations")}
        assert {"0004_billing", "0004_chat"} <= versions
        assert db.execute("SELECT count(*) FROM billing_customers").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM chat_messages").fetchone()[0] == 0
    assert store.migrate() == []


def test_local_test_gateway(tmp_path):
    config = settings(tmp_path, mollie_api_key="test_placeholder", mollie_local_test_mode=True)
    assert config.billing_configured
    gateway = MollieGateway(config)
    gateway.request = AsyncMock(return_value={"id": "tr_example"})
    asyncio.run(gateway.create_first_payment("c_example", "checkout-example", PLANS["starter"]))
    payload = gateway.request.call_args.args[2]
    assert payload["sequenceType"] == "first"
    assert payload["redirectUrl"].startswith("http://127.0.0.1:8000/")
    assert "webhookUrl" not in payload
    assert not settings(tmp_path, mollie_api_key="live_placeholder", mollie_local_test_mode=True).billing_configured
    assert next_month(date(2024, 1, 31)) == date(2024, 2, 29)


def test_verified_first_payment_and_duplicate(tmp_path):
    store = Store(tmp_path / "research.db")
    store.initialize()
    service = BillingService(store, settings(tmp_path))
    service.gateway.create_customer = AsyncMock(return_value={"id": "c_example"})
    service.gateway.create_first_payment = AsyncMock(return_value={
        "id": "tr_example", "_links": {"checkout": {"href": "https://example.org/checkout"}}})
    service.gateway.create_subscription = AsyncMock(return_value={"id": "sub_example"})
    assert asyncio.run(service.checkout("a@example.org", "starter")) == "https://example.org/checkout"
    with store.connect() as db:
        checkout = dict(db.execute("SELECT * FROM billing_checkouts").fetchone())
    payment = {"sequenceType": "first", "customerId": "c_example", "status": "paid",
               "metadata": {"checkout_id": checkout["id"]}, "amount": {"currency": "EUR", "value": "1.00"}}
    service.gateway.get_payment = AsyncMock(return_value=payment)
    asyncio.run(service.handle_webhook("tr_example"))
    service.gateway.create_subscription.assert_not_awaited()
    payment["amount"]["value"] = "9.00"
    asyncio.run(service.handle_webhook("tr_example"))
    asyncio.run(service.handle_webhook("tr_example"))
    service.gateway.create_subscription.assert_awaited_once()
    assert service.gateway.get_payment.await_count == 3
    with store.connect() as db:
        assert db.execute("SELECT status FROM billing_checkouts").fetchone()[0] == "active"
        assert db.execute("SELECT mollie_subscription_id FROM billing_subscriptions").fetchone()[0] == "sub_example"
