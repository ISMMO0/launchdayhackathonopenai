from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND = Path(__file__).resolve().parents[1]
FRONTEND_DIST = BACKEND.parent / "frontend" / "dist"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND / ".env", extra="ignore")

    research_mode: Literal["demo", "live"] = "live"
    research_db: Path = BACKEND / ".data" / "research.sqlite3"
    openai_api_key: SecretStr = SecretStr("")
    openai_scout_model: str = "gpt-5.4-mini"
    openai_research_model: str = "gpt-5.4-mini"
    openai_analyst_model: str = "gpt-5.4-mini"
    codex_api_key: SecretStr = SecretStr("")
    codex_model: str = "gpt-6-astra"
    geocoder_url: str = ""
    geocoder_user_agent: str = ""
    map_tile_url: str = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
    map_tile_attribution: str = '<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>'

    @property
    def live_configured(self) -> bool:
        return bool(self.openai_api_key.get_secret_value().strip())

    @property
    def codex_configured(self) -> bool:
        return self.research_mode == "live" and bool(self.codex_api_key.get_secret_value().strip())
