"""Chooses the skills a quiz asks about: those the ad wants and the CV shows, the most
important first.

A skill is asked only if it is a known one (ESCO or a tool) that a multiple-choice question can
test: personal qualities and languages are left out. What the model receives about a skill is the
reference's own text, never the words of the ad or of the CV.
"""

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from core.matching import Profile, shows
from core.sections import split_sections
from core.tools import DESCRIPTIONS, tool_key

ESCO_FILE = Path(__file__).resolve().parents[2] / "data" / "raw" / "esco" / "skills.jsonl"
# The same skills with only what a quiz reads (a third of the size): what the deployed server uses,
# since the raw ESCO file is data, not part of the application. Made by training/build_catalog.py.
CATALOG_FILE = Path(__file__).resolve().parents[2] / "models" / "skill-index" / "catalog.jsonl"
# ESCO's groups of languages and of qualities ("work in teams", "attend to detail").
UNTESTABLE_SCHEMES = ("skill-language-groups", "skill-transversal-groups")
MAX_SKILLS = 4  # three questions each: twelve questions, about twelve minutes


@dataclass(frozen=True)
class Details:
    """What the reference says about a skill, in English and French."""

    key: str
    category: str  # "knowledge", "skill" or "tool"
    title: str
    title_fr: str
    description: str
    description_fr: str


class SkillCatalog:
    def __init__(self, rows: Iterable[dict]):
        self.entries: dict[str, Details] = {}
        for row in rows:
            if any(s.endswith(UNTESTABLE_SCHEMES) for s in row.get("schemes") or []):
                continue
            title, description = row["labels"].get("en"), row.get("desc") or {}
            if not title or not description.get("en"):
                continue
            self.entries[row["uri"]] = Details(
                row["uri"],
                "knowledge" if row.get("skillType") == "knowledge" else "skill",
                title,
                row["labels"].get("fr") or title,
                description["en"],
                description.get("fr") or description["en"],
            )
        for tool, (description, description_fr) in DESCRIPTIONS.items():
            key = tool_key(tool)
            self.entries[key] = Details(key, "tool", tool, tool, description, description_fr)

    @classmethod
    def load(cls, path: Path | None = None) -> "SkillCatalog":
        """The slim file of the models when it exists, else the ESCO file of the data."""
        path = path or (CATALOG_FILE if CATALOG_FILE.exists() else ESCO_FILE)
        lines = Path(path).read_text(encoding="utf-8").splitlines()
        return cls(json.loads(line) for line in lines)

    def details(self, key: str | None) -> Details | None:
        """None when the skill cannot be asked about."""
        return self.entries.get(key) if key else None


def write_catalog(source: Path, target: Path) -> int:
    """Writes, from the ESCO file, the skills a quiz can ask about with what it reads of them.
    Returns how many. `SkillCatalog.load(target)` then gives what loading `source` gives."""
    rows = []
    for line in Path(source).read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        labels, description = row.get("labels") or {}, row.get("desc") or {}
        if any(s.endswith(UNTESTABLE_SCHEMES) for s in row.get("schemes") or []):
            continue
        if not labels.get("en") or not description.get("en"):
            continue
        rows.append({
            "uri": row["uri"],
            "skillType": row.get("skillType"),
            "labels": {"en": labels["en"], "fr": labels.get("fr")},
            "desc": {"en": description["en"], "fr": description.get("fr")},
        })
    Path(target).write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    return len(rows)


def _count(words: set[str], text: str) -> int:
    """How many times any of these words is written in the text."""
    return sum(
        len(re.findall(rf"(?<!\w){re.escape(word)}(?!\w)", text, re.IGNORECASE))
        for word in {word.casefold() for word in words}
    )


def choose_skills(
    cv: Profile, offer: Profile, catalog: SkillCatalog, limit: int = MAX_SKILLS
) -> list[Details]:
    """The skills the ad asks for and the CV shows, the most important first.

    In order: required before welcome; knowledge and tools before abilities, which choices test
    badly; used in an experience or a project before only listed; then the more often the ad, and
    the CV, name it.
    """
    sections = split_sections(cv.text)
    worked = f"{sections.get('experience', '')}\n{sections.get('projects', '')}"
    own = {skill.identity: skill.mention for skill in cv.skills}
    ranked: list[tuple[tuple, Details]] = []
    seen = set()
    for welcome, asked in enumerate((offer.skills, offer.optional)):
        for position, skill in enumerate(asked):
            details = catalog.details(skill.key)
            if details is None or details.key in seen or not shows(cv, skill):
                continue
            seen.add(details.key)
            words = {skill.mention, own.get(skill.identity, skill.mention)}
            rank = (
                welcome,
                details.category == "skill",
                not _count(words, worked),
                -_count(words, offer.text),
                -_count(words, cv.text),
                position,
            )
            ranked.append((rank, details))
    return [details for _, details in sorted(ranked, key=lambda item: item[0])[:limit]]
