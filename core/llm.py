"""One question to a language model: Groq (on the internet) or Ollama (on this computer).

Both accept the same "chat completions" request, so one function serves them.
"""

import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"

PROVIDERS = {
    "groq": {
        "url": "https://api.groq.com/openai/v1/chat/completions",
        "model": "openai/gpt-oss-20b",
        "check_model": "openai/gpt-oss-120b",  # a stronger model checks quiz questions
        # A model of another family reads the advanced questions once more. The free plan gives
        # it 1 000 tokens of answer a minute: its calls are kept 45 seconds apart.
        "critic": {
            "model": "qwen/qwen3.8-27b",
            "options": {
                "reasoning_effort": "low",
                "reasoning_format": "hidden",
                "max_completion_tokens": 900,
            },
            "min_interval": 45,
        },
        "key": "GROQ_API_KEY",
        "options": {"reasoning_effort": "low", "include_reasoning": False},
    },
    "ollama": {
        "url": "http://127.0.0.1:11434/v1/chat/completions",
        "model": "qwen3.5:4b",
        "check_model": "qwen2.5-coder:7b",
        "key": None,
        "options": {"reasoning_effort": "none"},  # no "thinking": slower, and not needed here
    },
}


class LlmNotReady(RuntimeError):
    """The model cannot be called; the message names the missing setting."""


def setting(name: str, env_file: Path = ENV_FILE) -> str | None:
    """From the environment, else from the .env file (lines of the form NAME=value)."""
    if value := os.environ.get(name):
        return value
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            key, equals, value = line.partition("=")
            if equals and key.strip() == name:
                return value.strip().strip("\"'") or None
    return None


class LlmQuota(RuntimeError):
    """The quota is used up for longer than is worth waiting: the day's limit."""


MAX_WAITS = 4  # "too many requests" is waited out this many times
MAX_WAIT_SECONDS = 60


def connect(
    provider: str,
    env_file: Path = ENV_FILE,
    timeout: float = 90,
    model: str | None = None,
    schema: dict | None = None,
    temperature: float = 0,
    options: dict | None = None,
    sleep: Callable[[float], None] = time.sleep,
    min_interval: float = 0,
    clock: Callable[[], float] = time.monotonic,
) -> Callable[[str], str]:
    """A function that sends a prompt to the model and returns its reply.

    With a `schema`, the reply is forced into that shape. `options` replaces the provider's own
    settings, for a model that takes others. Calls are kept `min_interval` seconds apart, for a
    model limited by the minute: better than being refused. The function counts what it spends in
    its `requests` and `tokens` attributes.
    """
    config = PROVIDERS[provider]
    if urlparse(config["url"]).scheme not in ("http", "https"):  # never file: or another scheme
        raise ValueError(f"the address of {provider} must be http or https")
    model = model or setting(f"{provider.upper()}_MODEL", env_file) or config["model"]
    headers = {"Content-Type": "application/json", "User-Agent": "gethired/0.1"}
    if config["key"]:
        if not (key := setting(config["key"], env_file)):
            raise LlmNotReady(config["key"])
        headers["Authorization"] = f"Bearer {key}"
    shape = {"type": "json_object"}
    if schema:
        shape = {
            "type": "json_schema",
            "json_schema": {"name": "reply", "strict": True, "schema": schema},
        }

    replied_at: float | None = None

    def complete(prompt: str) -> str:
        nonlocal replied_at
        if replied_at is not None and (early := min_interval - (clock() - replied_at)) > 0:
            sleep(early)
        body = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature,  # 0: the same question should get the same answer
            "response_format": shape,
            **(config["options"] if options is None else options),
        }
        request = urllib.request.Request(config["url"], json.dumps(body).encode(), headers)  # noqa: S310  http(s) only, checked above
        for waits in range(MAX_WAITS + 1):
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310  idem
                    reply = json.load(response)
                break
            except urllib.error.HTTPError as error:
                reason = error.read().decode("utf-8", "replace")[:300]
                failure = f"HTTP {error.code}: {reason}"
                if error.code == 429:
                    asked = float(error.headers.get("retry-after") or 10)
                    if asked > MAX_WAIT_SECONDS or "per day" in reason:
                        raise LlmQuota(failure) from error
                    if waits < MAX_WAITS:
                        sleep(asked)
                        continue
                raise RuntimeError(failure) from error
        replied_at = clock()
        complete.requests += 1
        complete.tokens += (reply.get("usage") or {}).get("total_tokens", 0)
        return reply["choices"][0]["message"]["content"]

    complete.model = f"{provider}/{model}"
    complete.requests, complete.tokens = 0, 0
    return complete
