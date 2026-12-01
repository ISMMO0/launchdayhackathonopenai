import pytest
"""Regression coverage for combining orchestration and prototype branches."""
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient
from support import signed_in

from launchday.config import Settings
from launchday.main import create_app
from launchday.models import ProjectInput
from launchday.store import Store


@pytest.mark.sqlite_only
def test_orchestration_database_gains_prototypes_without_data_loss(tmp_path):
    path = tmp_path / "research.db"
    migrations = Path(__file__).parents[1] / "launchday" / "migrations"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
        for version in ("0001_mvp", "0002_orchestration"):
            db.executescript((migrations / (version + ".sql")).read_text())
            db.execute("INSERT INTO schema_migrations VALUES (?, 'before-merge')", (version,))
        project_id = "11111111-1111-1111-1111-111111111111"
        db.execute("INSERT INTO projects (id, idea, location, created_at) VALUES (?, 'Open a coffee shop', 'Lyon', '2026-01-01')",
                   (project_id,))
        db.execute("INSERT INTO runs (id, project_id, mode, status, started_at) VALUES ('r1', ?, 'demo', 'complete', '2026-01-01')",
                   (project_id,))
    store = Store(path)
    store.initialize()
    assert store.get_project(project_id)["idea"] == "Open a coffee shop"
    assert store.get_prototype(project_id) is None
    assert store.migrate() == []
    with store.connect() as db:
        assert db.execute("SELECT applied_at FROM schema_migrations WHERE version = '0001_mvp'").fetchone()[0] == "before-merge"
        assert db.execute("SELECT 1 FROM schema_migrations WHERE version = '0003_prototypes'").fetchone()


def test_prototype_refuses_project_from_another_mode(tmp_path):
    settings = Settings(_env_file=None, research_mode="demo", research_db=tmp_path / "research.db")
    with signed_in(create_app(settings)) as client:
        store = Store(settings.research_db)
        project_id, run_id = store.create(ProjectInput(idea="Open a coffee shop", location="Lyon"), "live", client.user_id)
        store.finish(run_id, "partial", "Saved research")
        assert client.post(f"/api/projects/{project_id}/prototype").status_code == 409
