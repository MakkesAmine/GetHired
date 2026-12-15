"""The match of a CV and an ad as data: one line per signal, with the points it earns.

The command line prints it and the API sends it. The score comes from the written rules; the
rank of the trained model is only a reference beside it.
"""

from dataclasses import dataclass

from core.matching import (
    MEANING_RANGE,
    Profile,
    hand_points,
    hand_score,
    missing_skills,
    signals,
)
from core.messages import REPORT


@dataclass(frozen=True)
class SignalLine:
    name: str  # "required_skills", "meaning", "experience"...
    label: str
    earned: int | None  # None when the ad does not ask: the signal earns and costs nothing
    worth: int | None
    detail: str
    missing: tuple[str, ...]  # titles of the skills the CV does not show


@dataclass(frozen=True)
class MatchDetails:
    score: int
    model_rank: float | None  # a rank among pairs, not a mark: another unit
    note: str
    lines: list[SignalLine]


def match_details(cv: Profile, offer: Profile, model, language: str) -> MatchDetails:
    text = REPORT[language]
    found = signals(cv, offer)
    points = hand_points(found)
    missing = dict(zip(("required_skills", "optional_skills"), missing_skills(cv, offer)))
    asked = {
        "required_skills": [skill for skill in offer.skills if skill.key],
        "optional_skills": [skill for skill in offer.optional if skill.key],
    }

    def describe(name: str) -> str:
        if name in asked:
            total = len(asked[name])
            if not total:
                return text["not_asked"]
            return text["of"].format(found=total - len(missing[name]), asked=total)
        if name == "meaning":
            low, high = MEANING_RANGE
            level = min(2, max(0, int(3 * (found[name] - low) / (high - low))))
            return text["levels"][level]
        if name == "experience":
            if not offer.years:
                return text["not_asked"]
            return text["years"].format(have=cv.years or 0, asked=offer.years)
        if name == "degree" and not offer.degree:
            return text["not_asked"]
        if name == "languages" and not (offer.languages or offer.driving):
            return text["not_asked"]
        return text["enough"] if found[name] >= 1 else text["not_enough"]

    lines = [
        SignalLine(
            name=name,
            label=text[name],
            earned=points[name][0] if name in points else None,
            worth=points[name][1] if name in points else None,
            detail=describe(name),
            missing=tuple(missing.get(name, ())),
        )
        for name in found
    ]
    return MatchDetails(
        score=hand_score(found),
        model_rank=model.score(found) if model else None,
        note=text["meaning_note"],
        lines=lines,
    )
