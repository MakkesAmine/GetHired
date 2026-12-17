"""Pre-commit guard: refuse files that must never be published.

Run by pre-commit on every staged file (standard library only).

Rules:
  markdown        any .md file other than README.md (working notes stay private)
  env-file        .env or .env.* other than .env.example
  data-file       datasets and archives (.csv, .zip, .parquet, .dump, .sqlite, .db, .gz)
  too-large       files over 1,000,000 bytes
  email           e-mail addresses, except GitHub noreply and example.com
  phone           international phone numbers (+ followed by 8 to 15 digits)
  local-path      paths into a Windows home folder, which reveal the user name (they slip
                  into notebook outputs through warnings and object displays)
  password        a password written in a database URL, or a literal value for a key named
                  password, secret or token in a configuration file (a value that comes from the
                  environment, "${NAME}" or "${NAME:-}", is fine; a default hidden in it, "${NAME:-x}", is not)
  forbidden-name  names listed in a private file kept outside the repository (not checked in
                  generated lock files, whose base64 hashes contain any short word; nor is a
                  key named like a secret checked there: "js-tokens" is a package, not a token)

In a notebook, the text is checked (code, outputs, metadata) but not the encoded pictures, for
the same reason as the hashes: long runs of random letters spell short names by chance.

The private list is read from $FORBIDDEN_NAMES_FILE, or from ../.noms_interdits.txt
next to the repository. If it is missing, the name check is skipped with a warning.
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple

MAX_BYTES = 1_000_000
DATA_EXTENSIONS = {".csv", ".zip", ".parquet", ".dump", ".sqlite", ".db", ".gz"}
ALLOWED_EMAIL_DOMAINS = ("users.noreply.github.com", "example.com")
# The public test addresses of the e-mail service (sender and recipient): they are nobody's.
ALLOWED_EMAILS = ("onboarding@resend.dev", "delivered@resend.dev")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})")
PHONE_RE = re.compile(r"(?<![\w+])\+\d(?:[ .-]?\d){7,14}(?!\d)")
LOCAL_PATH_RE = re.compile(r"[A-Za-z]:(?:\\+|/)Users(?:\\+|/)[^\\/\"'\s]+")
DEFAULT_NAMES_FILE = Path(__file__).resolve().parents[1].parent / ".noms_interdits.txt"
GENERATED_LOCKS = {"package-lock.json", "uv.lock", "pnpm-lock.yaml", "yarn.lock"}
ENCODED_PICTURES = {"image/png", "image/jpeg", "image/gif", "application/pdf"}
CONFIG_SUFFIXES = {".yml", ".yaml", ".toml", ".ini", ".cfg", ".json", ".sh"}
URL_PASSWORD_RE = re.compile(r"://[^\s/:@\"']+:([^\s/@\"']+)@")
SECRET_KEY_RE = re.compile(
    r"""^\s*(?:export\s+)?["']?([\w.-]*(?:password|passwd|secret|token)[\w.-]*)["']?\s*[:=]\s*(.*?)\s*$""",
    re.IGNORECASE | re.MULTILINE,
)
# What stands for a password without being one: a word, stars, a name taken from the environment.
PLACEHOLDER_RE = re.compile(
    r"^(?:password|passwd|pass|pw|\*+|x+|<.*>|\$\{[^}:]+\}|\$\{[^}:]+:-\}|\$\{[^}:]+:\?[^}]*\}|\$\(.*\))$",
    re.IGNORECASE,
)
NOT_A_VALUE = {"", "null", "none", "true", "false", "~"}


class Violation(NamedTuple):
    path: str
    rule: str
    detail: str


def load_forbidden(path: Path | None = None) -> list[str]:
    """Read the private list of forbidden names (one per line, '#' for comments)."""
    if path is None:
        env_value = os.environ.get("FORBIDDEN_NAMES_FILE")
        path = Path(env_value) if env_value else DEFAULT_NAMES_FILE
    if not path.is_file():
        print(
            f"warning: forbidden-names file not found ({path}); name check skipped", file=sys.stderr
        )
        return []
    names = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            names.append(line)
    return names


