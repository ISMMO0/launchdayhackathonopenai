import hashlib
import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from .models import (
    AnalystOutput, Candidate, Finding, Mode, Outcome, Pin, ProjectInput, Status, fact_slot, fact_value,
)

from .prototype import PrototypeSite

MIGRATIONS = Path(__file__).with_name("migrations")
SUMMARY = """
SELECT p.id, p.user_id, p.idea, p.location, p.created_at, r.id AS run_id, r.mode, r.status, r.started_at, r.finished_at, r.message
FROM projects AS p JOIN runs AS r ON r.project_id = p.id
"""
INTERRUPTED = "The server stopped during research. Saved findings are available."


def now() -> datetime:
    return datetime.now(timezone.utc)


class RunInProgress(Exception):
    pass


class JobInProgress(Exception):
    pass


class EmailTaken(Exception):
    pass


class ServerBusy(Exception):
    """The server-wide cap on simultaneous research runs is reached."""


class PlanNoteError(Exception):
    """A chat answer cannot be added to the plan. `code` is one of: not_found, unsupported, no_plan."""

    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code, self.detail = code, detail


# plan_revisions.trigger keeps its original CHECK (migration 0002 is never edited), so a revision
# made from the chat is stored as 'upgrade' with a `chat:<message id>` source and reported as 'chat'.
PLAN_TRIGGER = "CASE WHEN source_id LIKE 'chat:%' THEN 'chat' ELSE trigger END AS trigger"
ANSWER_ORIGINS = ("saved_data", "web_research")


def _json(value: str | None):
    return json.loads(value) if value else None


def is_postgres(target: object) -> bool:
    return isinstance(target, str) and target.startswith(("postgres://", "postgresql://"))


class PgRow(tuple):
    """A Postgres row with sqlite3.Row's interface: access by index or column name, and dict(row)."""
    names: tuple[str, ...] = ()

    def __getitem__(self, key):
        return tuple.__getitem__(self, self.names.index(key) if isinstance(key, str) else key)

    def keys(self) -> list[str]:
        return list(self.names)


def _pg_rows(cursor):
    names = tuple(column.name for column in cursor.description or ())

    def make(values):
        row = PgRow(values)
        row.names = names
        return row
    return make


class PgConnection:
    """The subset of sqlite3.Connection the store uses, over psycopg.

    Queries are written once, in SQLite syntax: `?` placeholders become `%s` and INSERT OR IGNORE
    becomes ON CONFLICT DO NOTHING. Everything else in the store's SQL is valid in both databases.
    """

    def __init__(self, connection):
        self.connection = connection

    def execute(self, sql: str, params: tuple | list = ()):
        sql = sql.replace("%", "%%").replace("?", "%s")
        if sql.lstrip().startswith("INSERT OR IGNORE"):
            sql = sql.replace("INSERT OR IGNORE", "INSERT", 1) + " ON CONFLICT DO NOTHING"
        return self.connection.execute(sql, tuple(params))


