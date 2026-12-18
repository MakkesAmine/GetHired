"""Finds the skills in a text and links each one to a reference skill.

1. The text is cut into short units (lines, bullets, sentences), as the model was trained.
2. The fine-tuned model marks the words that name a skill; known tool names are added.
3. Each mention is linked: by its exact name, else by meaning (closest vector), else it stays
   "unrecognised" rather than being guessed.

The two models are passed in, so this logic can be tested without them (see core/models.py).
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from core.tools import find_tools, tool_key, tool_named
from ml.skills import WORD

MAX_WORDS = 60
MAX_LIST_ITEM_WORDS = 5
UNIT_BREAKS = re.compile(r"\n|[•;|]|(?<=[.!?])\s+(?=[A-ZÀ-Ý])")
EDGES = " .,:;!?()[]{}\"'«»-–—"
LANGUAGE_LEVEL = re.compile(r"[abc][12]\+?", re.IGNORECASE)  # "B2" says how well, not what
# Technical names ESCO knows, found wherever they are written, with their capitals: the model often
# marks a whole French phrase ("écrire des requêtes SQL") that links to nothing.
TECHNICAL_NAMES = re.compile(
    r"(?<![\w+#])(?:SQL|NoSQL|Python|JavaScript|TypeScript|Java|PHP|C\+\+|C#|HTML|CSS|MATLAB|Scala)(?![\w+#])"
)


@dataclass(frozen=True)
class Skill:
    mention: str  # the words found in the text
    key: str | None  # the reference skill, None when unrecognised
    title: str
    score: float  # 1.0 for an exact name, else the closeness of meaning
    title_fr: str | None = None  # the French name of a reference skill, when it has one

    @property
    def identity(self) -> str:
        """What makes two skills the same one."""
        return self.key or self.mention.casefold()


def split_units(text: str) -> list[str]:
    units = []
    for piece in UNIT_BREAKS.split(text):
        words = piece.split()
        for first in range(0, len(words), MAX_WORDS):
            units.append(" ".join(words[first : first + MAX_WORDS]))
    return units


def split_list(text: str) -> list[str]:
    """The items of a "Skills" section: "Tools: Python, SQL" gives "Python" and "SQL"."""
    items = []
    for line in text.split("\n"):
        label, colon, content = line.partition(":")
        if colon and len(label.split()) <= 4:
            line = content
        for item in re.split(r"[,;•|]", line):
            item = item.strip(" .-–—\t")
            if item and len(item.split()) <= MAX_LIST_ITEM_WORDS:
                items.append(item)
    return items


def _normalise(name: str) -> str:
    return " ".join(name.casefold().split()).strip(EDGES)


def _titles(entry: dict) -> list[str]:
    """The skill's title in each language, with and without its "(computer programming)"."""
    titles = [title for title in (entry["title"], entry.get("title_fr")) if title]
    return titles + [re.sub(r"\s*\([^)]*\)", "", title) for title in titles]


def esco_entries(path) -> list[dict]:
    """The skills of the ESCO file, each with every name it goes by in English and French."""
    entries = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        labels, other = row["labels"], row.get("alt") or {}
        main = [labels[language] for language in ("en", "fr") if labels.get(language)]
        names = main + [re.sub(r"\s*\([^)]*\)", "", name) for name in main]
        names += [*other.get("en", []), *other.get("fr", [])]
        entries.append(
            {
                "key": row["uri"],
                "title": labels.get("en") or row["title"],
                "title_fr": labels.get("fr"),
                "names": list(dict.fromkeys(n.strip() for n in names if len(n.strip()) > 1)),
            }
        )
    return entries


