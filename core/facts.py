"""Facts read from a CV or a job ad with patterns: years, degree, languages, driving licence."""

import re

DATE_RANGE = re.compile(
    r"((?:19|20)\d{2})\s*(?:[-\u2010\u2012-\u2014\u2212]|\b(?:to|till|until|à|au)\b)\s*"
    r"(?:[^\W\d]{3,12}\.?\s+|\d{1,2}/)?"
    r"((?:19|20)\d{2}|present|présent|aujourd'hui|current|now|ce jour|actuel)",
    re.IGNORECASE,
)

_NUMBER = r"(\d{1,2})\s*\+?\s*(?:(?:-|–|à|to)\s*\d{1,2}\s*\+?\s*)?"  # "3", "5+", "3-5"
_YEARS = r"(?:years?|yrs?|ans?|années?)\b"
_EXPERIENCE = r"(?:experience|expérience)"
YEARS_OF_EXPERIENCE = [
    re.compile(_NUMBER + _YEARS + r"[^.\n]{0,40}?" + _EXPERIENCE, re.IGNORECASE),
    re.compile(_EXPERIENCE + r"[^.\n]{0,40}?\b" + _NUMBER + _YEARS, re.IGNORECASE),
]

# 1 secondary school, 2 two years after it, 3 bachelor, 4 master or engineer, 5 doctorate
DEGREES = {
    5: r"\bph\.?\s?d\b|\bdoctorate?\b|\bdoctorat\b",
    4: r"\bmaster(?:'s|’s)?\s+(?:degree|of|in|en)\b|\bmaster(?:'s|’s)\b|\bm\.?sc\b|\bmba\b|"
    r"\bm\.s\.(?!\w)|\bbac\s*\+\s*5\b|\bdipl[oô]me d['’]ing[ée]nieur|\bengineering degree\b|"
    r"\b[ée]cole d['’]ing[ée]nieurs?\b",
    3: r"\bbachelor(?:'s|’s)?\b|\bb\.?sc\b|\bb\.s\.(?!\w)|\bb\.a\.(?!\w)|\bbac\s*\+\s*[34]\b|"
    r"\blicence\b(?!\s+de\s+conduire)|\bundergraduate degree\b",
    2: r"\bassociate(?:'s)? degree\b|\bbts\b|\bdut\b|\bbac\s*\+\s*2\b",
    1: r"\bhigh school\b|\bbaccalauréat\b",
}

LANGUAGES = {
    "english": r"english|anglais",
    "french": r"french|français|francais",
    "german": r"german|allemand",
    "spanish": r"spanish|espagnol",
    "italian": r"italian|italien",
    "arabic": r"arabic|arabe",
    "chinese": r"chinese|mandarin|chinois",
    "portuguese": r"portuguese|portugais",
    "dutch": r"dutch|néerlandais",
}

DRIVING_LICENCE = re.compile(
    r"\bpermis\s+(?:de\s+conduire|b\b)|\bdriv(?:er['’]?s?|ing)\s+licen[cs]e\b", re.IGNORECASE
)


def years_asked(text: str) -> int | None:
    """The years of experience a text mentions; the largest when it mentions several."""
    found = [int(m[1]) for pattern in YEARS_OF_EXPERIENCE for m in pattern.finditer(text)]
    return max(found, default=None)


def years_worked(text: str, this_year: int, dated: str | None = None) -> int | None:
    """The total the CV states, else the years covered by the date ranges of `dated`."""
    if (stated := years_asked(text)) is not None:
        return stated
    periods = []
    for start, end in DATE_RANGE.findall(dated or text):
        periods.append((int(start), int(end) if end.isdigit() else this_year))
    total, covered_until = 0, 0
    for start, end in sorted(periods):  # overlapping jobs count once
        if end > covered_until:
            total += end - max(start, covered_until)
            covered_until = end
    return total if periods else None


def _degrees(text: str) -> list[int]:
    return [level for level, words in DEGREES.items() if re.search(words, text, re.IGNORECASE)]


def degree_held(text: str) -> int | None:
    return max(_degrees(text), default=None)


def degree_asked(text: str) -> int | None:
    """An ad that names several degrees accepts the lowest."""
    return min(_degrees(text), default=None)


def languages_named(text: str) -> set[str]:
    return {
        language
        for language, words in LANGUAGES.items()
        if re.search(rf"\b(?:{words})e?\b", text, re.IGNORECASE)
    }


def mentions_driving_licence(text: str) -> bool:
    return bool(DRIVING_LICENCE.search(text))
