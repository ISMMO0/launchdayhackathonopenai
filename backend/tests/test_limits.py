"""Rate limits: per-account research, website and chat quotas, sign-in throttling, run admission."""
import time

import pytest
from fastapi.testclient import TestClient
from support import PASSWORD, signed_in
from test_accounts import COFFEE, wait_until_finished

from launchday.config import Settings
from launchday.main import create_app
from launchday.models import ProjectInput
from launchday.store import RunInProgress, ServerBusy, Store


def settings(tmp_path, **overrides):
    return Settings(_env_file=None, research_mode="demo", research_db=tmp_path / "research.db", **overrides)


def usage(app, action):
    with app.state.store.connect() as db:
        return db.execute("SELECT count(*) FROM usage_events WHERE action = ?", (action,)).fetchone()[0]


def test_research_runs_per_day_and_refund_when_a_run_is_already_active(tmp_path):
    app = create_app(settings(tmp_path, research_runs_per_day=2))
    with signed_in(app) as client:
        # A run already in progress for this account: refused with 409 and the quota is given back.
        _, run_id = app.state.store.create(ProjectInput(**COFFEE), "demo", client.user_id)
        assert client.post("/api/projects", json=COFFEE).status_code == 409
        assert usage(app, "research") == 0
        app.state.store.finish(run_id, "partial", "Stopped for the test.")

        for _ in range(2):
            response = client.post("/api/projects", json=COFFEE)
            assert response.status_code == 202
            wait_until_finished(client, response.json()["id"])
        refused = client.post("/api/projects", json=COFFEE)
        assert refused.status_code == 429
        assert "2 research runs" in refused.json()["detail"]
        assert 0 < int(refused.headers["Retry-After"]) <= 86400

        # Quotas are per account.
        client.cookies.clear()
        client.post("/api/auth/signup", json={"email": "other@example.com", "password": PASSWORD})
        assert client.post("/api/projects", json=COFFEE).status_code == 202


def test_one_active_run_per_account_and_a_server_wide_cap(tmp_path):
    store = Store(tmp_path / "research.db")
    store.initialize()
    alice, bob, carol = (store.create_user(f"{name}@example.com", "unused")["id"] for name in ("alice", "bob", "carol"))
    store.create(ProjectInput(**COFFEE), "demo", alice, max_active=2)
    with pytest.raises(RunInProgress):
        store.create(ProjectInput(**COFFEE), "demo", alice, max_active=2)
    store.create(ProjectInput(**COFFEE), "demo", bob, max_active=2)          # another account may run in parallel
    with pytest.raises(ServerBusy):
        store.create(ProjectInput(**COFFEE), "demo", carol, max_active=2)


def test_chat_and_website_limits(tmp_path):
    app = create_app(settings(tmp_path, chat_messages_per_hour=1, website_builds_per_day=1))
    with signed_in(app) as client:
        project_id = client.post("/api/projects", json=COFFEE).json()["id"]
        wait_until_finished(client, project_id)
        url = f"/api/projects/{project_id}"

        assert client.post(url + "/chat", json={"request_id": "limit-request-1", "message": "Prices?"}).status_code == 200
        # Replaying a finished submission costs nothing.
        assert client.post(url + "/chat", json={"request_id": "limit-request-1", "message": "Prices?"}).status_code == 200
        assert client.post(url + "/chat", json={"request_id": "limit-request-2", "message": "Ratings?"}).status_code == 429

        assert client.post(url + "/prototype").status_code == 202
        for _ in range(100):
            if client.get(url).json()["prototype"]["status"] != "building":
                break
            time.sleep(0.05)
        assert client.post(url + "/prototype").status_code == 202          # a ready site is reused, not rebuilt
        assert usage(app, "website") == 1
        assert client.post(url + "/prototype?regenerate=true").status_code == 429


def test_sign_in_attempts_are_throttled_per_address_and_email(tmp_path):
    with TestClient(create_app(settings(tmp_path, auth_attempts_per_15_minutes=3))) as client:
        assert client.post("/api/auth/signup", json={"email": "founder@example.com", "password": PASSWORD}).status_code == 201
        for _ in range(2):
            assert client.post("/api/auth/login", json={"email": "founder@example.com", "password": "wrong password"}).status_code == 401
        refused = client.post("/api/auth/login", json={"email": "founder@example.com", "password": PASSWORD})
        assert refused.status_code == 429 and "Retry-After" in refused.headers


def test_a_zero_limit_turns_it_off(tmp_path):
    app = create_app(settings(tmp_path, research_runs_per_day=0))
    with signed_in(app) as client:
        for _ in range(3):
            response = client.post("/api/projects", json=COFFEE)
            assert response.status_code == 202
            wait_until_finished(client, response.json()["id"])
        assert usage(app, "research") == 0
