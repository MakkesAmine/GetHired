"""The script that saves the e-mail service in web/.env.local, run as the person runs it."""

import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "set_email.ps1"
SHELL = shutil.which("powershell") or shutil.which("pwsh")
KEY = "re_" + "not_a_real_key"

pytestmark = pytest.mark.skipif(SHELL is None, reason="needs PowerShell")


def run(env_file: Path, arguments: str, password: str = KEY, typed: str = "\n"):
    command = (f"& '{SCRIPT}' -WebEnv '{env_file}' "
               f"-Password (ConvertTo-SecureString '{password}' -AsPlainText -Force) {arguments}")
    return subprocess.run([SHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
                          input=typed, capture_output=True, text=True, timeout=60, check=False)


@pytest.fixture
def env_file(tmp_path):
    path = tmp_path / ".env.local"
    path.write_text("SITE_URL=http://localhost:3000\nSMTP_URL=smtp://old:25\n", encoding="utf-8")
    return path


def test_for_resend_only_the_key_is_needed(env_file):
    done = run(env_file, "-Resend")

    assert done.returncode == 0, done.stderr
    saved = env_file.read_text(encoding="utf-8").splitlines()
    assert saved == ["SITE_URL=http://localhost:3000",
                     "SMTP_URL=smtps://resend:" + KEY + "@smtp.resend.com:465",
                     "MAIL_FROM=GetHired <onboarding@resend.dev>"]
    assert KEY not in done.stdout
    assert "own address" in done.stdout  # without a domain, nobody else receives


def test_a_sender_on_a_domain_of_your_own_can_be_given(env_file):
    done = run(env_file, "-Resend -From 'GetHired <no-reply@example.com>'")

    assert done.returncode == 0, done.stderr
    assert "MAIL_FROM=GetHired <no-reply@example.com>" in env_file.read_text(encoding="utf-8")
    assert "own address" not in done.stdout


def test_a_key_that_is_not_a_resend_key_is_refused_and_nothing_changes(env_file):
    before = env_file.read_text(encoding="utf-8")

    done = run(env_file, "-Resend", password="my account password")

    assert done.returncode != 0
    assert env_file.read_text(encoding="utf-8") == before
    assert "my account password" not in done.stdout + done.stderr


def test_without_the_web_settings_file_it_says_how_to_make_one(tmp_path):
    done = run(tmp_path / "missing.env", "-Resend")

    assert done.returncode != 0
    assert ".env.example" in done.stdout + done.stderr  # the file to copy; no other script is named
    assert "set_web_env" not in done.stdout + done.stderr
