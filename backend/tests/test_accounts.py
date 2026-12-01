"""Accounts: sign-up, sessions, and that one account never reaches another account's projects."""
import time
from uuid import uuid4

from fastapi.testclient import TestClient
from support import PASSWORD, signed_in

from launchday.auth import SESSION_COOKIE, token_hash
from launchday.cli import main as cli_main
from launchday.config import Settings
from launchday.main import create_app
from launchday.models import ProjectInput
from launchday.store import Store

COFFEE = {"idea": "A specialty coffee shop with workspace for remote workers", "location": "Paris 17e",
          "business_type": "physical", "target_customer": "remote workers"}
PUBLIC = {"/api/config", "/api/billing/plans", "/api/billing/webhook",
          "/api/auth/signup", "/api/auth/login", "/api/auth/logout"}


def settings(tmp_path, **overrides):
    return Settings(_env_file=None, research_mode="demo", research_db=tmp_path / "research.db", **overrides)


def wait_until_finished(client, project_id):
    for _ in range(200):
        if client.get(f"/api/projects/{project_id}").json()["status"] != "running":
            return
        time.sleep(0.05)
    raise AssertionError("research did not finish")


def test_signup_login_logout_and_validation(tmp_path):
    with TestClient(create_app(settings(tmp_path))) as client:
        assert client.get("/api/auth/me").status_code == 401
        response = client.post("/api/auth/signup", json={"email": " Founder@Example.com ", "password": PASSWORD})
        assert response.status_code == 201 and response.json()["email"] == "founder@example.com"
        cookie = response.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=lax" in cookie and "secure" not in cookie
        assert client.get("/api/auth/me").json()["email"] == "founder@example.com"

        assert client.post("/api/auth/signup", json={"email": "founder@example.com", "password": PASSWORD}).status_code == 409
        assert client.post("/api/auth/signup", json={"email": "not-an-email", "password": PASSWORD}).status_code == 422
        assert client.post("/api/auth/signup", json={"email": "short@example.com", "password": "1234567"}).status_code == 422

        assert client.post("/api/auth/logout").status_code == 200
        assert client.get("/api/auth/me").status_code == 401
        assert client.post("/api/auth/login", json={"email": "founder@example.com", "password": "wrong password"}).status_code == 401
        assert client.post("/api/auth/login", json={"email": "nobody@example.com", "password": PASSWORD}).status_code == 401
        assert client.post("/api/auth/login", json={"email": "FOUNDER@example.com", "password": PASSWORD}).status_code == 200
        assert client.get("/api/auth/me").status_code == 200


def test_password_and_session_token_are_never_stored_in_clear(tmp_path):
    app = create_app(settings(tmp_path))
    with TestClient(app) as client:
        client.post("/api/auth/signup", json={"email": "founder@example.com", "password": PASSWORD})
        token = client.cookies[SESSION_COOKIE]
        with app.state.store.connect() as db:
            stored = db.execute("SELECT password_hash FROM users").fetchone()[0]
            sessions = [row[0] for row in db.execute("SELECT token_hash FROM sessions")]
        assert stored.startswith("scrypt$") and PASSWORD not in stored
        assert sessions == [token_hash(token)] and token not in sessions


def test_cookie_is_secure_behind_https(tmp_path):
    with TestClient(create_app(settings(tmp_path, public_app_url="https://firstlaunch.example"))) as client:
        response = client.post("/api/auth/signup", json={"email": "founder@example.com", "password": PASSWORD})
        assert "secure" in response.headers["set-cookie"].lower()


def test_every_private_route_requires_a_session(tmp_path):
    app = create_app(settings(tmp_path))
    with TestClient(app) as client:
        checked = 0
        for route in app.routes:
            path = getattr(route, "path", "")
            if not path.startswith("/api/") or path in PUBLIC:
                continue
            url = (path.replace("{project_id}", str(uuid4())).replace("{job_id}", str(uuid4()))
                   .replace("{message_id}", "1"))
            for method in route.methods - {"HEAD", "OPTIONS"}:
                assert client.request(method, url).status_code == 401, (method, path)
                checked += 1
        assert checked >= 25


def test_accounts_only_see_their_own_projects(tmp_path):
    app = create_app(settings(tmp_path))
    with signed_in(app, "alice@example.com") as client:
        project_id = client.post("/api/projects", json=COFFEE).json()["id"]
        wait_until_finished(client, project_id)
        project = f"/api/projects/{project_id}"
        assert client.get(project).status_code == 200
        assert [row["id"] for row in client.get("/api/projects").json()["projects"]] == [project_id]

        client.cookies.clear()
        client.post("/api/auth/signup", json={"email": "bob@example.com", "password": PASSWORD})
        assert client.get("/api/projects").json()["projects"] == []
        for method, path, body in [
            ("GET", project, None), ("GET", project + "/map", None), ("GET", project + "/plan", None),
            ("GET", project + "/plan.md", None), ("GET", project + "/plans", None), ("GET", project + "/chat", None),
            ("GET", project + "/orchestration", None), ("GET", project + "/jobs", None),
            ("POST", project + "/chat", {"request_id": "bob-request-1", "message": "What do they charge?"}),
            ("POST", project + "/prototype", None), ("POST", project + "/jobs", {"kind": "watch"}),
            ("POST", project + "/cancel", None), ("PUT", project + "/monitor", {"watch": True}),
        ]:
            assert client.request(method, path, json=body).status_code == 404, (method, path)

        client.cookies.clear()
        client.post("/api/auth/login", json={"email": "alice@example.com", "password": PASSWORD})
        job_id = client.post(project + "/jobs", json={"kind": "watch"}).json()["id"]
        client.cookies.clear()
        client.post("/api/auth/login", json={"email": "bob@example.com", "password": PASSWORD})
        assert client.get(f"/api/jobs/{job_id}").status_code == 404
        assert client.post(f"/api/jobs/{job_id}/resume").status_code == 404


def test_projects_from_before_accounts_are_hidden_until_claimed(tmp_path, monkeypatch, capsys):
    config = settings(tmp_path)
    store = Store(config.database)
    store.initialize()
    old, _ = store.create(ProjectInput(**COFFEE), "demo")
    app = create_app(config)
    with signed_in(app, claim=False) as client:
        assert client.get("/api/projects").json()["projects"] == []
        assert client.get(f"/api/projects/{old}").status_code == 404
        monkeypatch.setenv("RESEARCH_DB", str(config.research_db))
        assert cli_main(["claim-projects", "Founder@example.com"]) == 0
        assert "1 projects assigned to founder@example.com" in capsys.readouterr().out
        assert client.get(f"/api/projects/{old}").status_code == 200


def test_checkout_uses_the_account_email(tmp_path, monkeypatch):
    app = create_app(settings(tmp_path, mollie_api_key="test_placeholder", mollie_local_test_mode=True))
    seen = []

    async def checkout(self, email, plan_key):
        seen.append((email, plan_key))
        return "https://www.mollie.com/checkout/test"

    monkeypatch.setattr("launchday.main.BillingService.checkout", checkout)
    with signed_in(app, "payer@example.com") as client:
        response = client.post("/api/billing/checkout", json={"plan_id": "starter"})
        assert response.status_code == 200 and seen == [("payer@example.com", "starter")]
        assert client.post("/api/billing/checkout", json={"plan_id": "starter", "email": "x@example.com"}).status_code == 422
