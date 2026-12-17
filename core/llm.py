"""One question to a language model: Groq (on the internet) or Ollama (on this computer).

Both accept the same "chat completions" request, so one function serves them.
"""

import json
import logging
import os
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
log = logging.getLogger(__name__)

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


_NOTHING = {"string": str, "array": list}  # the types whose empty value says "nothing"


def _completed(value, schema: dict, left_out: list):
    """`value` with the fields it left out given their empty value. Only texts and lists: a number or
    a yes/no is never made up, and neither is a list that is not one (ValueError, TypeError)."""
    kind = schema.get("type")
    if kind == "array":
        if not isinstance(value, list):
            raise TypeError("not a list")
        return [_completed(item, schema.get("items", {}), left_out) for item in value]
    if kind != "object":
        return value
    if not isinstance(value, dict):
        raise TypeError("not an object")
    properties = schema.get("properties", {})
    filled = {name: _completed(item, properties.get(name, {}), left_out) for name, item in value.items()}
    for name in schema.get("required", []):
        if name not in filled:
            if (empty := _NOTHING.get(properties[name].get("type"))) is None:
                raise ValueError("a value that cannot be left empty")
            filled[name] = empty()
            left_out.append(name)
    return filled


def _salvaged(said: str, schema: dict) -> str | None:
    """The reply the service refused, when all it lacks are fields with nothing to say. The service
    sends what the model wrote; a model leaves out a list the CV has nothing for, every time."""
    try:
        reply = json.loads(json.loads(said)["error"]["failed_generation"])
        required = schema.get("required", [])
        if not isinstance(reply, dict) or 2 * len(set(required) & set(reply)) < len(required):
            return None  # most of it is missing: not an answer
        left_out: list[str] = []
        reply = _completed(reply, schema, left_out)
    except (ValueError, KeyError, TypeError):
        return None
    log.warning("reply refused for missing fields, completed by the code: %s", ", ".join(sorted(set(left_out))))
    return json.dumps(reply, ensure_ascii=False)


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
AGAIN_AFTER_SECONDS = 1  # before the one second attempt of a reply the service failed to produce
_CODE = re.compile(r'"code"\s*:\s*"([a-z_]{1,40})"')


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
    complete_refused: bool = False,
) -> Callable[[str], str]:
    """A function that sends a prompt to the model and returns its reply.

    With a `schema`, given here or at each call, the reply is forced into that shape. `options` replaces the provider's own
    settings, for a model that takes others. Calls are kept `min_interval` seconds apart, for a
    model limited by the minute: better than being refused. With `complete_refused`, a reply the
    service refused only for empty fields is completed by the code: for what is checked line by line
    against a CV afterwards, never for the quiz. The function counts what it spends in its `requests`
    and `tokens` attributes.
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
    default = schema
    replied_at: float | None = None

    def complete(prompt: str, schema: dict | None = None) -> str:
        nonlocal replied_at
        wanted = schema or default
        shape = {"type": "json_object"} if wanted is None else {
            "type": "json_schema",
            "json_schema": {"name": "reply", "strict": True, "schema": wanted},
        }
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
        again = True
        for waits in range(MAX_WAITS + 1):
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310  idem
                    reply = json.load(response)
                break
            except urllib.error.HTTPError as error:
                said = error.read().decode("utf-8", "replace")
                code = _CODE.search(said)
                reason = said[:300]
                failure = f"HTTP {error.code}{f' {code[1]}' if code else ''}: {reason}"
                if error.code == 429:
                    asked = float(error.headers.get("retry-after") or 10)
                    if asked > MAX_WAIT_SECONDS or "per day" in reason:
                        raise LlmQuota(failure) from error
                    if waits < MAX_WAITS:
                        sleep(asked)
                        continue
                refused_shape = code is not None and code[1] == "json_validate_failed"
                kept = _salvaged(said, wanted) if complete_refused and refused_shape and wanted else None
                if kept is not None:
                    reply = {"choices": [{"message": {"content": kept}}]}
                    break
                # A forced-shape reply sometimes comes out wrong, and a service is sometimes
                # overloaded: the same question, once more, usually succeeds.
                unlucky = error.code >= 500 or refused_shape
                if unlucky and again and waits < MAX_WAITS:
                    again = False
                    sleep(AGAIN_AFTER_SECONDS)
                    continue
                raise RuntimeError(failure) from error
        replied_at = clock()
        complete.requests += 1
        complete.tokens += (reply.get("usage") or {}).get("total_tokens", 0)
        return reply["choices"][0]["message"]["content"]

    complete.model = f"{provider}/{model}"
    complete.requests, complete.tokens = 0, 0
    return complete
