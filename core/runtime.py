"""The two local models of phase 2, run with ONNX Runtime.

PyTorch is not needed to use the models, only to make them: training/export_onnx.py turns each one
into a graph with 8-bit weights (a file to read, not a library to load), a table of word vectors
read from the disk when a word is looked up, and a tokenizer. Same answers as PyTorch (notebooks 12
and 13 give the same scores), and the API goes from 2.6 GB to about 300 MB of memory.

The memory used while computing grows with (sentences in a batch x their length), so sentences are
grouped by a budget of word pieces rather than by a fixed number.
"""

import ctypes
import json
import os
from collections import OrderedDict
from collections.abc import Callable, Hashable, Iterable, Iterator
from pathlib import Path
from threading import Lock

import numpy as np
from onnxruntime import InferenceSession, SessionOptions
from sentencepiece import SentencePieceProcessor
from tokenizers import Tokenizer

from core.constants import LINK_THRESHOLD, MAX_PIECES, MODELS
from core.cpu import available_cpus, threads  # noqa: F401 - the tests and the callers read them here
from core.extraction import SkillFinder, SkillIndex, SkillLinker
from ml.skills import tag_spans, word_predictions

TAGGER_BUDGET = 512  # word pieces per batch (padding included): about 40 MB of memory while computing
EMBEDDER_BUDGET = 1024
REMEMBERED_SENTENCES = 4096  # what the tagger found, per sentence (a CV and an offer are a few hundred)
REMEMBERED_TEXTS = 8192  # one vector of 1.5 KB per text: about 12 MB


class Memo:
    """A bounded memory of answers: the least recently used one is forgotten first. The same CV is
    read for its score, then again for every match; on a slow processor, once is what is affordable.
    Used from several threads."""

    def __init__(self, size: int):
        self.size = size
        self._items: OrderedDict = OrderedDict()
        self._lock = Lock()

    def get(self, key: Hashable):
        with self._lock:
            if key not in self._items:
                return None
            self._items.move_to_end(key)
            return self._items[key]

    def put(self, key: Hashable, value) -> None:
        with self._lock:
            self._items[key] = value
            self._items.move_to_end(key)
            while len(self._items) > self.size:
                self._items.popitem(last=False)

    def __len__(self) -> int:
        return len(self._items)


def batches(order: Iterable, length: Callable, budget: int, most: int = 64) -> Iterator[list]:
    """Groups of similar length, each holding at most `budget` word pieces once padded.

    `order` must go from the shortest to the longest, so that the item added is the longest of its
    batch. An item longer than the budget is computed alone.
    """
    batch: list = []
    for item in order:
        if batch and ((len(batch) + 1) * length(item) > budget or len(batch) >= most):
            yield batch
            batch = []
        batch.append(item)
    if batch:
        yield batch


def pad(rows: list[list[int]]) -> tuple[np.ndarray, np.ndarray]:
    """The ids as one table, and a mask that is 1 on the real ones and 0 on the padding."""
    width = max(len(row) for row in rows)
    ids = np.array([row + [0] * (width - len(row)) for row in rows], dtype=np.int64)
    mask = np.array([[1] * len(row) + [0] * (width - len(row)) for row in rows], dtype=np.int64)
    return ids, mask


def xlmr_ids(pieces: list[int], limit: int = 512) -> list[int]:
    """SentencePiece ids as the embedder's vocabulary (XLM-RoBERTa) numbers them: <s> and </s>
    around the text, every piece one place further, and 3 for an unknown one."""
    return [0, *[piece + 1 if piece else 3 for piece in pieces[: limit - 2]], 2]


def release_memory() -> None:
    """Gives back to the system the memory the last computation freed but the allocator kept
    (on Linux; nowhere else is it needed)."""
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass


def _session(graph: Path) -> InferenceSession:
    options = SessionOptions()
    options.intra_op_num_threads = threads()
    options.inter_op_num_threads = 1
    options.enable_cpu_mem_arena = False  # no reserve "just in case"
    options.enable_mem_pattern = False
    return InferenceSession(str(graph), options, providers=["CPUExecutionProvider"])


_PRELOADED: dict[Path, Tokenizer] = {}


def tagger_tokenizer(folder: Path) -> Tokenizer:
    """The tokenizer of the tagger: the one `preload` read, else read now."""
    path = folder / "tagger-tokenizer.json"
    return _PRELOADED.pop(path, None) or Tokenizer.from_file(str(path))


def preload(models: Path = MODELS) -> None:
    """Reads the tokenizer ahead of time. Reading its file briefly takes about 390 MB, for the 66 MB
    it keeps: it must happen before the rest of the application is loaded, in a small container."""
    path = models / "onnx" / "tagger-tokenizer.json"
    if (models / "onnx" / "manifest.json").exists():
        _PRELOADED[path] = Tokenizer.from_file(str(path))
        release_memory()


