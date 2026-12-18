"""Publishing the models once, and fetching them when the image is built: what arrives must be
what was sent."""

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "models_hub.py"
spec = importlib.util.spec_from_file_location("models_hub", SCRIPT)
hub = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hub)


def make_models(folder: Path) -> Path:
    """A models folder as training/export_onnx.py and training/build_index.py leave it."""
    (folder / "onnx").mkdir(parents=True)
    (folder / "skill-index").mkdir()
    (folder / "matching").mkdir()
    files = {"tagger.onnx": b"graph", "tagger-words.npy": b"words" * 100}
    for name, content in files.items():
        (folder / "onnx" / name).write_bytes(content)
    manifest = {"files": {n: {"bytes": len(c), "sha256": hashlib.sha256(c).hexdigest()} for n, c in files.items()}}
    (folder / "onnx" / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    for name in ("vectors.npy", "skills.json", "catalog.jsonl"):
        (folder / "skill-index" / name).write_bytes(b"x")
    for name in ("model.txt", "meta.json"):
        (folder / "matching" / name).write_bytes(b"x")
    return folder


def test_complete_and_intact_models_have_nothing_to_report(tmp_path):
    assert hub.problems(make_models(tmp_path)) == []


def test_a_file_that_was_cut_short_is_reported(tmp_path):
    models = make_models(tmp_path)
    (models / "onnx" / "tagger-words.npy").write_bytes(b"words")

    assert any("tagger-words.npy" in problem and "size" in problem for problem in hub.problems(models))


def test_a_file_that_was_changed_without_changing_size_is_reported(tmp_path):
    models = make_models(tmp_path)
    (models / "onnx" / "tagger.onnx").write_bytes(b"GRAPH")

    assert any("tagger.onnx" in problem and "content" in problem for problem in hub.problems(models))


def test_a_missing_file_or_folder_is_reported(tmp_path):
    models = make_models(tmp_path)
    (models / "onnx" / "tagger.onnx").unlink()
    (models / "matching" / "model.txt").unlink()

    found = " ".join(hub.problems(models))

    assert "tagger.onnx" in found
    assert "model.txt" in found


def test_without_any_export_it_says_so(tmp_path):
    assert any("manifest" in problem for problem in hub.problems(tmp_path))


def test_the_token_comes_from_the_environment_first_then_from_a_secret_file(tmp_path):
    secret = tmp_path / "hf_token"
    secret.write_text("from-file\n", encoding="utf-8")

    assert hub.find_token({"HF_TOKEN": "from-env"}, secret) == "from-env"
    assert hub.find_token({}, secret) == "from-file"
    assert hub.find_token({}, tmp_path / "missing") is None  # a public repository needs none


def test_only_the_files_the_application_runs_are_published():
    assert hub.PUBLISHED == ["onnx/*", "skill-index/*", "matching/*"]


def test_a_download_that_fails_says_what_to_check_and_never_shows_the_token(tmp_path, monkeypatch, capsys):
    import sys
    from types import SimpleNamespace

    def refused(**kwargs):
        raise RuntimeError(f"401 Unauthorized for token {kwargs['token']}")

    monkeypatch.setitem(sys.modules, "huggingface_hub", SimpleNamespace(snapshot_download=refused))
    monkeypatch.setenv("HF_TOKEN", "hf_secret_value")

    with pytest.raises(SystemExit) as stopped:
        hub.download("someone/models", tmp_path, "main")

    message = str(stopped.value)
    assert "someone/models" in message
    assert "hf_token" in message  # the secret file to add for a private repository
    assert "hf_secret_value" not in message
    assert "hf_secret_value" not in capsys.readouterr().err
