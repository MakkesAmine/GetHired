"""Loads the two models of phase 2 from disk. Nothing is downloaded and no code is fetched."""

import json
import os
from pathlib import Path

os.environ["USE_HUB_KERNELS"] = "NO"  # transformers would otherwise download code and run it
os.environ["HF_HUB_OFFLINE"] = "1"

import numpy as np
import torch

from core.extraction import SkillFinder, SkillIndex, SkillLinker
from ml.skills import tag_spans, word_predictions

MODELS = Path(__file__).resolve().parents[1] / "models"
MAX_PIECES = 256

# Below this closeness a mention stays "unrecognised". Measured in notebook 14: links made by
# meaning above 0.75 are about as often right as exact names; below it, precision collapses.
LINK_THRESHOLD = 0.75


def _best_device() -> str:
    return "cuda" if torch.cuda.is_available() else "cpu"


def _load(model_class, folder: Path, device: str):
    from transformers import AutoTokenizer

    if device == "cuda":
        # device_map loads the weights straight on the card, without a copy in the computer's
        # memory. It needs `accelerate`, which only the training environment has.
        model = model_class.from_pretrained(folder, dtype=torch.bfloat16, device_map=device)
    else:
        model = model_class.from_pretrained(folder, dtype=torch.float32)
    return AutoTokenizer.from_pretrained(folder), model.eval()


class Tagger:
    """The fine-tuned model that marks the words naming a skill."""

    def __init__(self, folder: Path = MODELS / "skill-extractor", device: str | None = None):
        from transformers import AutoModelForTokenClassification

        self.device = device or _best_device()
        self.tokenizer, self.model = _load(AutoModelForTokenClassification, folder, self.device)

    @torch.no_grad()
    def __call__(self, sentences: list[list[str]], batch_size: int = 32) -> list[list[tuple]]:
        found: list[list[tuple]] = [[] for _ in sentences]
        # Sentences of similar length go together, so less time is spent on padding.
        order = sorted((i for i, s in enumerate(sentences) if s), key=lambda i: len(sentences[i]))
        for first in range(0, len(order), batch_size):
            index = order[first : first + batch_size]
            batch = self.tokenizer(
                [sentences[i] for i in index],
                is_split_into_words=True,
                truncation=True,
                max_length=MAX_PIECES,
                padding=True,
                return_tensors="pt",
            )
            best = self.model(**batch.to(self.device)).logits.argmax(-1).cpu().tolist()
            for row, i in enumerate(index):
                tags = word_predictions(batch.word_ids(row), best[row], len(sentences[i]))
                found[i] = tag_spans(tags)
        return found


class Embedder:
    """The fine-tuned model that turns a text into a vector; close meanings give close vectors."""

    def __init__(self, folder: Path = MODELS / "skill-embedder", device: str | None = None):
        from transformers import AutoModel

        self.device = device or _best_device()
        self.tokenizer, self.model = _load(AutoModel, folder, self.device)
        self.prefixes = json.loads((folder / "prefixes.json").read_text(encoding="utf-8"))

    def queries(self, texts: list[str]) -> np.ndarray:
        """For what is searched: a mention found in a CV."""
        return self._vectors([self.prefixes["query"] + text for text in texts])

    def passages(self, texts: list[str]) -> np.ndarray:
        """For what is searched in: the names of the reference skills."""
        return self._vectors([self.prefixes["passage"] + text for text in texts])

    @torch.no_grad()
    def _vectors(self, texts: list[str], batch_size: int = 128) -> np.ndarray:
        vectors = np.zeros((len(texts), self.model.config.hidden_size), dtype=np.float32)
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        for first in range(0, len(order), batch_size):
            index = order[first : first + batch_size]
            batch = self.tokenizer(
                [texts[i] for i in index],
                truncation=True,
                max_length=512,
                padding=True,
                return_tensors="pt",
            ).to(self.device)
            hidden = self.model(**batch).last_hidden_state.float()
            mask = batch["attention_mask"].unsqueeze(-1)
            mean = (hidden * mask).sum(1) / mask.sum(1)  # average of the words, padding left out
            vectors[index] = torch.nn.functional.normalize(mean, dim=1).cpu().numpy()
        return vectors


def load_finder(device: str | None = None) -> tuple[SkillFinder, Embedder]:
    """Everything needed to find skills. The skill index is built by training/build_index.py."""
    embedder = Embedder(device=device)
    index = SkillIndex.load(MODELS / "skill-index")
    linker = SkillLinker(index, embedder.queries, LINK_THRESHOLD)
    return SkillFinder(Tagger(device=device), linker), embedder