class Tagger:
    """The fine-tuned model that marks the words naming a skill."""

    def __init__(self, folder: Path = MODELS / "onnx"):
        self.tokenizer = tagger_tokenizer(folder)
        self.tokenizer.enable_truncation(MAX_PIECES)
        self.tokenizer.no_padding()  # padding is done here, with its mask
        self.words = np.load(folder / "tagger-words.npy", mmap_mode="r")  # read when a word is looked up
        self.session = _session(folder / "tagger.onnx")
        self.memo = Memo(REMEMBERED_SENTENCES)

    def __call__(self, sentences: list[list[str]], budget: int = TAGGER_BUDGET) -> list[list[tuple]]:
        found: list[list[tuple]] = [[] for _ in sentences]
        waiting: dict[tuple, list[int]] = {}  # a sentence not seen yet, and where it was asked
        for i, sentence in enumerate(sentences):
            if not sentence:
                continue
            known = self.memo.get(key := tuple(sentence))
            if known is None:
                waiting.setdefault(key, []).append(i)
            else:
                found[i] = list(known)
        encoded = {key: self.tokenizer.encode(list(key), is_pretokenized=True) for key in waiting}
        order = sorted(encoded, key=lambda key: len(encoded[key].ids))
        for group in batches(order, lambda key: len(encoded[key].ids), budget):
            ids, mask = pad([encoded[key].ids for key in group])
            inputs = {"inputs_embeds": self.words[ids].astype(np.float32), "attention_mask": mask}
            best = self.session.run(None, inputs)[0].argmax(-1)
            for row, key in enumerate(group):
                spans = tag_spans(word_predictions(encoded[key].word_ids, best[row].tolist(), len(key)))
                self.memo.put(key, tuple(spans))
                for i in waiting[key]:
                    found[i] = list(spans)
        release_memory()
        return found


class Embedder:
    """The fine-tuned model that turns a text into a vector; close meanings give close vectors."""

    def __init__(self, folder: Path = MODELS / "onnx"):
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        self.prefixes = manifest["embedder"]["prefixes"]
        self.dimensions = manifest["embedder"]["dimensions"]
        self.pieces = SentencePieceProcessor(model_file=str(folder / "embedder-sentencepiece.model"))
        self.words = np.load(folder / "embedder-words.npy", mmap_mode="r")
        self.session = _session(folder / "embedder.onnx")
        self.memo = Memo(REMEMBERED_TEXTS)

    def queries(self, texts: list[str]) -> np.ndarray:
        """For what is searched: a mention found in a CV."""
        return self._vectors([self.prefixes["query"] + text for text in texts])

    def passages(self, texts: list[str]) -> np.ndarray:
        """For what is searched in: the names of the reference skills."""
        return self._vectors([self.prefixes["passage"] + text for text in texts])

    def _vectors(self, texts: list[str], budget: int = EMBEDDER_BUDGET) -> np.ndarray:
        vectors = np.zeros((len(texts), self.dimensions), dtype=np.float32)
        waiting: dict[str, list[int]] = {}  # a text not seen yet, and where it was asked
        for i, text in enumerate(texts):
            known = self.memo.get(text)
            if known is None:
                waiting.setdefault(text, []).append(i)
            else:
                vectors[i] = known
        ids_of = {text: xlmr_ids(self.pieces.encode(text)) for text in waiting}
        order = sorted(ids_of, key=lambda text: len(ids_of[text]))
        for group in batches(order, lambda text: len(ids_of[text]), budget):
            ids, mask = pad([ids_of[text] for text in group])
            inputs = {"inputs_embeds": self.words[ids].astype(np.float32), "attention_mask": mask}
            hidden = self.session.run(None, inputs)[0]
            weights = mask[:, :, None].astype(np.float32)
            mean = (hidden * weights).sum(1) / weights.sum(1)  # average of the words, padding left out
            for row, text in enumerate(group):
                vector = mean[row] / np.linalg.norm(mean[row])
                self.memo.put(text, vector)
                vectors[waiting[text]] = vector
        release_memory()
        return vectors


def load_finder(device: str | None = None, models: Path = MODELS) -> tuple[SkillFinder, Embedder]:
    """Everything needed to find skills. Files made by training/export_onnx.py and
    training/build_index.py. GETHIRED_MODELS=torch (or a graphics card asked for) uses the PyTorch
    models instead, for a computer short of memory that has a card."""
    if device == "cuda" or os.environ.get("GETHIRED_MODELS") == "torch":
        from core.models import load_finder as load_torch_finder

        return load_torch_finder(device)
    folder = models / "onnx"
    if not (folder / "manifest.json").exists():
        raise FileNotFoundError(
            f"No exported models in {folder}. Make them once with: "
            "uv run python training/export_onnx.py (or download them: python scripts/models_hub.py download)"
        )
    tagger = Tagger(folder)
    embedder = Embedder(folder)
    index = SkillIndex.load(models / "skill-index")
    linker = SkillLinker(index, embedder.queries, LINK_THRESHOLD)
    release_memory()
    return SkillFinder(tagger, linker), embedder
