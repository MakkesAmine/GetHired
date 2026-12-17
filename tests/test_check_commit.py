"""Tests for the pre-commit guard (scripts/check_commit.py).

Sample e-mails and phone numbers are assembled at runtime so that this file
does not trip the guard itself.
"""

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_commit.py"
spec = importlib.util.spec_from_file_location("check_commit", SCRIPT)
check_commit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_commit)

PERSONAL_EMAIL = "a.b" + "@" + "example.org"
NOREPLY_EMAIL = "12345+someone" + "@" + "users.noreply.github.com"
PHONE = "+" + "216 98 765 432"


def write(tmp_path: Path, name: str, content: str | bytes = "hello\n") -> Path:
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")
    return path


def rules(violations) -> set[str]:
    return {v.rule for v in violations}


def test_refuses_markdown_except_readme(tmp_path):
    assert rules(check_commit.check_file(write(tmp_path, "docs/plan.md"), [])) == {"markdown"}
    assert check_commit.check_file(write(tmp_path, "README.md"), []) == []


def test_refuses_data_extensions(tmp_path):
    assert rules(check_commit.check_file(write(tmp_path, "x.csv"), [])) == {"data-file"}
    assert rules(check_commit.check_file(write(tmp_path, "y.zip", b"PK\x03\x04"), [])) == {
        "data-file"
    }


def test_refuses_env_file_but_allows_example(tmp_path):
    assert rules(check_commit.check_file(write(tmp_path, ".env"), [])) == {"env-file"}
    assert check_commit.check_file(write(tmp_path, ".env.example"), []) == []


def test_refuses_large_file(tmp_path):
    big = write(tmp_path, "big.txt", "a" * 1_000_001)
    assert rules(check_commit.check_file(big, [])) == {"too-large"}


def test_detects_email_but_allows_noreply(tmp_path):
    assert rules(check_commit.check_file(write(tmp_path, "a.py", PERSONAL_EMAIL), [])) == {"email"}
    assert check_commit.check_file(write(tmp_path, "b.py", NOREPLY_EMAIL), []) == []


def test_allows_the_public_test_addresses_of_the_mail_service_and_no_other_there(tmp_path):
    public = "onboarding" + "@" + "resend.dev"
    someone = "someone" + "@" + "resend.dev"

    assert check_commit.check_file(write(tmp_path, "a.py", public), []) == []
    assert rules(check_commit.check_file(write(tmp_path, "b.py", someone), [])) == {"email"}


def test_a_domain_that_only_ends_like_an_allowed_one_is_not_allowed(tmp_path):
    lookalike = "a.b" + "@" + "my" + "example.com"

    assert rules(check_commit.check_file(write(tmp_path, "a.py", lookalike), [])) == {"email"}


def test_detects_phone(tmp_path):
    assert rules(check_commit.check_file(write(tmp_path, "a.py", f"call {PHONE}"), [])) == {"phone"}
    assert check_commit.check_file(write(tmp_path, "b.py", "LIMIT = 1000000"), []) == []


def test_detects_forbidden_name_case_insensitive(tmp_path):
    found = check_commit.check_file(write(tmp_path, "a.py", "# chez ACME"), ["Acme"])
    assert rules(found) == {"forbidden-name"}
    assert check_commit.check_file(write(tmp_path, "b.py", "acmetric = 1"), ["Acme"]) == []


def test_generated_lock_files_skip_the_name_check_only(tmp_path):
    """Their base64 hashes hold any short word ("sha512-...+acme/..."): a false alarm."""
    lock = '"integrity": "sha512-Qx9+acme/Zt=="'
    for name in ("package-lock.json", "uv.lock"):
        assert check_commit.check_file(write(tmp_path, name, lock), ["Acme"]) == []
    found = check_commit.check_file(write(tmp_path, "web/package-lock.json", PERSONAL_EMAIL), [])
    assert rules(found) == {"email"}  # the other checks still apply
    found = check_commit.check_file(write(tmp_path, "lock.py", lock), ["Acme"])
    assert rules(found) == {"forbidden-name"}


def test_a_dependency_named_like_a_secret_is_not_a_secret_in_a_lock_file(tmp_path):
    """`"js-tokens": "^4.0.0"` is a package and its version, not a token."""
    lock = '"node_modules/js-tokens": {"version": "4.0.0"}, "js-tokens": "^4.0.0"'
    assert check_commit.check_file(write(tmp_path, "web/package-lock.json", lock), []) == []
    found = check_commit.check_file(write(tmp_path, "settings.json", '{\n  "api_token": "abc123xyz"\n}'), [])
    assert rules(found) == {"password"}  # a real configuration file is still checked


def test_skips_binary_and_missing_files(tmp_path):
    png = write(tmp_path, "logo.png", b"\x89PNG\r\n\x1a\n\x00\x00" + PERSONAL_EMAIL.encode())
    assert check_commit.check_file(png, ["Acme"]) == []
    assert check_commit.check_file(tmp_path / "deleted.py", ["Acme"]) == []


def test_load_forbidden_ignores_comments_and_blank_lines(tmp_path):
    names = write(tmp_path, "names.txt", "# employers\nAcme\n\n  Globex  \n")
    assert check_commit.load_forbidden(names) == ["Acme", "Globex"]


