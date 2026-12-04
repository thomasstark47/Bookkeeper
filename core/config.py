"""Reads settings from the .env file."""
from zoneinfo import ZoneInfo

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    bot_token: str
    allowed_user_ids: str = ""
    timezone: str = "Asia/Bangkok"
    currency: str = "THB"
    database_url: str = "postgresql+psycopg://finance:password@localhost:5432/finance"
    ocr_enabled: bool = False
    slips_dir: str = "data/slips"
    voice_enabled: bool = False
    whisper_model: str = "small"
    sheets_enabled: bool = False

    @property
    def allowed_ids(self) -> set[int]:
        return {int(x) for x in self.allowed_user_ids.split(",") if x.strip()}

    @property
    def tz(self) -> ZoneInfo:
        """Return the configured local timezone as a ZoneInfo."""
        return ZoneInfo(self.timezone)


settings = Settings()
