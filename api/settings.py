"""The settings of the API: from the environment, else from the .env file, else local defaults."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
LOCAL_DATABASE = "postgresql+psycopg://gethired:gethired-dev@127.0.0.1:5434/gethired"


class Settings(BaseSettings):
    # The .env file also holds the keys of the language models: what is not ours is left alone.
    model_config = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding="utf-8-sig", extra="ignore")

    # The URL holds the password: a secret, so it never shows up when the settings are printed.
    database_url: SecretStr = SecretStr(LOCAL_DATABASE)
    quiz_questions_per_level: int = Field(3, ge=1)

    # Who may call: tokens signed by the interface with this secret. No default: a server that
    # starts without one refuses to start (see api/app.py).
    auth_secret: SecretStr | None = None
    auth_issuer: str = "gethired-web"
    auth_audience: str = "gethired-api"

    # How long what people upload is kept, and how much reading the server accepts at once.
    guest_retention_hours: int = Field(24, ge=1)
    user_retention_days: int = Field(30, ge=1)
    max_parallel_analyses: int = Field(2, ge=1)
    reading_timeout_seconds: float = Field(20, gt=0)
    api_docs: bool = False  # the documentation pages of the API: closed unless asked for

    @field_validator("auth_secret")
    @classmethod
    def _long_enough(cls, secret: SecretStr | None) -> SecretStr | None:
        if secret is not None and len(secret.get_secret_value()) < 32:
            raise ValueError("the signing secret needs at least 32 characters")
        return secret


@lru_cache
def get_settings() -> Settings:
    return Settings()
