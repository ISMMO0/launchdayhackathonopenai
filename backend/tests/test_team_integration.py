import pytest
"""Regression coverage for combining orchestration and prototype branches."""
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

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
    store = Store(path)
    project_id, _ = store.create(ProjectInput(idea="Open a coffee shop", location="Lyon"), "demo")
    store.initialize()
    assert store.get_project(project_id)["idea"] == "Open a coffee shop"
    assert store.get_prototype(project_id) is None
    assert store.migrate() == []
    with store.connect() as db:
        assert db.execute("SELECT applied_at FROM schema_migrations WHERE version = '0001_mvp'").fetchone()[0] == "before-merge"
        assert db.execute("SELECT 1 FROM schema_migrations WHERE version = '0003_prototypes'").fetchone()


def test_prototype_refuses_project_from_another_mode(tmp_path):
    settings = Settings(_env_file=None, research_mode="demo", research_db=tmp_path / "research.db")
    with TestClient(create_app(settings)) as client:
        store = Store(settings.research_db)
        project_id, run_id = store.create(ProjectInput(idea="Open a coffee shop", location="Lyon"), "live")
        store.finish(run_id, "partial", "Saved research")
        assert client.post(f"/api/projects/{project_id}/prototype").status_code == 409
