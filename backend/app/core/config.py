from pathlib import Path
from typing import Annotated

from pydantic import AfterValidator, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]

# A path that may start with "~", the user's home folder.
HomePath = Annotated[Path, AfterValidator(Path.expanduser)]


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

    # When on, a background poller saves new emails from a Gmail inbox as pending emails.
    gmail_poll_enabled: bool = False
    gmail_poll_seconds: float = Field(default=30, gt=0)
    # When on, a background sender emails the approved replies, from the same inbox.
    gmail_send_enabled: bool = False
    # When on, the background worker sends counters without a broker. Accepts always wait for one.
    auto_send_counters: bool = False
    # Both files hold secrets, so they live outside the repo.
    gmail_client_secret_file: HomePath = Path("~/.loadpilot/client_secret.json")
    gmail_token_file: HomePath = Path("~/.loadpilot/gmail_token.json")
    # The brokerage that owns the inbox.
    gmail_org_id: int | None = None

    # Browser origins allowed to call the API (the Next.js frontend).
    cors_origins: list[str] = ["http://localhost:3000"]

    @field_validator("gmail_org_id", mode="before")
    @classmethod
    def blank_is_missing(cls, value: object) -> object:
        """GMAIL_ORG_ID= in .env means "not set", not an error that stops the API."""
        return None if value == "" else value


settings = Settings()
