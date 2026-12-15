"""Compares a CV with a job ad through a few signals, each between 0 and 1, or none when the ad
does not ask.

The score says how well the CV answers the text of the ad, not the chances of being hired.
"""

import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

import numpy as np

from core.extraction import Skill
from core.facts import degree_held, languages_named, mentions_driving_licence, years_worked
from core.sections import split_sections

WINDOW_WORDS = 60  # notebook 11: windows of 60 words beat sentences and whole documents

# The written rules that give the application's score, fixed before any model saw the labels;
# notebook 14 compares a trained model with them. They add up to 0.85: the plan also gave 0.10
# to a reranker and 0.05 to the sector, two signals that were dropped, so each weight counts
# for its share of what is asked.
HAND_WEIGHTS = {
    "required_skills": 0.35,
    "optional_skills": 0.10,
    "meaning": 0.20,
    "experience": 0.10,
    "degree": 0.05,
    "languages": 0.05,
}
# With our embeddings, 90 % of CV-ad pairs have a closeness between these two values (measured
# without looking at any label). For the hand-set score, this range is stretched to 0..1.
MEANING_RANGE = (0.33, 0.55)


@dataclass
class Profile:
    """What was read in a CV, or what an ad asks for."""

    skills: list[Skill]  # for an ad: the required ones
    optional: list[Skill]  # for an ad: the welcome ones
    years: int | None
    degree: int | None
    languages: set[str]
    driving: bool
    vectors: np.ndarray  # one per window of text
    text: str


def windows(text: str) -> list[str]:
    words = text.split()
    cut = [" ".join(words[i : i + WINDOW_WORDS]) for i in range(0, len(words), WINDOW_WORDS)]
    return cut or [""]


def read_cv(text: str, finder, embed: Callable, this_year: int | None = None) -> Profile:
    sections = split_sections(text)
    return Profile(
        skills=finder.find(text, listed=sections.get("skills", "")),
        optional=[],
        years=years_worked(text, this_year or date.today().year, dated=sections.get("experience")),
        degree=degree_held(sections.get("education") or text),
        languages=languages_named(text),
        driving=mentions_driving_licence(text),
        vectors=embed(windows(text)),
        text=text,
    )


def shows(cv: Profile, skill: Skill) -> bool:
    """The same skill was extracted, or the ad's very words are in the CV."""
    if any(own.identity == skill.identity for own in cv.skills):
        return True
    return bool(re.search(rf"(?<!\w){re.escape(skill.mention)}(?!\w)", cv.text, re.IGNORECASE))


def _asked(skills: list[Skill]) -> list[Skill]:
    """Only known skills can be ticked off. Most other phrases the model marks in an ad are
    fragments of sentences; the "meaning" signal covers them."""
    return [skill for skill in skills if skill.key]


def missing_skills(cv: Profile, offer: Profile) -> tuple[list[str], list[str]]:
    """The titles of the (required, welcome) skills the CV does not show."""
    return (
        [skill.title for skill in _asked(offer.skills) if not shows(cv, skill)],
        [skill.title for skill in _asked(offer.optional) if not shows(cv, skill)],
    )


def signals(cv: Profile, offer: Profile) -> dict[str, float]:
    """A signal the ad does not ask about has no value (NaN).

    It must not be 1: "nothing asked" would look like "everything shown", and a model trained on
    both under one number learns that showing everything is worth nothing.
    """
    required, welcome = missing_skills(cv, offer)

    def covered(missing, skills):
        asked = _asked(skills)
        return 1.0 - len(missing) / len(asked) if asked else math.nan

    needed = len(offer.languages) + offer.driving
    met = len(offer.languages & cv.languages) + (offer.driving and cv.driving)
    # For each part of the ad, the closest part of the CV.
    closeness = float((offer.vectors @ cv.vectors.T).max(axis=1).mean())
    return {
        "required_skills": covered(required, offer.skills),
        "optional_skills": covered(welcome, offer.optional),
        "meaning": closeness,
        "experience": min(1.0, (cv.years or 0) / offer.years) if offer.years else math.nan,
        "degree": min(1.0, (cv.degree or 0) / offer.degree) if offer.degree else math.nan,
        "languages": met / needed if needed else math.nan,
    }


def _shared_out(exact: list[float], total: int) -> list[int]:
    """Whole numbers close to `exact` that add up to `total`: the largest fractions round up."""
    whole = [int(value) for value in exact]
    by_fraction = sorted(range(len(exact)), key=lambda i: whole[i] - exact[i])
    for i in by_fraction[: total - sum(whole)]:
        whole[i] += 1
    return whole


def hand_points(found: dict[str, float]) -> dict[str, tuple[int, int]]:
    """For each signal the ad asks about: (points earned, points it is worth).

    The worths follow HAND_WEIGHTS and add up to 100; the points add up to the score.
    """
    low, high = MEANING_RANGE
    scaled = {**found, "meaning": float(np.clip((found["meaning"] - low) / (high - low), 0, 1))}
    asked = [name for name in HAND_WEIGHTS if not math.isnan(scaled.get(name, math.nan))]
    total = sum(HAND_WEIGHTS[name] for name in asked)
    worths = _shared_out([100 * HAND_WEIGHTS[name] / total for name in asked], 100)
    exact = [worth * scaled[name] for name, worth in zip(asked, worths)]
    return dict(zip(asked, zip(_shared_out(exact, round(sum(exact))), worths)))


def hand_score(found: dict[str, float]) -> int:
    """The score by the written rules, out of 100: the points of what the ad asks."""
    return sum(earned for earned, _ in hand_points(found).values())
