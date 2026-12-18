"""The models are too big for git (about 740 MB): they are kept on the Hugging Face Hub, and the
image of the API fetches them when it is built.

    uv run python scripts/models_hub.py upload --repo your-name/gethired-models --private
    python scripts/models_hub.py download --repo your-name/gethired-models --folder models

`upload` is run once, by you, after `hf auth login` (your account, your token: this script never
asks for one). `download` takes a token from HF_TOKEN or from a secret file only when the
repository is private. Whatever arrives is checked against the sizes and SHA-256 of the manifest that
training/export_onnx.py wrote: a file cut short or changed is refused.

Only the standard library and huggingface_hub are needed (the Docker image installs nothing else
to run this).
"""

import argparse
import hashlib
import json
import os
import sys
from collections.abc import Mapping
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# What the application runs. The PyTorch models (models/skill-extractor, models/skill-embedder) are only
# for training and stay out.
PUBLISHED = ["onnx/*", "skill-index/*", "matching/*"]
NEEDED = ["skill-index/vectors.npy", "skill-index/skills.json", "skill-index/catalog.jsonl", "matching/model.txt", "matching/meta.json"]
SECRET_FILE = Path("/run/secrets/hf_token")  # where Docker (and Render's secret files) put a build secret


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def problems(models: Path) -> list[str]:
    """What is missing or wrong in a models folder. Empty when the application can use it."""
    manifest_path = models / "onnx" / "manifest.json"
    if not manifest_path.exists():
        return [f"{manifest_path} is missing: run training/export_onnx.py (the manifest comes last)"]
    found = []
    for name, expected in json.loads(manifest_path.read_text(encoding="utf-8"))["files"].items():
        path = models / "onnx" / name
        if not path.exists():
            found.append(f"onnx/{name} is missing")
        elif path.stat().st_size != expected["bytes"]:
            found.append(f"onnx/{name} has the wrong size ({path.stat().st_size} instead of {expected['bytes']})")
        elif sha256(path) != expected["sha256"]:
            found.append(f"onnx/{name} has the right size but not the right content")
    found += [f"{name} is missing" for name in NEEDED if not (models / name).exists()]
    return found


def find_token(environment: Mapping[str, str], secret_file: Path = SECRET_FILE) -> str | None:
    """HF_TOKEN, else the secret file of a build, else nothing (enough for a public repository)."""
    if token := environment.get("HF_TOKEN", "").strip():
        return token
    try:
        return secret_file.read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def upload(repo: str, models: Path, private: bool) -> None:
    from huggingface_hub import HfApi

    if found := problems(models):
        sys.exit("Not published, the models are not in order:\n  " + "\n  ".join(found))
    api = HfApi()  # the token of `hf auth login`
    api.create_repo(repo, repo_type="model", private=private, exist_ok=True)
    api.upload_folder(repo_id=repo, repo_type="model", folder_path=str(models), allow_patterns=PUBLISHED,
                      commit_message="Models of the application (ONNX, skill index, matching)")
    print(f"published to https://huggingface.co/{repo} ({'private' if private else 'public'})")


def download(repo: str, models: Path, revision: str) -> None:
    from huggingface_hub import snapshot_download

    try:
        snapshot_download(repo_id=repo, repo_type="model", revision=revision, local_dir=str(models),
                          allow_patterns=PUBLISHED, token=find_token(os.environ))
    except Exception as error:  # noqa: BLE001 - whatever the network or the Hub says, the same advice
        sys.exit(
            f"Could not fetch {repo} ({type(error).__name__}). Check the name of the repository; if it is "
            "private, the build needs a read token as a secret file named hf_token (or HF_TOKEN here)."
        )
    if found := problems(models):
        sys.exit("The download is not what was published:\n  " + "\n  ".join(found))
    print(f"models ready in {models}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="models_hub.py", description="Publish the models of the application to the Hugging Face Hub, or fetch them.")
    commands = parser.add_subparsers(dest="command", required=True)
    up = commands.add_parser("upload", help="publish models/ (once, by you)")
    up.add_argument("--repo", required=True, help="your-name/gethired-models")
    up.add_argument("--private", action="store_true", help="a private repository (the build then needs a token)")
    up.add_argument("--folder", type=Path, default=ROOT / "models")
    down = commands.add_parser("download", help="fetch the models and check them")
    down.add_argument("--repo", required=True)
    down.add_argument("--folder", type=Path, default=ROOT / "models")
    down.add_argument("--revision", default="main", help="a commit, to build the same image twice")
    arguments = parser.parse_args(argv)
    if arguments.command == "upload":
        upload(arguments.repo, arguments.folder, arguments.private)
    else:
        download(arguments.repo, arguments.folder, arguments.revision)


if __name__ == "__main__":
    main()
