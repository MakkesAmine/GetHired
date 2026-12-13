"""What a job ad asks for: required skills, welcome ones, years, degree, languages."""

import re
from collections.abc import Callable

from core.extraction import UNIT_BREAKS
from core.facts import degree_asked, languages_named, mentions_driving_licence, years_asked
from core.matching import Profile, windows

WELCOME = re.compile(
    r"souhait|appréci|\bun plus\b|\batout|idéalement|\bbonus\b|nice[- ]to[- ]have|preferred|"
    r"\ba plus\b|desirable|desired|optional|advantage",
    re.IGNORECASE,
)
LONG_SENTENCE_WORDS = 25
HEADING = re.compile(
    r"skills|compétences|requis|required|requirements|profil|mission|responsib|qualification|"
    r"nice[- ]to[- ]have|souhait|atouts?|preferred|bonus|must[- ]have|about|avantages|benefits",
    re.IGNORECASE,
)


def split_requirements(text: str) -> tuple[str, str]:
    """(what is required, what is welcome).

    A line is welcome rather than required when it says so ("a plus", "souhaité") or when it sits
    under a heading that says so.
    """
    required: list[str] = []
    welcome: list[str] = []
    welcome_block = False
    for piece in UNIT_BREAKS.split(text):
        line = piece.strip()
        if not line:
            continue
        if len(line.split()) <= 5 and not line.endswith(".") and HEADING.search(line):
            welcome_block = bool(WELCOME.search(line))
        if welcome_block:
            welcome.append(line)
        elif len(line.split()) <= LONG_SENTENCE_WORDS:
            (welcome if WELCOME.search(line) else required).append(line)
        else:  # ads pasted as one block: only the part of the sentence that says so
            for clause in line.split(","):
                (welcome if WELCOME.search(clause) else required).append(clause.strip())
    return "\n".join(required), "\n".join(welcome)


def read_offer(text: str, finder, embed: Callable) -> Profile:
    required, welcome = split_requirements(text)
    skills = finder.find(required)
    asked = {skill.identity for skill in skills}
    return Profile(
        skills=skills,
        optional=[skill for skill in finder.find(welcome) if skill.identity not in asked],
        years=years_asked(text),
        degree=degree_asked(text),
        languages=languages_named(text),
        driving=mentions_driving_licence(text),
        vectors=embed(windows(text)),
        text=text,
    )
