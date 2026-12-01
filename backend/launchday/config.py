from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND = Path(__file__).resolve().parents[1]
FRONTEND_DIST = BACKEND.parent / "frontend" / "dist"


# Explicit per-agent budgets: (max output tokens, seconds per model call). Structured plans are long,
# so the planner gets far more room than a search stage. A response that hits its token budget is
# reported as truncated and never parsed as if it were complete.
STAGE_BUDGETS = {
    "qualifier": (1200, 25), "scout": (3000, 40), "researcher": (4000, 45), "watcher": (4000, 45),
    "upgrader": (4000, 45), "analyst": (5000, 60), "strategist": (5000, 60), "planner": (12000, 120),
    # Project chat: one answer from saved data, then at most one web-search fallback.
    "chat": (900, 30), "chat_web": (1500, 45),
    # MVP website: one reference search for art direction before the Codex build.
    "website_design": (4000, 45),
}


class StageError(Exception):
    """A stage produced no usable output. `reason` is one of: truncated, refused, incomplete, invalid, timeout, rejected, error."""

    def __init__(self, reason: str, detail: str):
        super().__init__(detail)
        self.reason, self.detail = reason, detail


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND / ".env", extra="ignore")

    research_mode: Literal["demo", "live"] = "live"
    research_db: Path = BACKEND / ".data" / "research.sqlite3"
    # Business data. Empty: the SQLite file above. A postgresql:// URL (for example an Aiven service URI
    # with sslmode=require) stores projects, findings, plans and chat in PostgreSQL instead.
    database_url: SecretStr = SecretStr("")
    openai_api_key: SecretStr = SecretStr("")
    openai_scout_model: str = "gpt-5.4-mini"
    openai_research_model: str = "gpt-5.4-mini"
    openai_analyst_model: str = "gpt-5.4-mini"
    openai_qualifier_model: str = "gpt-5.4-mini"
    openai_strategist_model: str = "gpt-5.4-mini"
    openai_planner_model: str = "gpt-5.4-mini"
    openai_website_design_model: str = "gpt-5.4-mini"
    openai_chat_model: str = "gpt-5.4-mini"
    chat_cache_ttl_seconds: int = Field(86400, ge=0, le=7 * 86400)
    # LangGraph checkpoints. Empty: DATABASE_URL when that is PostgreSQL, else a SQLite file beside the
    # research database. A postgresql:// URL selects the PostgreSQL checkpointer.
    checkpoint_database_url: SecretStr = SecretStr("")
    # Scheduled refresh is off unless enabled here AND opted in per project.
    scheduler_enabled: bool = False
    scheduler_tick_seconds: int = Field(60, ge=5, le=3600)
    watcher_interval_seconds: int = Field(86400, ge=600, le=31 * 86400)
    upgrader_interval_seconds: int = Field(7 * 86400, ge=600, le=31 * 86400)
    scheduler_jobs_per_tick: int = Field(1, ge=1, le=5)
    job_time_budget_seconds: int = Field(300, ge=10, le=1800)
    upgrader_stale_days: int = Field(30, ge=1, le=365)
    codex_api_key: SecretStr = SecretStr("")
    codex_model: str = "gpt-6-astra"
    geocoder_url: str = ""
    geocoder_user_agent: str = ""
    map_tile_url: str = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
    map_tile_attribution: str = '<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>'
    # Per-account limits over rolling windows; 0 turns a limit off. Research counts every start
    # (new project, resume, clarification, Watcher/Upgrader job); chat counts answered questions.
    research_runs_per_day: int = Field(5, ge=0, le=1000)
    website_builds_per_day: int = Field(3, ge=0, le=1000)
    chat_messages_per_hour: int = Field(30, ge=0, le=1000)
    # Sign-in and sign-up attempts per client address, and sign-in attempts per email.
    auth_attempts_per_15_minutes: int = Field(10, ge=0, le=1000)
    # Research runs at once across all accounts (each account has at most one).
    max_active_runs: int = Field(3, ge=1, le=20)
    mollie_api_key: SecretStr = SecretStr("")
    public_app_url: str = ""
    mollie_local_test_mode: bool = False

    @property
    def billing_configured(self) -> bool:
        api_key = self.mollie_api_key.get_secret_value().strip()
        if self.mollie_local_test_mode:
            return api_key.startswith("test_")
        return bool(api_key and self.public_app_url.strip())

    @property
    def secure_cookies(self) -> bool:
        """Session cookies are HTTPS-only once the app has a public HTTPS address."""
        return self.public_app_url.strip().startswith("https://")

    @property
    def live_configured(self) -> bool:
        return bool(self.openai_api_key.get_secret_value().strip())

    @property
    def database(self) -> Path | str:
        """What Store opens: the PostgreSQL URL when one is set, otherwise the SQLite file."""
        url = self.database_url.get_secret_value().strip()
        return url if url.startswith(("postgres://", "postgresql://")) else self.research_db

    @property
    def checkpoints(self) -> str:
        if url := self.checkpoint_database_url.get_secret_value().strip():
            return url
        if isinstance(self.database, str):
            return self.database
        return str(self.research_db.with_name(self.research_db.name + ".checkpoints"))

    def interval(self, agent: str) -> int:
        return self.watcher_interval_seconds if agent == "watch" else self.upgrader_interval_seconds

    @property
    def codex_configured(self) -> bool:
        return self.research_mode == "live" and bool(self.codex_api_key.get_secret_value().strip())
