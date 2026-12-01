"""Test helpers for the authenticated API."""
from contextlib import contextmanager

from fastapi.testclient import TestClient

PASSWORD = "correct horse battery"


@contextmanager
def signed_in(app, email: str = "founder@example.com", *, claim: bool = True):
    """A TestClient with a session for `email` (created on first use, signed in after a restart).

    `claim` gives the account any project created directly through the store, as the
    `claim-projects` command would, so tests can seed data before opening the API.
    """
    with TestClient(app) as client:
        response = client.post("/api/auth/signup", json={"email": email, "password": PASSWORD})
        if response.status_code == 409:
            response = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
        assert response.status_code in (200, 201), response.text
        client.user_id = response.json()["id"]
        if claim:
            client.app.state.store.claim_projects(client.user_id)
        yield client
