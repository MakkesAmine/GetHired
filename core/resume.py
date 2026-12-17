"""A CV written in the app: its structure, checked strictly, and the one rendering it has.

`blocks_of` turns it into the lines of the document. The score, the PDF and the Word file are all
made from these same lines, so what is scored is what is downloaded. The headings are those the CV
reader knows (core/sections.py): an exported file reads back into the same sections.

The contact details are not part of it: they come from the account and are added at the top.
"""

import math
import re
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from core.cv_score import CvReport, score_cv
from core.documents import Header
from core.reading import Document
from core.rewrite import problems_of

_CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


def _one_line(value: str) -> str:
    return " ".join(_CONTROL.sub("", value).split())


def _field(length: int):
    return Annotated[str, AfterValidator(_one_line), Field(max_length=length)]


Short, Note, Line = _field(200), _field(1200), _field(400)
MAX_CHARACTERS = 30_000  # a full two-page CV holds about 8 000


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Entry(_Part):
    """A job, a degree or a project."""

    title: Short = ""
    organisation: Short = ""
    city: _field(120) = ""
    start: _field(20) = ""
    end: _field(20) = ""
    lines: list[Line] = Field(default_factory=list, max_length=12)


class SkillGroup(_Part):
    name: _field(60) = ""
    items: list[_field(60)] = Field(default_factory=list, max_length=30)


class Language(_Part):
    name: _field(60) = ""
    level: _field(40) = ""


class Resume(_Part):
    headline: Short = ""
    summary: Note = ""
    experiences: list[Entry] = Field(default_factory=list, max_length=15)
    education: list[Entry] = Field(default_factory=list, max_length=10)
    projects: list[Entry] = Field(default_factory=list, max_length=10)
    skills: list[SkillGroup] = Field(default_factory=list, max_length=8)
    languages: list[Language] = Field(default_factory=list, max_length=10)
    certifications: list[Short] = Field(default_factory=list, max_length=15)
    interests: _field(300) = ""
    first: Literal["experiences", "education"] = "experiences"  # which of the two comes first

    @model_validator(mode="after")
    def _not_huge(self):
        if len(str(self.model_dump())) > MAX_CHARACTERS:
            raise ValueError(f"this CV is too long: at most about {MAX_CHARACTERS} characters")
        return self


PAPERS = {"fr": "a4", "uk": "a4", "ca": "us-letter"}  # Canada writes on Letter paper, as the US
ORDER = ("summary", "experiences", "education", "projects", "skills", "languages", "certifications", "interests")
HEADINGS = {
    "fr": {"summary": "Profil", "experiences": "Expérience professionnelle", "education": "Formation",
           "projects": "Projets", "skills": "Compétences", "languages": "Langues",
           "certifications": "Certifications", "interests": "Centres d'intérêt"},
    "en": {"summary": "Profile", "experiences": "Experience", "education": "Education", "projects": "Projects",
           "skills": "Skills", "languages": "Languages", "certifications": "Certifications", "interests": "Interests"},
}


def entry_title(entry: Entry) -> str:
    title = " — ".join(part for part in (entry.title, entry.organisation) if part)
    if entry.city:
        title = f"{title}, {entry.city}" if title else entry.city
    dates = " - ".join(part for part in (entry.start, entry.end) if part)
    return f"{title} ({dates})" if dates and title else title or dates


def _section(name: str, resume: Resume) -> list[tuple[str, str]]:
    if name in ("experiences", "education", "projects"):
        found = []
        for entry in getattr(resume, name):
            if heading := entry_title(entry):
                found.append(("entry", heading))
            found += [("bullet", line) for line in entry.lines if line]
        return found
    if name == "skills":
        return [("text", f"{g.name}: {', '.join(filter(None, g.items))}" if g.name else ", ".join(filter(None, g.items)))
                for g in resume.skills if any(g.items)]
    if name == "languages":
        said = [f"{item.name} ({item.level})" if item.level else item.name for item in resume.languages if item.name]
        return [("text", ", ".join(said))] if said else []
    if name == "certifications":
        return [("bullet", item) for item in resume.certifications if item]
    value = getattr(resume, name)
    return [("text", value)] if value else []


def order_of(resume: Resume) -> tuple[str, ...]:
    if resume.first == "experiences":
        return ORDER
    rest = [name for name in ORDER if name not in ("experiences", "education")]
    return (rest[0], "education", "experiences", *rest[1:])


def blocks_of(resume: Resume, header: Header, language: str,
              order: tuple[str, ...] | None = None) -> list[tuple[str, str]]:
    """(kind, text) of each line: "name", "headline", "contacts", "heading", "entry", "bullet" or "text"."""
    blocks: list[tuple[str, str]] = []
    if header.name:
        blocks.append(("name", _one_line(header.name)))
    if resume.headline:
        blocks.append(("headline", resume.headline))
    if header.contacts():
        blocks.append(("contacts", " · ".join(_one_line(item) for item in header.contacts())))
    for name in order or order_of(resume):
        if content := _section(name, resume):
            blocks.append(("heading", HEADINGS[language][name]))
            blocks += content
    return blocks


def text_of(blocks: list[tuple[str, str]]) -> str:
    return "\n".join(f"• {text}" if kind == "bullet" else text for kind, text in blocks)


def score_resume(resume: Resume, header: Header, language: str, find_skills) -> CvReport:
    """The grid of the CV score, on the lines the files will hold."""
    text = text_of(blocks_of(resume, header, language))
    pages = max(1, math.ceil(len(text.split()) / 450))
    return score_cv(Document(text, pages, [], scanned=False), find_skills)


@dataclass(frozen=True)
class LineCheck:
    text: str
    problems: list[str]  # "no_action_verb", "no_figure", "too_long"


def line_checks(resume: Resume) -> list[LineCheck]:
    """The work and project lines, each with what the grid finds weak in it."""
    return [LineCheck(line, problems_of(line))
            for entry in [*resume.experiences, *resume.projects] for line in entry.lines if line]
