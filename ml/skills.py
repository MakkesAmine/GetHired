"""Skills in job ads: the annotated data sets, a dictionary baseline, and how to score an answer.

A skill is a span of words in a sentence, written (start, end) with the end excluded:
in ["knows", "Python", "well"], the span (1, 2) is "Python".
"""

from __future__ import annotations

import html
import json
import random
import re
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import NamedTuple

Span = tuple[int, int]

LABELS = ["O", "B", "I"]  # outside a skill, first word of a skill, next words of a skill
IGNORED = -100  # a label the loss function skips


class Sentence(NamedTuple):
    tokens: list[str]
    spans: list[Span]
    source: str


def tag_spans(tags: Sequence[str]) -> list[Span]:
    """Spans from BIO tags: B begins a skill, I continues it, O is outside."""
    spans, start = [], None
    for position, tag in enumerate([*tags, "O"]):
        kind = tag[0]
        if start is not None and kind != "I":
            spans.append((start, position))
            start = None
        if kind == "B" or (kind == "I" and start is None):
            start = position
    return spans


def span_tags(spans: Iterable[Span], length: int) -> list[str]:
    """The reverse of tag_spans: one tag per word."""
    tags = ["O"] * length
    for start, end in spans:
        tags[start] = "B"
        tags[start + 1 : end] = ["I"] * (end - start - 1)
    return tags


def piece_labels(word_of_piece: Sequence[int | None], tags: Sequence[str]) -> list[int]:
    """Labels for a tokenizer's pieces: the first piece of each word carries the word's label.

    `word_of_piece` gives the word each piece comes from (None for start and end markers).
    """
    labels, previous = [], None
    for word in word_of_piece:
        first = word is not None and word != previous
        labels.append(LABELS.index(tags[word]) if first else IGNORED)
        previous = word
    return labels


def word_predictions(
    word_of_piece: Sequence[int | None], predicted: Sequence[int], n_words: int
) -> list[str]:
    """One tag per word, read from the first piece of the word; words cut off count as outside."""
    tags, previous = ["O"] * n_words, None
    for word, label in zip(word_of_piece, predicted):
        if word is not None and word != previous:
            tags[word] = LABELS[label]
        previous = word
    return tags


WORD = re.compile(r"\w+['’](?=\w)|\w+|[^\w\s]")  # one word or one punctuation mark


def split_words(text: str) -> list[str]:
    """Words and punctuation, as in the annotated data; "d'Excel" gives "d'" and "Excel".

    Web codes left in offers ("&amp;") become characters again. Square brackets become round ones:
    they are kept for marking skills by hand.
    """
    text = html.unescape(text).replace("[", "(").replace("]", ")")
    return WORD.findall(text)


def write_brackets(tokens: Sequence[str], spans: Iterable[Span]) -> str:
    """The sentence with each skill between brackets, easy to correct in a text editor."""
    words = list(tokens)
    for start, end in spans:
        words[start] = "[" + words[start]
        words[end - 1] += "]"
    return " ".join(words)


def read_brackets(line: str) -> tuple[list[str], list[Span]]:
    """The reverse of write_brackets, tolerant of spaces typed inside the brackets."""
    tokens: list[str] = []
    spans: list[Span] = []
    start = None
    for piece in line.replace("[", " [ ").replace("]", " ] ").split():
        if piece == "[":
            if start is not None:
                raise ValueError(f"a bracket opens inside another: {line}")
            start = len(tokens)
        elif piece == "]":
            if start is None or start == len(tokens):
                raise ValueError(f"a bracket closes without a skill before it: {line}")
            spans.append((start, len(tokens)))
            start = None
        else:
            tokens.append(piece)
    if start is not None:
        raise ValueError(f"a bracket is never closed: {line}")
    return tokens, spans


def merge_spans(*layers: Iterable[Span]) -> list[Span]:
    """All spans of all layers; those that overlap become one."""
    merged: list[Span] = []
    for start, end in sorted(span for layer in layers for span in layer):
        if merged and start < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _read_lines(path: Path) -> list[dict]:
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def read_skillspan(path: Path) -> list[Sentence]:
    """SkillSpan marks skills ("communicate clearly") and knowledge ("Python"): we want both."""
    return [
        Sentence(
            row["tokens"],
            merge_spans(tag_spans(row["tags_skill"]), tag_spans(row["tags_knowledge"])),
            "skillspan",
        )
        for row in _read_lines(path)
    ]


