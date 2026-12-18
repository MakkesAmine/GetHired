"""Makes the files the application runs the two models with (ONNX Runtime, no PyTorch), once:

    uv run python training/export_onnx.py

For each model it writes, in models/onnx/:
  - the graph with 8-bit weights, quantized by blocks of 32 (the weights only: the numbers that flow
    through stay in floating point). Notebook scores are the same as with PyTorch; the quantization
    of the activations too (int8 "dynamic") lost 7 points of F1 on the skill extractor, so it is not used;
  - the table of word vectors, apart from the graph, in half precision: looking up a word needs no
    computation, so the application reads the table from the disk instead of holding it in memory;
  - the tokenizer (for the embedder, the original SentencePiece file: 35 MB in memory instead of 250).
Then it checks that the new files answer like the PyTorch models, and stops if they do not.
Needs the training libraries (the `train` group) and about 5 GB of free memory.
"""

import hashlib
import json
import logging
import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ["USE_HUB_KERNELS"] = "NO"  # transformers would otherwise download code and run it
os.environ["HF_HUB_OFFLINE"] = "1"

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
import onnx
import torch
from huggingface_hub import hf_hub_download
from onnxruntime.quantization.matmul_nbits_quantizer import MatMulNBitsQuantizer
from onnxruntime.quantization.shape_inference import quant_pre_process
from transformers import AutoModel, AutoModelForTokenClassification

from api.memory import free_gb
from core import models as torch_models
from core import runtime

logging.getLogger("onnxruntime.quantization").setLevel(logging.WARNING)
OUTPUT = ROOT / "models" / "onnx"
BITS, BLOCK = 8, 32
EMBEDDER_ID = json.loads((ROOT / "models" / "embedder-choice.json").read_text(encoding="utf-8"))

