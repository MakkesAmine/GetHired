"""The settings of the API: from the environment, else from the .env file, else local defaults."""

from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
# The local database of docker-compose.yml. Its password is the only thing that is not written here.
LOCAL = {"username": "gethired", "host": "127.0.0.1", "port": 5434, "database": "gethired"}


class DatabaseNotConfigured(ValueError):
    """Neither DATABASE_URL nor GETHIRED_DB_PASSWORD is set."""


class Settings(BaseSettings):
    # The .env file also holds the keys of the language models: what is not ours is left alone.
    model_config = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding="utf-8-sig", extra="ignore")

    # Either a full URL (another server), or only the password of the local database. Both are
    # secrets: they never show up when the settings are printed, and neither is written in the code.
    database_url: SecretStr | None = None
    gethired_db_password: SecretStr | None = None

    # The cache and the counters of the limits: Redis when there is one, the process otherwise.
    redis_url: SecretStr | None = None
    gethired_redis_password: SecretStr | None = None

    # What one owner may ask for in an hour (an address may do a few times that).
    limit_cv: int = Field(10, ge=1)
    limit_offers: int = Field(30, ge=1)
    limit_matches: int = Field(60, ge=1)
    limit_quizzes: int = Field(6, ge=1)
    limit_export: int = Field(10, ge=1)
    limit_rewrites: int = Field(10, ge=1)
    limit_writing: int = Field(20, ge=1)  # letters, imports, adaptations asked in an hour
    limit_documents: int = Field(60, ge=1)  # PDF and Word files made in an hour
    limit_score: int = Field(600, ge=1)  # the live note of a CV being written
    limit_address_factor: int = Field(3, ge=1)
    quiz_questions_per_level: int = Field(3, ge=1)

    # The writing model's free quota counts calls per day: how many rewrites a person may ask for,
    # and how many calls the whole service makes (what is left of the quota goes to the quiz).
    writing_rewrites_per_person: int = Field(3, ge=0)
    writing_letters_per_person: int = Field(3, ge=0)
    writing_imports_per_person: int = Field(3, ge=0)
    writing_adaptations_per_person: int = Field(2, ge=0)
    writing_requests_per_day: int = Field(60, ge=0)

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
    purge_interval_seconds: float = Field(3600, gt=0)  # how often what has expired is deleted
    api_docs: bool = False  # the documentation pages of the API: closed unless asked for

    @field_validator("auth_secret")
    @classmethod
    def _long_enough(cls, secret: SecretStr | None) -> SecretStr | None:
        if secret is not None and len(secret.get_secret_value()) < 32:
            raise ValueError("the signing secret needs at least 32 characters")
        return secret


    def database_url_value(self) -> str:
        """The address of the database, with its password: for the engine, never for a log."""
        if self.database_url is not None and self.database_url.get_secret_value():
            return self.database_url.get_secret_value()
        if self.gethired_db_password is None or not self.gethired_db_password.get_secret_value():
            raise DatabaseNotConfigured(
                "no database is set: put GETHIRED_DB_PASSWORD (the local database of "
                "docker-compose.yml) or DATABASE_URL in .env, see .env.example"
            )
        url = URL.create(
            "postgresql+psycopg", password=self.gethired_db_password.get_secret_value(), **LOCAL
        )
        return url.render_as_string(hide_password=False)


    def redis_url_value(self) -> str | None:
        """The address of Redis, or None: the API then keeps its counters in its own memory."""
        if self.redis_url is not None and self.redis_url.get_secret_value():
            return self.redis_url.get_secret_value()
        if self.gethired_redis_password is None or not self.gethired_redis_password.get_secret_value():
            return None
        password = quote(self.gethired_redis_password.get_secret_value(), safe="")
        return f"redis://:{password}@127.0.0.1:6380/0"


@lru_cache
def get_settings() -> Settings:
    return Settings()
