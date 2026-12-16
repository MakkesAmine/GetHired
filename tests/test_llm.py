"""Calling a language model. The network is replaced: no key and no internet are needed."""

import io
import json
import urllib.error
import urllib.request

import pytest

from core.llm import LlmNotReady, LlmQuota, connect, setting


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in ("GROQ_API_KEY", "GROQ_MODEL", "OLLAMA_MODEL"):
        monkeypatch.delenv(name, raising=False)


def env_file(tmp_path, text):
    path = tmp_path / ".env"
    path.write_text(text, encoding="utf-8-sig")  # Windows editors may add a byte order mark
    return path


@pytest.fixture
def sent(monkeypatch):
    requests = []

    def answer(request, timeout):
        requests.append(request)
        reply = {"choices": [{"message": {"content": '{"answers": [true]}'}}]}
        return io.BytesIO(json.dumps(reply).encode())

    monkeypatch.setattr(urllib.request, "urlopen", answer)
    return requests


def test_reads_a_setting_from_the_env_file_or_the_environment(tmp_path, monkeypatch):
    path = env_file(tmp_path, '# a comment\nGROQ_API_KEY = "abc"\n')

    assert setting("GROQ_API_KEY", path) == "abc"
    monkeypatch.setenv("GROQ_API_KEY", "from-the-environment")
    assert setting("GROQ_API_KEY", path) == "from-the-environment"


def test_says_which_key_is_missing(tmp_path):
    with pytest.raises(LlmNotReady, match="GROQ_API_KEY"):
        connect("groq", env_file(tmp_path, "GROQ_API_KEY=\n"))


def test_sends_the_question_to_groq(tmp_path, sent):
    complete = connect("groq", env_file(tmp_path, "GROQ_API_KEY=not-a-real-key\n"))

    assert complete("Reply with JSON") == '{"answers": [true]}'

    [request] = sent
    body = json.loads(request.data)
    assert request.full_url == "https://api.groq.com/openai/v1/chat/completions"
    assert request.get_header("Authorization") == "Bearer not-a-real-key"
    assert request.get_header("User-agent") == "gethired/0.1"
    assert body["model"] == "openai/gpt-oss-20b"
    assert body["messages"] == [{"role": "user", "content": "Reply with JSON"}]
    assert (body["temperature"], body["response_format"]) == (0, {"type": "json_object"})
    assert complete.model == "groq/openai/gpt-oss-20b"


def test_ollama_needs_no_key_and_stays_on_this_computer(tmp_path, sent):
    connect("ollama", env_file(tmp_path, ""))("Reply with JSON")

    [request] = sent
    assert request.full_url.startswith("http://127.0.0.1:11434/")
    assert request.get_header("Authorization") is None


def test_another_model_can_be_chosen(tmp_path):
    path = env_file(tmp_path, "OLLAMA_MODEL=llama3\n")

    assert connect("ollama", path).model == "ollama/llama3"


def test_a_schema_asks_for_a_strictly_shaped_reply(tmp_path, sent):
    complete = connect(
        "groq",
        env_file(tmp_path, "GROQ_API_KEY=not-a-real-key\n"),
        model="openai/gpt-oss-120b",
        schema={"type": "object"},
        temperature=0.7,
    )

    complete("Reply with JSON")

    body = json.loads(sent[0].data)
    assert (body["model"], body["temperature"]) == ("openai/gpt-oss-120b", 0.7)
    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "reply", "strict": True, "schema": {"type": "object"}},
    }


def http_error(request, status, headers, body=b""):
    return urllib.error.HTTPError(request.full_url, status, "error", headers, io.BytesIO(body))


def test_waits_when_told_there_are_too_many_requests_and_counts_tokens(tmp_path, monkeypatch):
    calls, waited = [], []

    def answer(request, timeout):
        calls.append(request)
        if len(calls) == 1:
            raise http_error(request, 429, {"retry-after": "7"})
        reply = {"choices": [{"message": {"content": "{}"}}], "usage": {"total_tokens": 42}}
        return io.BytesIO(json.dumps(reply).encode())

    monkeypatch.setattr(urllib.request, "urlopen", answer)
    path = env_file(tmp_path, "GROQ_API_KEY=not-a-real-key\n")
    complete = connect("groq", path, sleep=waited.append)

    complete("Reply with JSON")

    assert (len(calls), waited) == (2, [7.0])
    assert (complete.requests, complete.tokens) == (1, 42)


def test_an_error_of_the_service_says_why(tmp_path, monkeypatch):
    def answer(request, timeout):
        raise http_error(request, 400, {}, b'{"error": {"message": "unsupported schema"}}')

    monkeypatch.setattr(urllib.request, "urlopen", answer)
    path = env_file(tmp_path, "GROQ_API_KEY=not-a-real-key\n")

    with pytest.raises(RuntimeError, match="400.*unsupported schema"):
        connect("groq", path)("Reply with JSON")


def test_the_settings_of_the_provider_can_be_replaced_for_another_model(tmp_path, sent):
    path = env_file(tmp_path, "GROQ_API_KEY=not-a-real-key\n")

    connect("groq", path, model="qwen/x", options={"reasoning_format": "hidden"})("JSON")

    body = json.loads(sent[0].data)
    assert body["reasoning_format"] == "hidden"
    assert "include_reasoning" not in body


@pytest.mark.parametrize(
    "headers, body",
    [({"retry-after": "864"}, b""), ({"retry-after": "7"}, b"on requests per day (RPD): Limit 100")],
    ids=["a long wait", "the day's limit"],
)
def test_a_quota_used_up_for_the_day_fails_at_once(tmp_path, monkeypatch, headers, body):
    waited = []

    def answer(request, timeout):
        raise http_error(request, 429, headers, body)

    monkeypatch.setattr(urllib.request, "urlopen", answer)
    path = env_file(tmp_path, "GROQ_API_KEY=not-a-real-key\n")

    with pytest.raises(LlmQuota):
        connect("groq", path, sleep=waited.append)("Reply with JSON")

    assert waited == []  # waiting up to a minute, four times, would change nothing


def test_calls_of_a_model_can_be_spaced_out(tmp_path, sent):
    now, waited = [100.0], []

    def sleep(seconds):
        waited.append(seconds)
        now[0] += seconds

    path = env_file(tmp_path, "GROQ_API_KEY=not-a-real-key\n")
    complete = connect("groq", path, sleep=sleep, min_interval=60, clock=lambda: now[0])

    complete("Reply with JSON")
    now[0] += 45
    complete("Reply with JSON")
    now[0] += 90
    complete("Reply with JSON")

    assert waited == [15.0]  # the first call and a call after the delay do not wait
    assert len(sent) == 3


@pytest.mark.parametrize("address", ["file:///etc/passwd", "ftp://example.net/x", "gopher://example.net", "/etc/passwd"])
def test_a_model_is_only_called_over_http_or_https(tmp_path, monkeypatch, address):
    from core import llm

    monkeypatch.setitem(llm.PROVIDERS["groq"], "url", address)
    path = env_file(tmp_path, "GROQ_API_KEY=not-a-real-key\n")

    with pytest.raises(ValueError, match="http"):
        connect("groq", path)
