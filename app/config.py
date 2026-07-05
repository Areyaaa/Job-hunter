from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # Database
    database_url: str

    # Telegram
    telegram_bot_token: str
    telegram_chat_id: str

    # App
    app_env: str = "development"
    log_level: str = "INFO"
    scrape_interval_hours: int = 6
    match_score_threshold: float = 0.5

    # OpenAI (opsional)
    openai_api_key: str = ""

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()