def read_green(path: Path) -> list[Sentence]:
    """Green also marks job titles, which are not skills."""
    sentences = []
    for row in _read_lines(path):
        tags = [tag if tag.endswith("HARD_SKILLS") else "O" for tag in row["tags_skill"]]
        sentences.append(Sentence(row["tokens"], tag_spans(tags), "green"))
    return sentences


def _text_key(sentence: Sentence) -> str:
    return " ".join(sentence.tokens).lower()


def drop_seen(train: list[Sentence], *evaluation: list[Sentence]) -> list[Sentence]:
    """Training sentences without copies, and without any sentence used to evaluate."""
    seen = {_text_key(sentence) for part in evaluation for sentence in part}
    kept = []
    for sentence in train:
        key = _text_key(sentence)
        if key not in seen:
            kept.append(sentence)
            seen.add(key)
    return kept


def _overlap(first: Span, second: Span) -> bool:
    return first[0] < second[1] and second[0] < first[1]


def _words(spans: Iterable[Span]) -> set[int]:
    return {word for start, end in spans for word in range(start, end)}


def span_scores(gold: list[list[Span]], predicted: list[list[Span]]) -> dict[str, float]:
    """Precision, recall and F1, one list of spans per sentence.

    exact: the span found is exactly the annotated one.
    word: each word counts on its own, inside a skill or not.
    overlap: a span counts if it shares one word with an annotated one. This one is generous:
    marking a whole sentence scores well, so read it next to the two others.

    Also the mean length, in words, of the annotated and of the found skills.
    """
    n_gold = n_found = exact = useful = covered = 0
    gold_words = found_words = right_words = gold_length = found_length = 0
    for expected, found in zip(gold, predicted, strict=True):
        n_gold += len(expected)
        n_found += len(found)
        exact += len(set(expected) & set(found))
        useful += sum(any(_overlap(span, other) for other in expected) for span in found)
        covered += sum(any(_overlap(span, other) for other in found) for span in expected)
        gold_words += len(_words(expected))
        found_words += len(_words(found))
        right_words += len(_words(expected) & _words(found))
        gold_length += sum(end - start for start, end in expected)
        found_length += sum(end - start for start, end in found)

    def ratio(part: float, whole: float) -> float:
        return part / whole if whole else 0.0

    scores = {}
    for name, right_found, found_total, right_gold, gold_total in [
        ("exact", exact, n_found, exact, n_gold),
        ("word", right_words, found_words, right_words, gold_words),
        ("overlap", useful, n_found, covered, n_gold),
    ]:
        precision, recall = ratio(right_found, found_total), ratio(right_gold, gold_total)
        scores[f"{name}_precision"] = precision
        scores[f"{name}_recall"] = recall
        scores[f"{name}_f1"] = ratio(2 * precision * recall, precision + recall)
    scores["mean_gold_length"] = ratio(gold_length, n_gold)
    scores["mean_found_length"] = ratio(found_length, n_found)
    return scores


def bootstrap_interval(
    gold: list[list[Span]], predicted: list[list[Span]], measure: str = "exact_f1",
    resamples: int = 1000, seed: int = 0,
) -> tuple[float, float]:
    """Where the score would fall 95 times out of 100 with other sentences like these.

    Sentences are drawn again at random, with repeats, and the score recomputed each time.
    """
    rng = random.Random(seed)
    values = []
    for _ in range(resamples):
        picked = [rng.randrange(len(gold)) for _ in gold]
        scores = span_scores([gold[i] for i in picked], [predicted[i] for i in picked])
        values.append(scores[measure])
    values.sort()
    return values[int(0.025 * resamples)], values[int(0.975 * resamples) - 1]


class SkillDictionary:
    """The simplest extractor: look for known skill labels in the sentence, longest first."""

    def __init__(self, labels: Iterable[str]):
        self.labels: set[tuple[str, ...]] = set()
        for label in labels:
            words = tuple(re.sub(r"\([^)]*\)", " ", label).lower().split())
            if len(" ".join(words)) > 1:  # one-letter labels match everywhere
                self.labels.add(words)
        self.longest = max((len(words) for words in self.labels), default=0)

    def find(self, tokens: Sequence[str]) -> list[Span]:
        words = [token.lower() for token in tokens]
        spans, position = [], 0
        while position < len(words):
            for length in range(min(self.longest, len(words) - position), 0, -1):
                if tuple(words[position : position + length]) in self.labels:
                    spans.append((position, position + length))
                    position += length
                    break
            else:
                position += 1
        return spans