class SkillIndex:
    """Every name of every reference skill, with its vector."""

    PART = 4096  # names compared at once: the memory of a search is (queries x PART) scores

    def __init__(self, entries: list[dict], vectors: np.ndarray):
        self.entries = entries
        self.owners = np.array(
            [position for position, entry in enumerate(entries) for _ in entry["names"]]
        )
        # Kept as given: a loaded index stays in half precision and is read from the disk.
        self.vectors = vectors
        # A skill's own title wins over another skill that lists the same word as a synonym.
        self.exact: dict[str, int] = {}
        for names_of in (_titles, lambda entry: entry["names"]):
            for position, entry in enumerate(entries):
                for name in names_of(entry):
                    self.exact.setdefault(_normalise(name), position)

    @classmethod
    def build(cls, entries: list[dict], embed: Callable) -> "SkillIndex":
        return cls(entries, embed([name for entry in entries for name in entry["names"]]))

    def save(self, folder) -> None:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        np.save(folder / "vectors.npy", self.vectors.astype(np.float16))  # half the size
        (folder / "skills.json").write_text(
            json.dumps(self.entries, ensure_ascii=False), encoding="utf-8"
        )

    @classmethod
    def load(cls, folder) -> "SkillIndex":
        folder = Path(folder)
        entries = json.loads((folder / "skills.json").read_text(encoding="utf-8"))
        return cls(entries, np.load(folder / "vectors.npy", mmap_mode="r"))

    def nearest(self, queries: np.ndarray) -> list[tuple[int, float]]:
        """For each query vector, the closest skill and how close it is.

        The names are compared part by part, keeping only the best score so far: the table of every
        score (queries x 120,000 names, hundreds of MB for a long CV) never exists.
        """
        queries = queries.astype(np.float32)
        rows = np.arange(len(queries))
        best_score = np.full(len(queries), -np.inf, dtype=np.float32)
        best_name = np.zeros(len(queries), dtype=np.int64)
        for first in range(0, len(self.vectors), self.PART):
            scores = queries @ self.vectors[first : first + self.PART].astype(np.float32).T
            local = scores.argmax(axis=1)
            top = scores[rows, local]
            better = top > best_score  # strictly: on a tie the first name wins, as argmax does
            best_score[better] = top[better]
            best_name[better] = first + local[better]
        return [(int(self.owners[n]), float(best_score[row])) for row, n in enumerate(best_name)]


class SkillLinker:
    def __init__(self, index: SkillIndex, embed: Callable, threshold: float):
        self.index = index
        self.embed = embed
        self.threshold = threshold

    def link(self, mentions: list[str]) -> list[Skill]:
        skills: list[Skill | None] = [self._exact(mention) for mention in mentions]
        unknown = [position for position, skill in enumerate(skills) if skill is None]
        if unknown:
            queries = self.embed([mentions[position] for position in unknown])
            for position, (entry, score) in zip(unknown, self.index.nearest(queries)):
                mention = mentions[position]
                if score >= self.threshold:
                    skills[position] = self._skill(mention, entry, score)
                else:
                    skills[position] = Skill(mention, None, mention, score)
        return skills

    def _exact(self, mention: str) -> Skill | None:
        if tool := tool_named(mention):
            return Skill(mention, tool_key(tool), tool, 1.0)
        entry = self.index.exact.get(_normalise(mention))
        return None if entry is None else self._skill(mention, entry, 1.0)

    def _skill(self, mention: str, entry: int, score: float) -> Skill:
        found = self.index.entries[entry]
        return Skill(mention, found["key"], found["title"], score, found.get("title_fr"))


class SkillFinder:
    def __init__(self, tagger: Callable, linker: SkillLinker):
        self.tagger = tagger  # lists of words in, skill spans out
        self.linker = linker

    def find(self, text: str, listed: str = "") -> list[Skill]:
        """The skills of `text`, plus every item of `listed` (a skills section), each once."""
        units = split_units(text)
        mentions = self._tagged(units)
        mentions += [tool for unit in units for tool in find_tools(unit)]
        mentions += [name for unit in units for name in TECHNICAL_NAMES.findall(unit)]
        mentions += split_list(listed)
        mentions = [mention for mention in mentions if not LANGUAGE_LEVEL.fullmatch(mention)]
        found: dict[str, Skill] = {}
        for skill in self.linker.link(mentions) if mentions else []:
            found.setdefault(skill.identity, skill)
        return list(found.values())

    def _tagged(self, units: list[str]) -> list[str]:
        words = [list(WORD.finditer(unit)) for unit in units]
        if not units:
            return []
        spans = self.tagger([[match[0] for match in unit_words] for unit_words in words])
        mentions = []
        for unit, unit_words, unit_spans in zip(units, words, spans):
            for start, end in unit_spans:
                mention = unit[unit_words[start].start() : unit_words[end - 1].end()].strip(EDGES)
                if len(mention) > 1:
                    mentions.append(mention)
        return mentions
