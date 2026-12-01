"""With TEST_DATABASE_URL set, every Store in the suite uses PostgreSQL instead of its SQLite file.

Each SQLite path maps to its own schema, so tests stay isolated and a store reopened on the same
path (a restart) sees the same data. Without the variable, the suite runs on SQLite as before.
"""
import hashlib
import os
from pathlib import Path

import pytest

from launchday import store as store_module

POSTGRES = os.environ.get("TEST_DATABASE_URL", "")


@pytest.fixture(autouse=True)
def postgres_store(monkeypatch):
    if not POSTGRES:
        yield
        return
    import psycopg

    schemas: list[str] = []
    stores: list[store_module.Store] = []
    original = store_module.Store.__init__

    def init(self, target, *, read_only=False):
        if store_module.is_postgres(target):
            original(self, target, read_only=read_only)
        else:
            path = Path(target).resolve()
            schema = "t_" + hashlib.sha256(str(path).encode()).hexdigest()[:16]
            if schema not in schemas:
                with psycopg.connect(POSTGRES, autocommit=True) as connection:
                    connection.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
                    connection.execute(f"CREATE SCHEMA {schema}")
                schemas.append(schema)
            separator = "&" if "?" in POSTGRES else "?"
            original(self, f"{POSTGRES}{separator}options=-csearch_path%3D{schema}", read_only=read_only)
            self.path = path                       # tests reopen stores by path
        stores.append(self)

    monkeypatch.setattr(store_module.Store, "__init__", init)
    yield
    for store in stores:
        store.close()
    with psycopg.connect(POSTGRES, autocommit=True) as connection:
        for schema in schemas:
            connection.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")


def pytest_configure(config):
    config.addinivalue_line("markers", "sqlite_only: checks SQLite files or SQLite migrations; skipped on PostgreSQL")


def pytest_collection_modifyitems(config, items):
    if POSTGRES:
        skip = pytest.mark.skip(reason="SQLite-specific migration test")
        for item in items:
            if "sqlite_only" in item.keywords:
                item.add_marker(skip)
