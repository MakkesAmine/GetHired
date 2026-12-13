"""Calling a language model. The network is replaced: no key and no internet are needed."""

import io
import json
import urllib.request

import pytest

from core.llm import LlmNotReady, connect, setting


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
