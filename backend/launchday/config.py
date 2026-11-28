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
    geocoder_url: str = ""
    geocoder_user_agent: str = ""
    map_tile_url: str = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
    map_tile_attribution: str = '<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>'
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
    def live_configured(self) -> bool:
        return bool(self.openai_api_key.get_secret_value().strip())