def test_main_exit_codes(tmp_path, monkeypatch):
    monkeypatch.setenv("FORBIDDEN_NAMES_FILE", str(write(tmp_path, "names.txt", "Acme\n")))
    assert check_commit.main([str(write(tmp_path, "clean.py", "x = 1\n"))]) == 0
    assert check_commit.main([str(write(tmp_path, "notes.md"))]) == 1


@pytest.mark.parametrize("text", ["version 1.0.0+20130313144700", "C++ code", "sha256:abc+1"])
def test_no_phone_false_positives(tmp_path, text):
    assert check_commit.check_file(write(tmp_path, "a.py", text), []) == []


@pytest.mark.parametrize(
    "text",
    [
        "C:" + "\\Users\\someone\\project",
        "file:C:" + "/Users/someone/project",
        '{"text": "C:' + '\\\\Users\\\\someone\\\\x.py"}',
    ],
)
def test_refuses_paths_that_reveal_the_user_name(tmp_path, text):
    found = check_commit.check_file(write(tmp_path, "notebook.ipynb", text), [])
    assert rules(found) == {"local-path"}


def test_accepts_relative_paths(tmp_path):
    code = 'DATA = Path("data") / "raw"  # not C: drive\n'
    assert check_commit.check_file(write(tmp_path, "code.py", code), []) == []


def notebook(source="", output=None):
    cell = {"cell_type": "code", "source": [source], "outputs": [output] if output else []}
    return json.dumps({"cells": [cell], "metadata": {}})


def test_ignores_a_name_spelled_by_chance_inside_a_notebook_picture(tmp_path):
    picture = {"output_type": "display_data", "data": {"image/png": "iVBORw0+Acme/kgAAA=="}}
    path = write(tmp_path, "figure.ipynb", notebook(output=picture))
    assert check_commit.check_file(path, ["Acme"]) == []


@pytest.mark.parametrize(
    "content",
    [
        notebook(source="# data from Acme"),
        notebook(output={"output_type": "stream", "text": ["first line\n", "Acme\n"]}),
        notebook(output={"output_type": "stream", "text": "first line\nAcme\n"}),
        notebook(output={"output_type": "execute_result", "data": {"text/plain": ["'Acme'"]}}),
        notebook(output={"output_type": "display_data", "data": {"text/html": ["<td>Acme</td>"]}}),
    ],
)
def test_still_finds_a_name_written_anywhere_else_in_a_notebook(tmp_path, content):
    found = check_commit.check_file(write(tmp_path, "n.ipynb", content), ["Acme"])
    assert rules(found) == {"forbidden-name"}


# Passwords. The secrets of these samples are assembled at runtime, like the e-mails above.

SECRET = "s3cret" + "value9"


def test_refuses_a_password_written_in_a_database_url(tmp_path):
    url = "postgresql+psycopg://app:" + SECRET + "@127.0.0.1:5434/app"

    found = check_commit.check_file(write(tmp_path, "settings.py", f'URL = "{url}"\n'), [])

    assert rules(found) == {"password"}
    assert SECRET not in str(found)  # the report must not repeat the secret it found


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://user:password@localhost/db",
        "postgresql://user:pw@localhost:5432/app",
        "postgresql://user:${DB_PASSWORD}@localhost/db",
        "postgresql://user:<password>@localhost/db",
        "postgresql://user:****@localhost/db",
        "postgresql://user@localhost/db",
    ],
)
def test_allows_a_database_url_with_a_placeholder_or_no_password(tmp_path, url):
    assert check_commit.check_file(write(tmp_path, "notes.py", f'URL = "{url}"\n'), []) == []


@pytest.mark.parametrize(
    "line",
    [
        f"      POSTGRES_PASSWORD: {SECRET}",
        f'      POSTGRES_PASSWORD: "{SECRET}"',
        f"      POSTGRES_PASSWORD: ${{DB_PASSWORD:-{SECRET}}}",  # a default hides a password too
        f"api_secret = '{SECRET}'",
        f'  "access_token": "{SECRET}"',
    ],
)
def test_refuses_a_literal_password_in_a_configuration_file(tmp_path, line):
    for name in ("docker-compose.yml", "config.toml", "settings.json", "deploy.sh", "Dockerfile"):
        found = check_commit.check_file(write(tmp_path, name, line + "\n"), [])

        assert rules(found) == {"password"}, name
        assert SECRET not in str(found)


@pytest.mark.parametrize(
    "line",
    [
        "      POSTGRES_PASSWORD: ${DB_PASSWORD}",
        "      POSTGRES_PASSWORD: ${DB_PASSWORD:?Set DB_PASSWORD in .env}",
        "      POSTGRES_PASSWORD:",
        "      REDIS_PASSWORD: ${GETHIRED_REDIS_PASSWORD:-}",  # nothing is hidden in an empty default
        "      POSTGRES_PASSWORD: <the password>",
        "secret_name = null",
        "# POSTGRES_PASSWORD: needs to be set",
    ],
)
def test_allows_a_password_that_comes_from_the_environment(tmp_path, line):
    assert check_commit.check_file(write(tmp_path, "docker-compose.yml", line + "\n"), []) == []


def test_python_code_is_not_judged_by_its_variable_names(tmp_path):
    code = "auth_secret: SecretStr | None = None\ntoken = read_token()\n"

    assert check_commit.check_file(write(tmp_path, "settings.py", code), []) == []
