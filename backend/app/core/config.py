from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    database_url: str
    test_database_url: str | None = None

    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    # Optional: without them the agent endpoint returns 503. Tests never need them.
    openai_api_key: str | None = None
    openai_model: str | None = None

    # When on, a background worker runs the agent on every pending email.
    auto_process_emails: bool = False
    # How long the worker waits before it looks again when no email is pending.
    worker_poll_seconds: float = Field(default=2.0, gt=0)

    # Browser origins allowed to call the API (the Next.js frontend).
    cors_origins: list[str] = ["http://localhost:3000"]


settings = Settings()