SENTENCES = [
    "Built REST APIs with FastAPI and PostgreSQL",
    "Experience with Docker, Kubernetes and CI/CD pipelines",
    "Strong communication skills and ability to work in a team",
    "Développement d'applications web avec React et Node.js",
    "Gestion de projet agile et animation des cérémonies Scrum",
    "Analyse de données avec Python, pandas et SQL",
    "Maintenance of electrical systems and troubleshooting",
    "Responsable de la formation des nouveaux arrivants en magasin",
    "Machine learning models in production using PyTorch",
    "Rédaction de rapports et suivi budgétaire",
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def save_words(table: torch.Tensor, path: Path) -> None:
    """The word vectors in half precision, checked: no value is lost beyond half precision's own step."""
    exact = table.detach().numpy()
    half = exact.astype(np.float16)
    assert np.isfinite(half).all(), "a word vector does not fit in half precision"
    relative = np.abs(half.astype(np.float32) - exact) / np.maximum(np.abs(exact), 1e-3)
    assert relative.max() < 2e-3, f"half precision loses too much ({relative.max():.1e})"
    np.save(path, half)


def export_graph(run, hidden: int, folder: Path, name: str) -> Path:
    """The model without its word table, as a graph that takes the word vectors in.

    The example holds padding on purpose: without it, transformers skips the attention mask and the
    exported graph would ignore it.
    """

    class Wrapped(torch.nn.Module):
        def forward(self, inputs_embeds, attention_mask):
            return run(inputs_embeds, attention_mask)

    mask = torch.ones(3, 12, dtype=torch.long)
    mask[1, 7:] = 0
    mask[2, 3:] = 0
    batch = torch.export.Dim("batch", min=1, max=512)
    length = torch.export.Dim("length", min=2, max=512)
    program = torch.onnx.export(
        Wrapped(),
        (torch.randn(3, 12, hidden), mask),
        dynamo=True,
        dynamic_shapes={"inputs_embeds": {0: batch, 1: length}, "attention_mask": {0: batch, 1: length}},
        input_names=["inputs_embeds", "attention_mask"],
        output_names=["output"],
    )
    path = folder / f"{name}-exact.onnx"
    program.save(str(path), external_data=False)
    return path


def quantize(graph: Path, output: Path) -> None:
    prepared = graph.with_name(graph.stem + "-prepared.onnx")
    quant_pre_process(str(graph), str(prepared), skip_symbolic_shape=True)
    quantizer = MatMulNBitsQuantizer(
        onnx.load(str(prepared)), bits=BITS, block_size=BLOCK, is_symmetric=True
    )
    quantizer.process()
    for old in (output, output.with_name(output.name + ".data")):
        old.unlink(missing_ok=True)
    quantizer.model.save_model_to_file(str(output), True)  # the weights in a file of their own


def export_tagger(work: Path) -> None:
    model = AutoModelForTokenClassification.from_pretrained(
        ROOT / "models" / "skill-extractor", dtype=torch.float32
    ).eval()
    save_words(model.model.embeddings.tok_embeddings.weight, OUTPUT / "tagger-words.npy")
    hidden = model.config.hidden_size
    exact = export_graph(lambda e, m: model(inputs_embeds=e, attention_mask=m).logits, hidden, work, "tagger")
    quantize(exact, OUTPUT / "tagger.onnx")
    shutil.copy(ROOT / "models" / "skill-extractor" / "tokenizer.json", OUTPUT / "tagger-tokenizer.json")


def export_embedder(work: Path) -> int:
    model = AutoModel.from_pretrained(ROOT / "models" / "skill-embedder", dtype=torch.float32).eval()
    save_words(model.embeddings.word_embeddings.weight, OUTPUT / "embedder-words.npy")
    hidden = model.config.hidden_size
    exact = export_graph(
        lambda e, m: model(inputs_embeds=e, attention_mask=m).last_hidden_state, hidden, work, "embedder"
    )
    quantize(exact, OUTPUT / "embedder.onnx")
    shutil.copy(
        hf_hub_download(EMBEDDER_ID["id"], "sentencepiece.bpe.model", revision=EMBEDDER_ID["revision"],
                        local_files_only=True),
        OUTPUT / "embedder-sentencepiece.model",
    )
    return hidden


def check() -> dict:
    """The exported models against the PyTorch ones, on sentences in English and French."""
    words = [sentence.split() for sentence in SENTENCES]
    want = torch_models.Tagger(device="cpu")(words)
    got = runtime.Tagger(OUTPUT)(words)
    same = sum(a == b for a, b in zip(want, got, strict=True)) / len(words)
    reference = torch_models.Embedder(device="cpu")
    exported = runtime.Embedder(OUTPUT)
    texts = SENTENCES + ["Python", "gestion de projet", "x " * 300]
    closeness = (reference.queries(texts) * exported.queries(texts)).sum(axis=1)
    print(f"tagger: same skills found in {same:.0%} of {len(words)} sentences")
    print(f"embedder: closeness to the PyTorch vectors, lowest {closeness.min():.5f}")
    assert same >= 0.9, "the exported tagger answers differently from the PyTorch one"
    assert closeness.min() >= 0.99, "the exported embedder answers differently from the PyTorch one"
    return {"tagger_same": round(same, 3), "embedder_lowest_closeness": round(float(closeness.min()), 5)}


def write_manifest(dimensions: int, verified: dict | None) -> None:
    prefixes = json.loads((ROOT / "models" / "skill-embedder" / "prefixes.json").read_text(encoding="utf-8"))
    files = sorted(path for path in OUTPUT.iterdir() if path.name != "manifest.json")
    manifest = {
        "format": 1,
        "quantization": f"{BITS}-bit weights by blocks of {BLOCK}",
        "embedder": {"dimensions": dimensions, "prefixes": prefixes, "model": EMBEDDER_ID["id"]},
        "verified": verified,
        "files": {path.name: {"bytes": path.stat().st_size, "sha256": sha256(path)} for path in files},
    }
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")


def main() -> None:
    """`--finish` skips the export and only checks the files already made."""
    OUTPUT.mkdir(parents=True, exist_ok=True)
    if "--finish" in sys.argv:
        dimensions = int(np.load(OUTPUT / "embedder-words.npy", mmap_mode="r").shape[1])
    else:
        available = free_gb()
        if available is not None and available < 4.5:
            sys.exit(f"Only {available:.1f} GB of memory is free; the export needs about 5 GB. Close some programs.")
        with tempfile.TemporaryDirectory() as work:
            export_tagger(Path(work))
            dimensions = export_embedder(Path(work))
    write_manifest(dimensions, None)  # the embedder reads its prefixes there
    write_manifest(dimensions, check())
    manifest = json.loads((OUTPUT / "manifest.json").read_text(encoding="utf-8"))
    total = sum(entry["bytes"] for entry in manifest["files"].values())
    print(f"models/onnx: {len(manifest['files'])} files, {total / 2**20:.0f} MB")


if __name__ == "__main__":
    main()
