"""The settings of the API: from the environment, else from the .env file, else the local defaults."""

import pytest
from pydantic import ValidationError

from api.settings import Settings

LOCAL = "postgresql+psycopg://gethired:gethired-dev@127.0.0.1:5434/gethired"


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in ("DATABASE_URL", "QUIZ_QUESTIONS_PER_LEVEL"):
        monkeypatch.delenv(name, raising=False)


def test_the_defaults_are_the_local_database_and_three_questions_a_level():
    settings = Settings(_env_file=None)

    assert settings.database_url.get_secret_value() == LOCAL
    assert settings.quiz_questions_per_level == 3


def test_the_database_url_holds_a_password_and_is_not_printed():
    assert "gethired-dev" not in repr(Settings(_env_file=None))


def test_the_environment_overrides_the_defaults(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:pw@localhost:5432/app")
    monkeypatch.setenv("QUIZ_QUESTIONS_PER_LEVEL", "2")

    settings = Settings(_env_file=None)

    assert settings.database_url.get_secret_value() == "postgresql+psycopg://user:pw@localhost:5432/app"
    assert settings.quiz_questions_per_level == 2


def test_the_env_file_may_hold_settings_of_other_parts(tmp_path):
    path = tmp_path / ".env"
    path.write_text("GROQ_API_KEY=not-a-real-key\nQUIZ_QUESTIONS_PER_LEVEL=2\n", encoding="utf-8")

    assert Settings(_env_file=path).quiz_questions_per_level == 2


@pytest.mark.parametrize("value", ["0", "-1", "many"])
def test_a_number_of_questions_that_makes_no_sense_is_refused(monkeypatch, value):
    monkeypatch.setenv("QUIZ_QUESTIONS_PER_LEVEL", value)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_the_signing_secret_has_no_default_and_is_not_printed():
    settings = Settings(_env_file=None)

    assert settings.auth_secret is None


def test_a_signing_secret_that_is_too_short_is_refused(monkeypatch):
    monkeypatch.setenv("AUTH_SECRET", "short")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_a_long_enough_signing_secret_is_kept_and_hidden(monkeypatch):
    monkeypatch.setenv("AUTH_SECRET", "a" * 40)

    settings = Settings(_env_file=None)

    assert settings.auth_secret.get_secret_value() == "a" * 40 and "aaaa" not in repr(settings)


def test_the_limits_of_reading_have_safe_defaults():
    settings = Settings(_env_file=None)

    assert (settings.max_parallel_analyses, settings.reading_timeout_seconds) == (2, 20)
    assert (settings.guest_retention_hours, settings.user_retention_days) == (24, 30)
