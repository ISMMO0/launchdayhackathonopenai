import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .models import AnalystOutput, Candidate, Finding, Mode, Pin, ProjectInput, Status
from .prototype import PrototypeSite

SUMMARY = """
SELECT p.*, r.id AS run_id, r.mode, r.status, r.started_at, r.finished_at, r.message
FROM projects AS p JOIN runs AS r ON r.project_id = p.id
"""


def now() -> datetime:
    return datetime.now(timezone.utc)


class RunInProgress(Exception):
    pass


class Store:
    def __init__(self, path: Path, *, read_only: bool = False):
        self.path = path.resolve()
        self.read_only = read_only

    @contextmanager
    def connect(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        uri = self.path.as_uri() + ("?mode=ro" if self.read_only else "")
        db = sqlite3.connect(uri, uri=True, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.commit()
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(Path(__file__).with_name("schema.sql").read_text())

    @staticmethod
    def _event(db: sqlite3.Connection, run_id: str, stage: str, message: str) -> None:
        db.execute(
            "INSERT INTO events (run_id, stage, message, at) VALUES (?, ?, ?, ?)",
            (run_id, stage, message, now().isoformat()),
        )

    def event(self, run_id: str, stage: str, message: str) -> None:
        with self.connect(write=True) as db:
            self._event(db, run_id, stage, message)

    def create(self, request: ProjectInput, mode: Mode) -> tuple[str, str]:
        project_id, run_id, timestamp = str(uuid4()), str(uuid4()), now().isoformat()
        with self.connect(write=True) as db:
            if db.execute("SELECT 1 FROM runs WHERE status = 'running'").fetchone():
                raise RunInProgress
            db.execute("INSERT INTO projects VALUES (?, ?, ?, ?)",
                       (project_id, request.idea, request.location, timestamp))
            db.execute(
                "INSERT INTO runs (id, project_id, mode, status, started_at) VALUES (?, ?, ?, 'running', ?)",
                (run_id, project_id, mode, timestamp),
            )
            self._event(db, run_id, "scout", "Research started.")
        return project_id, run_id

    def save_candidates(self, project_id: str, run_id: str, candidates: list[Candidate]) -> list[int]:
        links = []
        with self.connect(write=True) as db:
            for index, company in enumerate(candidates):
                db.execute("INSERT INTO companies (domain) VALUES (?) ON CONFLICT DO NOTHING", (company.domain,))
                company_id = db.execute(
                    "SELECT id FROM companies WHERE domain = ?", (company.domain,),
                ).fetchone()["id"]
                link_id = db.execute(
                    """INSERT INTO project_companies (project_id, company_id, position, name, website, discovery)
                    VALUES (?, ?, ?, ?, ?, ?)""",
                    (project_id, company_id, index, company.name, company.website, company.discovery.model_dump_json()),
                ).lastrowid
                links.append(link_id)
            message = f"{len(links)} competitors identified." if links else "No competitors with eligible sources found."
            self._event(db, run_id, "scout", message)
        return links

    def save_finding(self, run_id: str, link_id: int, name: str, finding: Finding) -> None:
        with self.connect(write=True) as db:
            for fact in finding.facts:
                db.execute(
                    """INSERT INTO facts (link_id, kind, statement, evidence_note, observed_date,
                    source_url, source_title, source_method, retrieved_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (link_id, fact.kind, fact.statement, fact.evidence_note,
                     fact.observed_date.isoformat() if fact.observed_date else None,
                     fact.source.url, fact.source.title, fact.source.method,
                     fact.source.retrieved_at.isoformat() if fact.source.retrieved_at else None),
                )
            db.execute("UPDATE project_companies SET status = ?, pin = ? WHERE id = ?", (
                "researched" if finding.facts else "unverified",
                finding.pin.model_dump_json() if finding.pin else None,
                link_id,
            ))
            message = (f"{name}: {len(finding.facts)} sourced findings saved."
                       if finding.facts else f"{name}: no eligible findings saved.")
            self._event(db, run_id, "research", message)

    def _finish(
        self, db: sqlite3.Connection, run_id: str, status: Status, message: str, analysis: AnalystOutput | None,
    ) -> None:
        updated = db.execute(
            """UPDATE runs SET status = ?, message = ?, analysis = ?, finished_at = ?
            WHERE id = ? AND status = 'running'""",
            (status, message, analysis.model_dump_json() if analysis else None, now().isoformat(), run_id),
        )
        if updated.rowcount:
            self._event(db, run_id, "outcome", message)

    def finish(self, run_id: str, status: Status, message: str, analysis: AnalystOutput | None = None) -> None:
        with self.connect(write=True) as db:
            self._finish(db, run_id, status, message, analysis)

    def mark_interrupted(self) -> None:
        with self.connect(write=True) as db:
            rows = db.execute("SELECT id FROM runs WHERE status = 'running'").fetchall()
            for row in rows:
                self._finish(db, row["id"], "interrupted", "The server stopped during research. Saved findings are available.", None)
            db.execute("UPDATE prototypes SET status = 'failed' WHERE status = 'building'")

    def get_prototype(self, project_id: str) -> dict | None:
        with self.connect() as db:
            row = db.execute("SELECT status, site FROM prototypes WHERE project_id = ?", (project_id,)).fetchone()
            if row is None:
                return None
            return {"status": row["status"], "site": json.loads(row["site"]) if row["site"] else None}

    def start_prototype(self, project_id: str) -> bool:
        with self.connect(write=True) as db:
            result = db.execute(
                """INSERT INTO prototypes (project_id, status) VALUES (?, 'building')
                ON CONFLICT(project_id) DO UPDATE SET status = 'building'
                WHERE prototypes.status = 'failed'""", (project_id,),
            )
            return result.rowcount == 1

    def finish_prototype(self, project_id: str, site: PrototypeSite | None) -> None:
        with self.connect(write=True) as db:
            db.execute(
                "UPDATE prototypes SET status = ?, site = ? WHERE project_id = ? AND status = 'building'",
                ("ready" if site else "failed", site.model_dump_json() if site else None, project_id),
            )

    def list_projects(self, limit: int = 25, offset: int = 0) -> list[dict]:
        with self.connect() as db:
            return [dict(row) for row in db.execute(
                SUMMARY + " ORDER BY p.created_at DESC, p.id DESC LIMIT ? OFFSET ?", (limit, offset),
            )]

    def get_project(self, project_id: str) -> dict | None:
        with self.connect() as db:
            summary = db.execute(SUMMARY + " WHERE p.id = ?", (project_id,)).fetchone()
            if summary is None:
                return None
            run_id = summary["run_id"]
            companies = [
                dict(row) for row in db.execute(
                    """SELECT pc.*, c.domain FROM project_companies pc JOIN companies c ON c.id = pc.company_id
                    WHERE pc.project_id = ? ORDER BY pc.position""", (project_id,),
                )
            ]
            for company in companies:
                for field in ("discovery", "pin"):
                    company[field] = json.loads(company[field]) if company[field] else None
                company["facts"] = [
                    self._read_fact(row) for row in db.execute(
                        "SELECT * FROM facts WHERE link_id = ? ORDER BY id", (company["id"],),
                    )
                ]
            events = [dict(row) for row in db.execute(
                "SELECT id, stage, message, at FROM events WHERE run_id = ? ORDER BY id", (run_id,),
            )]
            analysis = db.execute("SELECT analysis FROM runs WHERE id = ?", (run_id,)).fetchone()["analysis"]
            return dict(summary) | {"companies": companies, "events": events, "analysis": json.loads(analysis) if analysis else None}

    @staticmethod
    def _read_fact(row: sqlite3.Row) -> dict:
        return {
            "id": row["id"], "kind": row["kind"], "statement": row["statement"],
            "evidence_note": row["evidence_note"], "observed_date": row["observed_date"],
            "source": {"url": row["source_url"], "title": row["source_title"],
                       "method": row["source_method"], "retrieved_at": row["retrieved_at"]},
        }

    def get_geocode(self, cache_key: str) -> tuple[bool, Pin | None]:
        with self.connect() as db:
            row = db.execute("SELECT result FROM geocodes WHERE cache_key = ?", (cache_key,)).fetchone()
            if row is None:
                return False, None
            return True, Pin.model_validate_json(row["result"]) if row["result"] else None

    def save_geocode(self, cache_key: str, pin: Pin | None) -> None:
        with self.connect(write=True) as db:
            db.execute(
                """INSERT INTO geocodes (cache_key, result, checked_at) VALUES (?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET result = excluded.result, checked_at = excluded.checked_at""",
                (cache_key, pin.model_dump_json() if pin else None, now().isoformat()),
            )