class Store:
    """Business data in SQLite (a file path, the default) or PostgreSQL (a postgresql:// URL, e.g. Aiven)."""

    def __init__(self, target: Path | str, *, read_only: bool = False):
        self.postgres = is_postgres(target)
        self.url = target if self.postgres else None
        self.path = None if self.postgres else Path(target).resolve()
        self.read_only = read_only
        self.pool = None

    def _pool(self):
        if self.pool is None:
            from psycopg_pool import ConnectionPool
            self.pool = ConnectionPool(self.url, min_size=1, max_size=10, open=True,
                                       kwargs={"row_factory": _pg_rows, "autocommit": False})
        return self.pool

    @contextmanager
    def connect(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        if self.postgres:
            with self._pool().connection() as connection:
                # A write transaction takes one shared lock, like SQLite's BEGIN IMMEDIATE: checks such
                # as "no other run is active" and the insert that follows cannot interleave.
                if write:
                    connection.execute("SELECT pg_advisory_xact_lock(7210414)")
                yield PgConnection(connection)  # the pool commits on success and rolls back on error
            return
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

    def close(self) -> None:
        if self.pool is not None:
            self.pool.close()
            self.pool = None

    def initialize(self) -> None:
        if not self.postgres:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.connect() as db:
                db.commit()
                db.execute("PRAGMA journal_mode = WAL")
        self.migrate()

    def migrate(self) -> list[str]:
        """Apply versioned SQL files once each, in order. 0001 is the MVP schema and is a no-op on an MVP database."""
        if self.postgres:
            return self._migrate_postgres()
        applied = []
        for path in sorted(MIGRATIONS.glob("[0-9]*.sql")):
            db = sqlite3.connect(self.path, timeout=5, isolation_level=None)
            try:
                db.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
                db.execute("BEGIN IMMEDIATE")
                if db.execute("SELECT 1 FROM schema_migrations WHERE version = ?", (path.stem,)).fetchone():
                    db.execute("ROLLBACK")
                    continue
                try:
                    for statement in path.read_text().split(";"):
                        if any(line.strip() and not line.strip().startswith("--") for line in statement.splitlines()):
                            db.execute(statement)
                    db.execute("INSERT INTO schema_migrations VALUES (?, ?)", (path.stem, now().isoformat()))
                    db.execute("COMMIT")
                except BaseException:
                    db.execute("ROLLBACK")
                    raise
                applied.append(path.stem)
            finally:
                db.close()
        return applied

    def _migrate_postgres(self) -> list[str]:
        """PostgreSQL has its own numbered files (migrations/postgres), applied once each under one lock."""
        applied = []
        with self.connect(write=True) as db:
            db.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
            for path in sorted((MIGRATIONS / "postgres").glob("[0-9]*.sql")):
                version = "pg-" + path.stem
                if db.execute("SELECT 1 FROM schema_migrations WHERE version = ?", (version,)).fetchone():
                    continue
                db.connection.execute(path.read_text())
                db.execute("INSERT INTO schema_migrations VALUES (?, ?)", (version, now().isoformat()))
                applied.append(version)
        return applied

    @staticmethod
    def _event(db: sqlite3.Connection, run_id: str, stage: str, message: str, *,
               job_id: str | None = None, dedupe: str | None = None) -> None:
        # `dedupe` makes a progress event idempotent when a stage is replayed after a resume.
        db.execute(
            "INSERT OR IGNORE INTO events (run_id, stage, message, at, job_id, dedupe) VALUES (?, ?, ?, ?, ?, ?)",
            (run_id, stage, message, now().isoformat(), job_id, dedupe),
        )

    def event(self, run_id: str, stage: str, message: str, *, job_id: str | None = None,
              dedupe: str | None = None) -> None:
        with self.connect(write=True) as db:
            self._event(db, run_id, stage, message, job_id=job_id, dedupe=dedupe)

    # ---- stage records: one row per completed stage, written with that stage's domain rows ----

    @staticmethod
    def _stage(db: sqlite3.Connection, run_id: str, stage: str, key: str = ""):
        row = db.execute("SELECT * FROM run_stages WHERE run_id = ? AND stage = ? AND key = ?",
                         (run_id, stage, key)).fetchone()
        return (dict(row) | {"output": _json(row["output"])}) if row else None

    @staticmethod
    def _save_stage(db: sqlite3.Connection, run_id: str, stage: str, key: str, output, meta: dict | None) -> None:
        meta = meta or {}
        db.execute(
            "INSERT INTO run_stages VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (run_id, stage, key, json.dumps(output), meta.get("skill"), meta.get("skill_version"),
             meta.get("skill_sha256"), meta.get("model"), now().isoformat()),
        )

    def stage(self, run_id: str, stage: str, key: str = "") -> dict | None:
        with self.connect() as db:
            return self._stage(db, run_id, stage, key)

    def save_stage(self, run_id: str, stage: str, output, meta: dict | None = None, *, key: str = "",
                   event: tuple[str, str, str] | None = None, job_id: str | None = None) -> None:
        """Record a stage output once. `event` is (events.run_id, stage, message)."""
        with self.connect(write=True) as db:
            if self._stage(db, run_id, stage, key):
                return
            self._save_stage(db, run_id, stage, key, output, meta)
            if event:
                self._event(db, event[0], event[1], event[2], job_id=job_id, dedupe=f"{run_id}:{stage}:{key}")

    def stages(self, run_id: str) -> list[dict]:
        with self.connect() as db:
            return [dict(row) | {"output": _json(row["output"])} for row in db.execute(
                "SELECT * FROM run_stages WHERE run_id = ? ORDER BY at, stage, key", (run_id,))]

    @staticmethod
    def _admit(db: sqlite3.Connection, user_id: str | None, max_active: int | None) -> None:
        """One active run per account, and at most `max_active` across the server (None: no server cap)."""
        owner, args = ("p.user_id IS NULL", ()) if user_id is None else ("p.user_id = ?", (user_id,))
        if db.execute(f"""SELECT 1 FROM runs r JOIN projects p ON p.id = r.project_id
                      WHERE r.status = 'running' AND {owner}""", args).fetchone():
            raise RunInProgress
        if max_active and db.execute("SELECT count(*) FROM runs WHERE status = 'running'").fetchone()[0] >= max_active:
            raise ServerBusy

    def create(self, request: ProjectInput, mode: Mode, user_id: str | None = None, *,
               max_active: int | None = None) -> tuple[str, str]:
        project_id, run_id, timestamp = str(uuid4()), str(uuid4()), now().isoformat()
        with self.connect(write=True) as db:
            self._admit(db, user_id, max_active)
            db.execute("INSERT INTO projects (id, idea, location, created_at, request, user_id) VALUES (?, ?, ?, ?, ?, ?)",
                       (project_id, request.idea, request.location or "", timestamp, request.model_dump_json(), user_id))
            db.execute(
                "INSERT INTO runs (id, project_id, mode, status, started_at) VALUES (?, ?, ?, 'running', ?)",
                (run_id, project_id, mode, timestamp),
            )
            self._event(db, run_id, "scout", "Research started.")
        return project_id, run_id

    def request(self, project_id: str) -> ProjectInput:
        """The founder's request. MVP projects have no stored request, so idea and location are used."""
        with self.connect() as db:
            row = db.execute("SELECT idea, location, request FROM projects WHERE id = ?", (project_id,)).fetchone()
        if row["request"]:
            return ProjectInput.model_validate_json(row["request"])
        return ProjectInput(idea=row["idea"], location=row["location"] or None)

    def save_brief(self, project_id: str, request: ProjectInput, brief: dict | None) -> None:
        with self.connect(write=True) as db:
            db.execute("UPDATE projects SET idea = ?, location = ?, request = ?, brief = ? WHERE id = ?",
                       (request.idea, request.location or "", request.model_dump_json(),
                        json.dumps(brief) if brief else None, project_id))

    def save_candidates(self, project_id: str, run_id: str, candidates: list[Candidate], *,
                        owner: str | None = None, meta: dict | None = None, stage: str = "scout") -> list[int]:
        """Link competitors to the project. `owner` is the run or job whose stage record makes this idempotent."""
        owner = owner or run_id
        job_id = owner if owner != run_id else None
        with self.connect(write=True) as db:
            done = self._stage(db, owner, stage)
            if done:
                return done["output"]["links"]
            links = []
            position = db.execute("SELECT count(*) FROM project_companies WHERE project_id = ?", (project_id,)).fetchone()[0]
            for company in candidates:
                db.execute("INSERT INTO companies (domain) VALUES (?) ON CONFLICT DO NOTHING", (company.domain,))
                company_id = db.execute(
                    "SELECT id FROM companies WHERE domain = ?", (company.domain,),
                ).fetchone()["id"]
                if db.execute("SELECT 1 FROM project_companies WHERE project_id = ? AND company_id = ?",
                              (project_id, company_id)).fetchone():
                    continue
                link_id = db.execute(
                    """INSERT INTO project_companies (project_id, company_id, position, name, website, discovery, added_by)
                    VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING id""",
                    (project_id, company_id, position + len(links), company.name, company.website,
                     company.discovery.model_dump_json(), job_id),
                ).fetchone()["id"]
                links.append(link_id)
            if job_id:
                message = f"{len(links)} new competitors added." if links else "No new eligible competitors found."
            else:
                message = f"{len(links)} competitors identified." if links else "No competitors with eligible sources found."
            self._event(db, run_id, "upgrader" if job_id else "scout", message, job_id=job_id)
            self._save_stage(db, owner, stage, "", {"links": links}, meta)
        return links

    @staticmethod
    def _insert_fact(db: sqlite3.Connection, link_id: int, fact, origin: str) -> int:
        details = fact.details.model_dump(exclude_none=True) if fact.details else None
        stamp = now().isoformat()
        return db.execute(
            """INSERT INTO facts (link_id, kind, statement, evidence_note, observed_date, source_url, source_title,
            source_method, retrieved_at, details, slot, origin, created_at, verified_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id""",
            (link_id, fact.kind, fact.statement, fact.evidence_note,
             fact.observed_date.isoformat() if fact.observed_date else None,
             fact.source.url, fact.source.title, fact.source.method,
             fact.source.retrieved_at.isoformat() if fact.source.retrieved_at else None,
             json.dumps(details) if details else None, fact_slot(fact.kind, fact.statement, details, fact.source.url),
             origin, stamp, stamp),
        ).fetchone()["id"]

    def save_finding(self, run_id: str, link_id: int, name: str, finding: Finding, *, meta: dict | None = None,
                     failed: bool = False) -> dict:
        """First research of one competitor: facts, status, activity and the stage record in one transaction."""
        with self.connect(write=True) as db:
            done = self._stage(db, run_id, "research", str(link_id))
            if done:
                return done["output"]
            for fact in finding.facts:
                self._insert_fact(db, link_id, fact, run_id)
            db.execute("UPDATE project_companies SET status = ?, pin = ?, notes = ? WHERE id = ?", (
                "researched" if finding.facts else "unverified",
                finding.pin.model_dump_json() if finding.pin else None,
                json.dumps(finding.notes) if finding.notes else None,
                link_id,
            ))
            message = (f"{name}: {len(finding.facts)} sourced findings saved."
                       if finding.facts else f"{name}: no eligible findings saved.")
            self._event(db, run_id, "research", message)
            output = {"link_id": link_id, "facts": len(finding.facts), "failed": failed}
            self._save_stage(db, run_id, "research", str(link_id), output, meta)
            return output

    def merge_finding(self, job_id: str, run_id: str, link_id: int, name: str, finding: Finding, *,
                      agent: str, meta: dict | None = None, failed: bool = False) -> dict:
        """Refresh one competitor without overwriting or deleting evidence.

        - Same identity, same comparable value (or a text fact from the same page, however it is
          worded): the stored fact is re-verified. No new fact, no change, no plan regeneration.
        - Same identity, different comparable value: `changed`. The new fact is added and the old one
          is kept and linked as superseded (before/after provenance).
        - New identity (new item, new source, or a currency/unit switch that cannot be compared):
          `observed`, a newly observed claim. It is added beside the existing facts; it does not
          assert that the market changed.
        - Stored facts that were not seen again are untouched: unreachable is not withdrawn.
        `eligible` counts changes plus observations that add a comparable value or a missing kind.
        """
        with self.connect(write=True) as db:
            done = self._stage(db, job_id, "research", str(link_id))
            if done:
                return done["output"]
            current, texts, kinds_before = {}, set(), set()
            for row in db.execute("SELECT * FROM facts WHERE link_id = ? AND superseded_by IS NULL ORDER BY id", (link_id,)):
                details = _json(row["details"])
                slot = fact_slot(row["kind"], row["statement"], details, row["source_url"])
                current[slot] = (row["id"], fact_value(row["kind"], row["statement"], details))
                texts.add((row["kind"], " ".join(row["statement"].casefold().split())))
                kinds_before.add(row["kind"])
            counts = {"link_id": link_id, "observed": 0, "changed": 0, "verified": 0, "eligible": 0, "failed": failed}
            stamp = now().isoformat()
            for fact in finding.facts:
                details = fact.details.model_dump(exclude_none=True) if fact.details else None
                slot = fact_slot(fact.kind, fact.statement, details, fact.source.url)
                value = fact_value(fact.kind, fact.statement, details)
                old = current.get(slot)
                same_text = (fact.kind, " ".join(fact.statement.casefold().split())) in texts
                if (old and (value is None or old[1] == value)) or (value is None and same_text):
                    if old:
                        db.execute("UPDATE facts SET verified_at = ? WHERE id = ?", (stamp, old[0]))
                    counts["verified"] += 1
                    continue
                new_id = self._insert_fact(db, link_id, fact, job_id)
                if old:
                    db.execute("UPDATE facts SET superseded_by = ? WHERE id = ?", (new_id, old[0]))
                change = "changed" if old else "observed"
                db.execute(
                    "INSERT INTO fact_changes (job_id, link_id, change, before_fact_id, after_fact_id, at) VALUES (?, ?, ?, ?, ?, ?)",
                    (job_id, link_id, change, old[0] if old else None, new_id, stamp))
                current[slot] = (new_id, value)
                counts[change] += 1
                if old or value is not None or fact.kind not in kinds_before:
                    counts["eligible"] += 1
            link = db.execute("SELECT pin, notes FROM project_companies WHERE id = ?", (link_id,)).fetchone()
            kinds = {row["kind"] for row in db.execute(
                "SELECT DISTINCT kind FROM facts WHERE link_id = ? AND superseded_by IS NULL", (link_id,))}
            notes = {k: v for k, v in ((_json(link["notes"]) or {}) | finding.notes).items() if k not in kinds}
            db.execute("UPDATE project_companies SET status = ?, pin = ?, notes = ? WHERE id = ?", (
                "researched" if kinds else "unverified",
                link["pin"] or (finding.pin.model_dump_json() if finding.pin else None),
                json.dumps(notes) if notes else None, link_id))
            if counts["observed"] or counts["changed"]:
                message = (f"{name}: {counts['changed']} confirmed value changes, {counts['observed']} newly observed "
                           "claims saved with provenance.")
            elif failed:
                message = f"{name}: could not be checked. Stored findings are unchanged."
            else:
                message = f"{name}: no change. {counts['verified']} stored findings re-verified."
            self._event(db, run_id, agent, message, job_id=job_id)
            self._save_stage(db, job_id, "research", str(link_id), counts, meta)
            return counts

    def _finish(
        self, db: sqlite3.Connection, run_id: str, status: Status, message: str, analysis: AnalystOutput | None,
        outcome: Outcome | None = None, clarification: list[dict] | None = None,
    ) -> None:
        updated = db.execute(
            """UPDATE runs SET status = ?, message = ?, analysis = COALESCE(?, analysis), finished_at = ?,
            outcome = ?, clarification = ? WHERE id = ? AND status = 'running'""",
            (status, message, analysis.model_dump_json() if analysis else None, now().isoformat(),
             outcome or status, json.dumps(clarification) if clarification else None, run_id),
        )
        if updated.rowcount:
            self._event(db, run_id, "outcome", message)

    def finish(self, run_id: str, status: Status, message: str, analysis: AnalystOutput | None = None, *,
               outcome: Outcome | None = None, clarification: list[dict] | None = None) -> None:
        with self.connect(write=True) as db:
            self._finish(db, run_id, status, message, analysis, outcome, clarification)

    def reopen(self, run_id: str, message: str, *, max_active: int | None = None) -> None:
        """Explicit resume of a stopped run. Keeps the one-active-run-per-account rule."""
        with self.connect(write=True) as db:
            owner = db.execute("SELECT p.user_id FROM runs r JOIN projects p ON p.id = r.project_id WHERE r.id = ?",
                               (run_id,)).fetchone()
            self._admit(db, owner["user_id"], max_active)
            db.execute("""UPDATE runs SET status = 'running', outcome = NULL, clarification = NULL,
                       message = NULL, finished_at = NULL WHERE id = ?""", (run_id,))
            self._event(db, run_id, "scout", message)

    def set_analysis(self, run_id: str, analysis: AnalystOutput) -> None:
        with self.connect(write=True) as db:
            db.execute("UPDATE runs SET analysis = ? WHERE id = ?", (analysis.model_dump_json(), run_id))

    def mark_interrupted(self) -> None:
        with self.connect(write=True) as db:
            rows = db.execute("SELECT id FROM runs WHERE status = 'running'").fetchall()
            for row in rows:
                self._finish(db, row["id"], "interrupted", INTERRUPTED, None)
            for row in db.execute("SELECT id, project_id, kind FROM jobs WHERE status = 'running'").fetchall():
                self._finish_job(db, row["id"], "interrupted", "The server stopped during this job. Saved evidence is kept.")

            db.execute("UPDATE prototypes SET status = 'failed' WHERE status = 'building'")

    # ---- launch plan revisions ----

    def save_plan(self, project_id: str, run_id: str, source_id: str, trigger: str,
                  build: Callable[[int, str, list], tuple[str, dict, str | None, dict]], meta: dict | None = None) -> int:
        """Append a plan revision. One revision per run or job (`source_id`); earlier revisions are never touched."""
        job_id = source_id if source_id != run_id else None
        with self.connect(write=True) as db:
            row = db.execute("SELECT revision FROM plan_revisions WHERE source_id = ?", (source_id,)).fetchone()
            if row:
                return row["revision"]
            revision = db.execute("SELECT COALESCE(MAX(revision), 0) + 1 FROM plan_revisions WHERE project_id = ?",
                                  (project_id,)).fetchone()[0]
            created = now().isoformat()
            previous = db.execute("SELECT structure FROM plan_revisions WHERE project_id = ? ORDER BY revision DESC LIMIT 1",
                                  (project_id,)).fetchone()
            # Notes added from the project chat are retained by every later revision.
            notes = (_json(previous["structure"]) or {}).get("research_notes", []) if previous else []
            markdown, structure, change_summary, provenance = build(revision, created, notes)
            db.execute(
                """INSERT INTO plan_revisions (project_id, revision, source_id, trigger, markdown, structure,
                change_summary, provenance, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (project_id, revision, source_id, trigger, markdown, json.dumps(structure), change_summary,
                 json.dumps(provenance), created))
            self._save_stage(db, source_id, "plan", "", {"revision": revision}, meta)
            self._event(db, run_id, "plan", f"Launch plan revision {revision} saved.", job_id=job_id,
                        dedupe=f"{source_id}:plan")
            return revision

    def list_plans(self, project_id: str) -> list[dict]:
        with self.connect() as db:
            return [dict(row) for row in db.execute(
f"""SELECT revision, {PLAN_TRIGGER}, source_id, change_summary, created_at, length(markdown) AS markdown_chars
                FROM plan_revisions WHERE project_id = ? ORDER BY revision DESC""", (project_id,))]

    def get_plan(self, project_id: str, revision: int | None = None) -> dict | None:
        with self.connect() as db:
            where, args = ("", (project_id,)) if revision is None else (" AND revision = ?", (project_id, revision))
            row = db.execute(f"SELECT * FROM plan_revisions WHERE project_id = ?{where} ORDER BY revision DESC LIMIT 1",
                             args).fetchone()
            if row is None:
                return None
            plan = dict(row)
            plan.pop("id")
            if plan["source_id"].startswith("chat:"):
                plan["trigger"] = "chat"
            return plan | {"structure": _json(row["structure"]), "provenance": _json(row["provenance"])}

    # ---- watcher / upgrader jobs ----

    def create_job(self, project_id: str, kind: str, trigger: str) -> str:
        job_id = str(uuid4())
        with self.connect(write=True) as db:
            self._create_job(db, job_id, project_id, kind, trigger)
        return job_id

    def _create_job(self, db: sqlite3.Connection, job_id: str, project_id: str, kind: str, trigger: str) -> None:
        run = db.execute("SELECT id, status FROM runs WHERE project_id = ?", (project_id,)).fetchone()
        if run["status"] == "running" or db.execute(
                "SELECT 1 FROM jobs WHERE project_id = ? AND status = 'running'", (project_id,)).fetchone():
            raise JobInProgress
        db.execute("INSERT INTO jobs (id, project_id, kind, trigger, status, started_at) VALUES (?, ?, ?, ?, 'running', ?)",
                   (job_id, project_id, kind, trigger, now().isoformat()))
        label = "Watcher" if kind == "watch" else "Upgrader"
        self._event(db, run["id"], "watcher" if kind == "watch" else "upgrader",
                    f"{label} job started ({trigger}).", job_id=job_id)

    def reopen_job(self, job_id: str) -> None:
        with self.connect(write=True) as db:
            job = db.execute("SELECT project_id FROM jobs WHERE id = ?", (job_id,)).fetchone()
            run = db.execute("SELECT status FROM runs WHERE project_id = ?", (job["project_id"],)).fetchone()
            if run["status"] == "running" or db.execute(
                    "SELECT 1 FROM jobs WHERE project_id = ? AND status = 'running'", (job["project_id"],)).fetchone():
                raise JobInProgress
            db.execute("UPDATE jobs SET status = 'running', message = NULL, finished_at = NULL WHERE id = ?", (job_id,))

    def _finish_job(self, db: sqlite3.Connection, job_id: str, status: str, message: str,
                    summary: dict | None = None, revision: int | None = None) -> None:
        updated = db.execute(
            """UPDATE jobs SET status = ?, message = ?, summary = COALESCE(?, summary), revision = COALESCE(?, revision),
            finished_at = ? WHERE id = ? AND status = 'running'""",
            (status, message, json.dumps(summary) if summary else None, revision, now().isoformat(), job_id))
        if updated.rowcount:
            job = db.execute("""SELECT j.kind, r.id AS run_id FROM jobs j JOIN runs r ON r.project_id = j.project_id
                             WHERE j.id = ?""", (job_id,)).fetchone()
            self._event(db, job["run_id"], "watcher" if job["kind"] == "watch" else "upgrader", message, job_id=job_id)

    def finish_job(self, job_id: str, status: str, message: str, summary: dict | None = None,
                   revision: int | None = None) -> None:
        with self.connect(write=True) as db:
            self._finish_job(db, job_id, status, message, summary, revision)

    def get_job(self, job_id: str) -> dict | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None:
                return None
            events = [dict(e) for e in db.execute(
                "SELECT id, stage, message, at FROM events WHERE job_id = ? ORDER BY id", (job_id,))]
            return dict(row) | {"summary": _json(row["summary"]), "events": events,
                                "changes": self._changes(db, "c.job_id = ?", job_id)}

    def list_jobs(self, project_id: str) -> list[dict]:
        with self.connect() as db:
            return [dict(row) | {"summary": _json(row["summary"])} for row in db.execute(
                "SELECT * FROM jobs WHERE project_id = ? ORDER BY started_at DESC, id DESC", (project_id,))]

    def _changes(self, db: sqlite3.Connection, where: str, value: str) -> list[dict]:
        rows = db.execute(
            f"""SELECT c.id, c.job_id, c.change, c.at, c.before_fact_id, c.after_fact_id, pc.name AS competitor
            FROM fact_changes c JOIN project_companies pc ON pc.id = c.link_id WHERE {where} ORDER BY c.id""", (value,))
        changes = []
        for row in rows:
            change = dict(row)
            for side in ("before", "after"):
                fact_id = change.pop(f"{side}_fact_id")
                fact = db.execute("SELECT * FROM facts WHERE id = ?", (fact_id,)).fetchone() if fact_id else None
                change[side] = self._read_fact(fact) if fact else None
            changes.append(change)
        return changes

    def evidence_changes(self, project_id: str) -> list[dict]:
        with self.connect() as db:
            return self._changes(db, "pc.project_id = ?", project_id)

    # ---- monitoring opt-in and due-time claims ----

    def set_monitor(self, project_id: str, agent: str, enabled: bool, next_due_at: datetime | None) -> None:
        with self.connect(write=True) as db:
            db.execute(
                """INSERT INTO monitors (project_id, agent, enabled, next_due_at, updated_at) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(project_id, agent) DO UPDATE SET enabled = excluded.enabled,
                next_due_at = excluded.next_due_at, updated_at = excluded.updated_at""",
                (project_id, agent, int(enabled), next_due_at.isoformat() if next_due_at and enabled else None,
                 now().isoformat()))

    def get_monitors(self, project_id: str) -> dict:
        with self.connect() as db:
            rows = {row["agent"]: row for row in db.execute("SELECT * FROM monitors WHERE project_id = ?", (project_id,))}
        return {agent: {"enabled": bool(rows[agent]["enabled"]) if agent in rows else False,
                        "next_due_at": rows[agent]["next_due_at"] if agent in rows else None}
                for agent in ("watch", "upgrade")}

    def claim_due(self, agent: str, at: datetime, interval: int, mode: str, limit: int) -> list[tuple[str, str | None]]:
        """Claim due monitors in one transaction: advance the due time from *now* (no catch-up) and create
        the job. A project that is busy is skipped for this interval. Returns (project_id, job_id or None)."""
        claimed = []
        with self.connect(write=True) as db:
            rows = db.execute(
                """SELECT m.project_id FROM monitors m JOIN runs r ON r.project_id = m.project_id
                WHERE m.agent = ? AND m.enabled = 1 AND m.next_due_at <= ? AND r.mode = ?
                ORDER BY m.next_due_at LIMIT ?""", (agent, at.isoformat(), mode, limit)).fetchall()
            for row in rows:
                db.execute("UPDATE monitors SET next_due_at = ? WHERE project_id = ? AND agent = ?",
                           ((at + timedelta(seconds=interval)).isoformat(), row["project_id"], agent))
                job_id = str(uuid4())
                try:
                    self._create_job(db, job_id, row["project_id"], agent, "schedule")
                except JobInProgress:
                    job_id = None
                claimed.append((row["project_id"], job_id))
        return claimed

    # ---- project chat: history, answer cache, saved web knowledge, plan notes. Every query is project-scoped. ----

    @staticmethod
    def _fingerprint(db: sqlite3.Connection, project_id: str) -> str:
        """Hash of everything a chat answer can rest on: current findings, evidence gaps, plan revision, web notes."""
        parts = [
            [tuple(row) for row in db.execute(
                """SELECT f.id, f.kind, f.statement, f.details, f.source_url FROM facts f
                JOIN project_companies pc ON pc.id = f.link_id
                WHERE pc.project_id = ? AND f.superseded_by IS NULL ORDER BY f.id""", (project_id,))],
            [tuple(row) for row in db.execute(
                "SELECT id, name, notes FROM project_companies WHERE project_id = ? ORDER BY id", (project_id,))],
            db.execute("SELECT COALESCE(MAX(revision), 0) FROM plan_revisions WHERE project_id = ?", (project_id,)).fetchone()[0],
            [row[0] for row in db.execute("SELECT id FROM knowledge WHERE project_id = ? ORDER BY id", (project_id,))],
            tuple(db.execute("SELECT idea, location, request, brief FROM projects WHERE id = ?", (project_id,)).fetchone()),
        ]
        return hashlib.sha256(json.dumps(parts).encode()).hexdigest()

    def chat_fingerprint(self, project_id: str) -> str:
        with self.connect() as db:
            return self._fingerprint(db, project_id)

    def knowledge(self, project_id: str) -> list[dict]:
        """Every saved web note of this project, oldest first. The caller selects what to show the model."""
        with self.connect() as db:
            return [dict(row) for row in db.execute("SELECT * FROM knowledge WHERE project_id = ? ORDER BY id", (project_id,))]

    @staticmethod
    def _messages(db: sqlite3.Connection, project_id: str, where: str, args: tuple) -> list[dict]:
        added = {row["source_id"]: row["revision"] for row in db.execute(
            "SELECT source_id, revision FROM plan_revisions WHERE project_id = ? AND source_id LIKE 'chat:%'", (project_id,))}
        rows = db.execute(f"SELECT * FROM chat_messages WHERE project_id = ? AND {where}", (project_id, *args))
        return [{
            "id": row["id"], "request_id": row["request_id"], "role": row["role"], "content": row["content"],
            "origin": row["origin"], "cached": row["cached_from"] is not None, "citations": _json(row["citations"]) or [],
            "plan_revision": row["plan_revision"], "added_revision": added.get(f"chat:{row['cached_from'] or row['id']}"),
            "created_at": row["created_at"],
        } for row in rows]

    def chat_messages(self, project_id: str, limit: int = 50) -> list[dict]:
        with self.connect() as db:
            return self._messages(db, project_id, "TRUE ORDER BY id DESC LIMIT ?", (limit,))[::-1]

    def chat_request(self, project_id: str, request_id: str) -> list[dict]:
        with self.connect() as db:
            return self._messages(db, project_id, "request_id = ? ORDER BY id", (request_id,))

    def chat_begin(self, project_id: str, request_id: str, content: str) -> None:
        with self.connect(write=True) as db:
            db.execute("""INSERT OR IGNORE INTO chat_messages (project_id, request_id, role, content, created_at)
                       VALUES (?, ?, 'user', ?, ?)""", (project_id, request_id, content, now().isoformat()))

    def chat_cached(self, project_id: str, question_hash: str, fingerprint: str, since: datetime) -> dict | None:
        with self.connect() as db:
            row = db.execute(
                """SELECT * FROM chat_messages WHERE project_id = ? AND question_hash = ? AND fingerprint = ?
                AND cacheable = 1 AND created_at >= ? ORDER BY id DESC LIMIT 1""",
                (project_id, question_hash, fingerprint, since.isoformat())).fetchone()
            return dict(row) | {"citations": _json(row["citations"]) or []} if row else None

    def chat_reply(self, project_id: str, request_id: str, content: str, origin: str, *, citations: list[dict] | None = None,
                   notes: list[dict] | None = None, question_hash: str | None = None, fingerprint: str | None = None,
                   cached_from: int | None = None, plan_revision: int | None = None) -> list[dict]:
        """Save the assistant reply once per submission. Web `notes` are saved as knowledge in the same
        transaction. The reply is reusable only if `fingerprint` (the evidence the answer was built on)
        still matches the stored evidence, and it is then keyed by the evidence including the new notes."""
        citations = list(citations or [])
        with self.connect(write=True) as db:
            if not db.execute("SELECT 1 FROM chat_messages WHERE project_id = ? AND request_id = ? AND role = 'assistant'",
                              (project_id, request_id)).fetchone():
                cacheable = bool(question_hash and fingerprint and fingerprint == self._fingerprint(db, project_id))
                stamp = now().isoformat()
                for note in notes or []:
                    source = note["source"]
                    db.execute(
                        """INSERT OR IGNORE INTO knowledge (project_id, statement, evidence_note, source_url, source_title,
                        source_method, retrieved_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                        (project_id, note["statement"], note["evidence_note"], source.url, source.title, source.method,
                         source.retrieved_at.isoformat() if source.retrieved_at else None, stamp))
                    row = db.execute("SELECT id FROM knowledge WHERE project_id = ? AND source_url = ? AND statement = ?",
                                     (project_id, source.url, note["statement"])).fetchone()
                    citations.append({"type": "knowledge", "id": row["id"], "label": f"W{row['id']}", "url": source.url,
                                      "title": source.title, "method": source.method, "statement": note["statement"]})
                db.execute(
                    """INSERT INTO chat_messages (project_id, request_id, role, content, origin, citations, question_hash,
                    fingerprint, cacheable, cached_from, plan_revision, created_at)
                    VALUES (?, ?, 'assistant', ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (project_id, request_id, content, origin, json.dumps(citations), question_hash,
                     self._fingerprint(db, project_id) if cacheable else None, int(cacheable), cached_from, plan_revision, stamp))
            return self._messages(db, project_id, "request_id = ? ORDER BY id", (request_id,))

    def last_answer(self, project_id: str, before_request: str) -> int | None:
        """ID of the latest assistant message before this submission, whatever its kind."""
        with self.connect() as db:
            row = db.execute("""SELECT id FROM chat_messages WHERE project_id = ? AND role = 'assistant' AND request_id != ?
                             ORDER BY id DESC LIMIT 1""", (project_id, before_request)).fetchone()
            return row["id"] if row else None

    def add_plan_note(self, project_id: str, message_id: int,
                      build: Callable[[dict, dict, int, str], tuple[str, dict, str]]) -> tuple[int, bool]:
        """Append a plan revision that adds one sourced chat answer as a supplemental note.

        Returns (revision, already_added). The previous revision is not modified. One revision per
        answer: a cached copy counts as the answer it was copied from."""
        with self.connect(write=True) as db:
            row = db.execute("SELECT * FROM chat_messages WHERE id = ? AND project_id = ? AND role = 'assistant'",
                             (message_id, project_id)).fetchone()
            if row is None:
                raise PlanNoteError("not_found", "That chat answer does not exist in this project.")
            citations = _json(row["citations"]) or []
            # The brief and the plan itself are not sources: adding them back to the plan would add nothing.
            if (row["origin"] not in ANSWER_ORIGINS or not row["content"].strip()
                    or not any(c["type"] in ("fact", "knowledge") for c in citations)):
                raise PlanNoteError("unsupported", "Only an answer that cites a saved finding or web note can be added to the plan.")
            source_id = f"chat:{row['cached_from'] or row['id']}"
            existing = db.execute("SELECT revision FROM plan_revisions WHERE source_id = ?", (source_id,)).fetchone()
            if existing:
                return existing["revision"], True
            latest = db.execute("SELECT * FROM plan_revisions WHERE project_id = ? ORDER BY revision DESC LIMIT 1",
                                (project_id,)).fetchone()
            if latest is None:
                raise PlanNoteError("no_plan", "This project has no launch plan yet, so there is nothing to add to. "
                                               "Finish its research run first.")
            question = db.execute("SELECT content FROM chat_messages WHERE project_id = ? AND request_id = ? AND role = 'user'",
                                  (project_id, row["request_id"])).fetchone()
            revision, created = latest["revision"] + 1, now().isoformat()
            note = {"message_id": row["cached_from"] or row["id"], "question": question["content"] if question else "",
                    "text": row["content"], "basis": row["origin"], "citations": citations, "added_at": created}
            markdown, structure, summary = build(_json(latest["structure"]), note, revision, created)
            db.execute(
                """INSERT INTO plan_revisions (project_id, revision, source_id, trigger, markdown, structure,
                change_summary, provenance, created_at) VALUES (?, ?, ?, 'upgrade', ?, ?, ?, ?, ?)""",
                (project_id, revision, source_id, markdown, json.dumps(structure), summary, latest["provenance"], created))
            run = db.execute("SELECT id FROM runs WHERE project_id = ?", (project_id,)).fetchone()
            self._event(db, run["id"], "plan", f"Launch plan revision {revision} saved (note added from chat).",
                        dedupe=f"{source_id}:plan")
            return revision, False

    def get_prototype(self, project_id: str) -> dict | None:
        with self.connect() as db:
            row = db.execute("SELECT status, site FROM prototypes WHERE project_id = ?", (project_id,)).fetchone()
            if row is None:
                return None
            return {"status": row["status"], "site": json.loads(row["site"]) if row["site"] else None}

    def start_prototype(self, project_id: str, *, replace: bool = False) -> bool:
        with self.connect(write=True) as db:
            result = db.execute(
                """INSERT INTO prototypes (project_id, status) VALUES (?, 'building')
                ON CONFLICT(project_id) DO UPDATE SET status = 'building'
                WHERE prototypes.status = 'failed' OR (? AND prototypes.status = 'ready')""", (project_id, replace),
            )
            return result.rowcount == 1

    def finish_prototype(self, project_id: str, site: PrototypeSite | dict | None) -> None:
        with self.connect(write=True) as db:
            db.execute(
                "UPDATE prototypes SET status = ?, site = ? WHERE project_id = ? AND status = 'building'",
                ("ready" if site else "failed", json.dumps(site) if isinstance(site, dict) else site.model_dump_json() if site else None, project_id),
            )

    def list_projects(self, user_id: str, limit: int = 25, offset: int = 0) -> list[dict]:
        """One account's projects, newest first."""
        with self.connect() as db:
            return [dict(row) for row in db.execute(
                SUMMARY + " WHERE p.user_id = ? ORDER BY p.created_at DESC, p.id DESC LIMIT ? OFFSET ?",
                (user_id, limit, offset),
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
                company["notes"] = _json(company["notes"]) or {}
                # Current evidence only. Superseded facts stay in the database (see evidence_changes).
                company["facts"] = [
                    self._read_fact(row) for row in db.execute(
                        "SELECT * FROM facts WHERE link_id = ? AND superseded_by IS NULL ORDER BY id", (company["id"],),
                    )
                ]
            events = [dict(row) for row in db.execute(
                "SELECT id, stage, message, at FROM events WHERE run_id = ? AND job_id IS NULL ORDER BY id", (run_id,),
            )]
            run = db.execute("SELECT analysis, outcome, clarification FROM runs WHERE id = ?", (run_id,)).fetchone()
            extra = db.execute("SELECT request, brief FROM projects WHERE id = ?", (project_id,)).fetchone()
            plan = db.execute(
f"""SELECT revision, {PLAN_TRIGGER}, change_summary, created_at FROM plan_revisions
                WHERE project_id = ? ORDER BY revision DESC LIMIT 1""", (project_id,)).fetchone()
            return dict(summary) | {
                "companies": companies, "events": events, "analysis": _json(run["analysis"]),
                # Additive orchestration fields. `status` keeps its five legacy values.
                "outcome": run["outcome"] or summary["status"], "clarification": _json(run["clarification"]),
                "request": _json(extra["request"]), "brief": _json(extra["brief"]),
                "plan": dict(plan) if plan else None,
            }

    @staticmethod
    def _read_fact(row: sqlite3.Row) -> dict:
        return {
            "id": row["id"], "kind": row["kind"], "statement": row["statement"],
            "evidence_note": row["evidence_note"], "observed_date": row["observed_date"],
            "details": _json(row["details"]), "verified_at": row["verified_at"] or row["created_at"],
            "source": {"url": row["source_url"], "title": row["source_title"],
                       "method": row["source_method"], "retrieved_at": row["retrieved_at"]},
        }

    # ---- accounts and sessions ----

    def create_user(self, email: str, password_hash: str) -> dict:
        user = {"id": str(uuid4()), "email": email, "created_at": now().isoformat()}
        with self.connect(write=True) as db:
            if db.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
                raise EmailTaken
            db.execute("INSERT INTO users (id, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
                       (user["id"], email, password_hash, user["created_at"]))
        return user

    def user_by_email(self, email: str) -> dict | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
            return dict(row) if row else None

    def create_session(self, user_id: str, token_hash: str, expires_at: datetime) -> None:
        with self.connect(write=True) as db:
            db.execute("DELETE FROM sessions WHERE user_id = ? AND expires_at < ?", (user_id, now().isoformat()))
            db.execute("INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                       (token_hash, user_id, now().isoformat(), expires_at.isoformat()))

    def session_user(self, token_hash: str) -> dict | None:
        """The account of an unexpired session, without its password hash."""
        with self.connect() as db:
            row = db.execute(
                """SELECT u.id, u.email, u.created_at FROM sessions s JOIN users u ON u.id = s.user_id
                WHERE s.token_hash = ? AND s.expires_at > ?""", (token_hash, now().isoformat())).fetchone()
            return dict(row) if row else None

    def delete_session(self, token_hash: str) -> None:
        with self.connect(write=True) as db:
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))

    def take(self, subject: str, action: str, limit: int, window_seconds: int) -> tuple[int | None, int]:
        """Record one use of `action` by `subject` if fewer than `limit` happened in the last `window_seconds`.

        Returns (event id, 0) when allowed, or (None, seconds until the oldest counted use expires)."""
        stamp = now()
        since = (stamp - timedelta(seconds=window_seconds)).isoformat()
        with self.connect(write=True) as db:
            used = db.execute("""SELECT at FROM usage_events WHERE subject = ? AND action = ? AND at > ?
                              ORDER BY at LIMIT ?""", (subject, action, since, limit)).fetchall()
            if len(used) >= limit:
                frees = datetime.fromisoformat(used[0]["at"]) + timedelta(seconds=window_seconds)
                return None, max(1, int((frees - stamp).total_seconds()) + 1)
            event = db.execute("INSERT INTO usage_events (subject, action, at) VALUES (?, ?, ?) RETURNING id",
                               (subject, action, stamp.isoformat())).fetchone()["id"]
            if event % 200 == 0:                    # keep the table small; no window is longer than a day
                db.execute("DELETE FROM usage_events WHERE at < ?", ((stamp - timedelta(days=2)).isoformat(),))
            return event, 0

    def refund(self, event_id: int) -> None:
        """Give back a use whose action did not start (for example a 409)."""
        with self.connect(write=True) as db:
            db.execute("DELETE FROM usage_events WHERE id = ?", (event_id,))

    def claim_projects(self, user_id: str) -> int:
        """Give every project without an owner (made before accounts existed) to this account."""
        with self.connect(write=True) as db:
            return db.execute("UPDATE projects SET user_id = ? WHERE user_id IS NULL", (user_id,)).rowcount

    def get_geocode(self, cache_key: str) -> tuple[bool, Pin | None]:
        with self.connect() as db:
            row = db.execute("SELECT result FROM geocodes WHERE cache_key = ?", (cache_key,)).fetchone()
            if row is None:
                return False, None
            return True, Pin.model_validate_json(row["result"]) if row["result"] else None

    def get_place(self, cache_key: str) -> tuple[bool, dict | None]:
        """Area lookups share the geocode cache; a cached None means OpenStreetMap had no match."""
        with self.connect() as db:
            row = db.execute("SELECT result FROM geocodes WHERE cache_key = ?", (cache_key,)).fetchone()
            if row is None:
                return False, None
            return True, json.loads(row["result"]) if row["result"] else None

    def save_place(self, cache_key: str, place: dict | None) -> None:
        with self.connect(write=True) as db:
            db.execute(
                """INSERT INTO geocodes (cache_key, result, checked_at) VALUES (?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET result = excluded.result, checked_at = excluded.checked_at""",
                (cache_key, json.dumps(place) if place else None, now().isoformat()),
            )

    def save_geocode(self, cache_key: str, pin: Pin | None) -> None:
        with self.connect(write=True) as db:
            db.execute(
                """INSERT INTO geocodes (cache_key, result, checked_at) VALUES (?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET result = excluded.result, checked_at = excluded.checked_at""",
                (cache_key, pin.model_dump_json() if pin else None, now().isoformat()),
            )
