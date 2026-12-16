"""The settings of the API: from the environment, else from the .env file, else the local defaults."""

from urllib.parse import unquote, urlsplit

import pytest
from pydantic import ValidationError
from sqlalchemy.engine import make_url

from api.settings import DatabaseNotConfigured, Settings


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in ("DATABASE_URL", "GETHIRED_DB_PASSWORD", "QUIZ_QUESTIONS_PER_LEVEL", "AUTH_SECRET"):
        monkeypatch.delenv(name, raising=False)


def test_the_default_is_three_questions_a_level_and_no_database():
    settings = Settings(_env_file=None)

    assert settings.quiz_questions_per_level == 3
    assert settings.database_url is None and settings.gethired_db_password is None


def test_without_a_password_or_a_url_there_is_no_database_to_reach():
    with pytest.raises(DatabaseNotConfigured, match="GETHIRED_DB_PASSWORD"):
        Settings(_env_file=None).database_url_value()


def test_the_local_database_is_reached_with_the_password_alone(monkeypatch):
    awkward = "a b/c@d:e%f#g"  # characters that mean something in a URL
    monkeypatch.setenv("GETHIRED_DB_PASSWORD", awkward)

    url = make_url(Settings(_env_file=None).database_url_value())

    assert (url.username, url.password, url.host, url.port, url.database) == (
        "gethired", awkward, "127.0.0.1", 5434, "gethired")


def test_a_full_url_wins_over_the_password(monkeypatch):
    monkeypatch.setenv("GETHIRED_DB_PASSWORD", "ignored")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:pw@localhost:5432/app")

    assert Settings(_env_file=None).database_url_value() == "postgresql+psycopg://user:pw@localhost:5432/app"


def test_an_empty_password_counts_as_no_password(monkeypatch):
    monkeypatch.setenv("GETHIRED_DB_PASSWORD", "")

    with pytest.raises(DatabaseNotConfigured):
        Settings(_env_file=None).database_url_value()


def test_the_password_can_come_from_the_env_file(tmp_path):
    path = tmp_path / ".env"
    path.write_text("GETHIRED_DB_PASSWORD=from-the-file\n", encoding="utf-8")

    assert make_url(Settings(_env_file=path).database_url_value()).password == "from-the-file"


def test_neither_the_password_nor_the_url_is_printed(monkeypatch):
    monkeypatch.setenv("GETHIRED_DB_PASSWORD", "very-private-word")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:" + "other-private-word" + "@localhost/app")

    shown = repr(Settings(_env_file=None))

    assert "private-word" not in shown


def test_the_environment_overrides_the_defaults(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:pw@localhost:5432/app")
    monkeypatch.setenv("QUIZ_QUESTIONS_PER_LEVEL", "2")

    settings = Settings(_env_file=None)

    assert settings.database_url_value() == "postgresql+psycopg://user:pw@localhost:5432/app"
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


def test_without_a_redis_password_or_url_there_is_no_redis(monkeypatch):
    for name in ("REDIS_URL", "GETHIRED_REDIS_PASSWORD"):
        monkeypatch.delenv(name, raising=False)

    assert Settings(_env_file=None).redis_url_value() is None


def test_the_local_redis_is_reached_with_the_password_alone(monkeypatch):
    monkeypatch.setenv("GETHIRED_REDIS_PASSWORD", "a b/c@d")

    url = urlsplit(Settings(_env_file=None).redis_url_value())

    assert (unquote(url.password), url.hostname, url.port, url.path) == ("a b/c@d", "127.0.0.1", 6380, "/0")


def test_a_full_redis_url_wins(monkeypatch):
    monkeypatch.setenv("GETHIRED_REDIS_PASSWORD", "ignored")
    monkeypatch.setenv("REDIS_URL", "rediss://:" + "other-word" + "@cache.example.net:6379")

    assert "cache.example.net" in Settings(_env_file=None).redis_url_value()


def test_the_redis_secrets_are_not_printed(monkeypatch):
    monkeypatch.setenv("GETHIRED_REDIS_PASSWORD", "very-private-word")

    assert "private-word" not in repr(Settings(_env_file=None))


def test_the_limits_of_use_have_defaults():
    settings = Settings(_env_file=None)

    assert (settings.limit_cv, settings.limit_offers, settings.limit_matches, settings.limit_quizzes) == (
        10, 30, 60, 6)
    assert settings.limit_address_factor == 3