def _is_binary(path: Path) -> bool:
    with path.open("rb") as handle:
        return b"\0" in handle.read(8192)


def _notebook_text(raw: str) -> str:
    """All the text of a notebook, with real line breaks, without its encoded pictures."""
    try:
        notebook = json.loads(raw)
        notebook["cells"]
    except (ValueError, KeyError, TypeError):
        return raw  # not a notebook after all: check it as it is
    found: list[str] = []

    def collect(value: object) -> None:
        if isinstance(value, str):
            found.append(value)
        elif isinstance(value, list):
            if all(isinstance(item, str) for item in value):
                found.append("".join(value))  # the lines of one cell or output
            else:
                for item in value:
                    collect(item)
        elif isinstance(value, dict):
            for key, item in value.items():
                if key not in ENCODED_PICTURES:
                    found.append(key)
                    collect(item)

    collect(notebook)
    return "\n".join(found)


def check_file(path: Path, forbidden: Sequence[str]) -> list[Violation]:
    """Return every rule this file breaks; missing files break none."""
    if not path.is_file():
        return []
    shown = path.as_posix()
    name = path.name
    suffix = path.suffix.lower()
    violations: list[Violation] = []

    if suffix == ".md" and name != "README.md":
        violations.append(Violation(shown, "markdown", "only README.md may be published"))
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        violations.append(Violation(shown, "env-file", "environment files hold secrets"))
    if suffix in DATA_EXTENSIONS:
        violations.append(Violation(shown, "data-file", "datasets are downloaded, not committed"))
    size = path.stat().st_size
    if size > MAX_BYTES:
        violations.append(Violation(shown, "too-large", f"{size} bytes > {MAX_BYTES}"))
    if violations or _is_binary(path):
        return violations

    text = path.read_text(encoding="utf-8", errors="replace")
    if suffix == ".ipynb":
        text = _notebook_text(text)
    for match in EMAIL_RE.finditer(text):
        domain = match.group(1).lower()
        allowed = match.group(0).lower() in ALLOWED_EMAILS or any(
            domain == name or domain.endswith(f".{name}") for name in ALLOWED_EMAIL_DOMAINS)
        if not allowed:
            violations.append(Violation(shown, "email", match.group(0)))
    for match in PHONE_RE.finditer(text):
        violations.append(Violation(shown, "phone", match.group(0)))
    for match in LOCAL_PATH_RE.finditer(text):
        violations.append(Violation(shown, "local-path", match.group(0)))
    for match in URL_PASSWORD_RE.finditer(text):
        if not PLACEHOLDER_RE.match(match.group(1)):
            violations.append(Violation(shown, "password", "a password written in a URL"))
    if (suffix in CONFIG_SUFFIXES or name == "Dockerfile") and name not in GENERATED_LOCKS:
        for match in SECRET_KEY_RE.finditer(text):
            value = re.sub(r"\s+#.*$", "", match.group(2)).rstrip(",").strip("\"'")
            if value.lower() not in NOT_A_VALUE and not PLACEHOLDER_RE.match(value):
                violations.append(Violation(shown, "password", f"a literal value for {match.group(1)}"))
    for forbidden_name in [] if name in GENERATED_LOCKS else forbidden:
        pattern = r"(?<!\w)" + re.escape(forbidden_name) + r"(?!\w)"
        if re.search(pattern, text, flags=re.IGNORECASE):
            violations.append(Violation(shown, "forbidden-name", forbidden_name))
    return violations


def main(argv: list[str] | None = None) -> int:
    paths = sys.argv[1:] if argv is None else argv
    forbidden = load_forbidden()
    violations = [v for p in paths for v in check_file(Path(p), forbidden)]
    for violation in violations:
        print(f"{violation.path}: [{violation.rule}] {violation.detail}", file=sys.stderr)
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
