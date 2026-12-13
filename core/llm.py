"""One question to a language model: Groq (on the internet) or Ollama (on this computer).

Both accept the same "chat completions" request, so one function serves them.
"""

import json
import os
import urllib.request
from collections.abc import Callable
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"

PROVIDERS = {
    "groq": {
        "url": "https://api.groq.com/openai/v1/chat/completions",
        "model": "openai/gpt-oss-20b",
        "key": "GROQ_API_KEY",
        "options": {"reasoning_effort": "low", "include_reasoning": False},
    },
    "ollama": {
        "url": "http://127.0.0.1:11434/v1/chat/completions",
        "model": "qwen3.5:4b",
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


def connect(provider: str, env_file: Path = ENV_FILE, timeout: float = 90) -> Callable[[str], str]:
    """A function that sends a prompt to the model and returns its reply."""
    config = PROVIDERS[provider]
    model = setting(f"{provider.upper()}_MODEL", env_file) or config["model"]
    headers = {"Content-Type": "application/json", "User-Agent": "gethired/0.1"}
    if config["key"]:
        if not (key := setting(config["key"], env_file)):
            raise LlmNotReady(config["key"])
        headers["Authorization"] = f"Bearer {key}"

    def complete(prompt: str) -> str:
        body = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,  # the same question should get the same answer
            "response_format": {"type": "json_object"},
            **config["options"],
        }
        request = urllib.request.Request(config["url"], json.dumps(body).encode(), headers)
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)["choices"][0]["message"]["content"]

    complete.model = f"{provider}/{model}"
    return complete
