"""Says whether a sentence written by a model states only what its source states.

A rewritten CV line may say things better; it may not say more. Everything here is a written rule,
so each refusal can be explained: a figure, a skill, a name, a responsibility or a stronger word
that the source does not give. A figure is checked against the line it comes from, not the whole
CV: taken from another job, it is as false as an invented one.

What the rules cannot see is a change of meaning with the same words; the person still reads each
sentence before using it.
"""

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

PLACEHOLDER = re.compile(r"\[[^\]]*\]")  # "[chiffre ?]": a hole for the person to fill


@dataclass(frozen=True)
class Reason:
    kind: str  # "number", "skill", "name", "responsibility", "exaggeration" or "creation"
    found: str  # the words concerned
    refused: bool  # an invention, not only something to confirm


@dataclass(frozen=True)
class Verdict:
    reasons: list[Reason]

    @property
    def status(self) -> str:
        if any(reason.refused for reason in self.reasons):
            return "refused"
        return "to_check" if self.reasons else "verified"


@dataclass(frozen=True)
class CvFacts:
    """What the whole CV says, read once for all its lines."""

    text: str
    folded: str
    skills: frozenset[str]


def fold(text: str) -> str:
    """Lower case and no accents: "Équipe" and "equipe" are the same word."""
    decomposed = unicodedata.normalize("NFD", text.casefold().replace("’", "'"))
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def facts_of(cv_text: str, find_skills: Callable) -> CvFacts:
    return CvFacts(cv_text, fold(cv_text), frozenset(skill.identity for skill in find_skills(cv_text)))


# Figures ------------------------------------------------------------------

_WORDS = {  # "one", "un" and "une" are left out: they are articles far more often than figures
    "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "fifty": 50,
    "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "sept": 7, "huit": 8, "neuf": 9, "dix": 10,
    "onze": 11, "douze": 12, "quinze": 15, "vingt": 20, "trente": 30, "cinquante": 50,
}  # fmt: skip
_NUMBER_WORD = re.compile(r"(?<![\w-])(" + "|".join(_WORDS) + r")(?![\w-])", re.IGNORECASE)
_SAID_OTHERWISE = [
    (re.compile(r"\b(?:per ?cent|pour ?cent)\b", re.IGNORECASE), "%"),
    (re.compile(r"\b(?:doubl(?:ed|ing|é|ée|és|ées))\b", re.IGNORECASE), " 2 fois "),
    (re.compile(r"\b(?:tripl(?:ed|ing|é|ée|és|ées))\b", re.IGNORECASE), " 3 fois "),
    (re.compile(r"\b(?:halved|halving|half|la moitié)\b", re.IGNORECASE), " 50 % "),
]
_VAGUE = {  # a size given without a figure
    "tens": r"dizaines|dozens",
    "hundreds": r"centaines|hundreds",
    "thousands": r"milliers|thousands",
    "millions": r"des millions|millions of",
}
_GROUPED = re.compile(r"(?<![\d.,])(\d{1,3})((?:[ ,.]\d{3})+)(?!\d)")  # "3 000", "12,000"
_SCALE = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?) ?(k|K|M|mille|thousand|millions?|cents?|hundred)\b")
_FACTORS = {"k": 1e3, "mille": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "millions": 1e6,
            "cent": 1e2, "cents": 1e2, "hundred": 1e2}  # fmt: skip
_CURRENCY_FIRST = re.compile(r"([€$£]) ?(\d+(?:\.\d+)?)")  # "$10" is read as "10 $"
# A digit right after a letter is part of a name ("S3", "OAuth2"), not a figure.
_FIGURE = re.compile(r"(?<![^\W\d_])(?<![\d.])(\d+(?:\.\d+)?)(?![\d.]*\d) ?(%|[€$£]|[^\W\d_]+)?")
_UNITS = {
    "%": "%", "x": "times", "fois": "times", "times": "times",
    "an": "year", "ans": "year", "année": "year", "années": "year", "year": "year", "years": "year",
    "mois": "month", "month": "month", "months": "month",
    "semaine": "week", "semaines": "week", "week": "week", "weeks": "week",
    "jour": "day", "jours": "day", "day": "day", "days": "day",
    "h": "hour", "heure": "hour", "heures": "hour", "hour": "hour", "hours": "hour",
    "min": "minute", "minute": "minute", "minutes": "minute",
    "s": "second", "seconde": "second", "secondes": "second", "second": "second", "seconds": "second",
    "ms": "ms",
    "€": "euro", "euro": "euro", "euros": "euro", "$": "dollar", "dollar": "dollar",
    "dollars": "dollar", "£": "pound", "dt": "dinar", "tnd": "dinar", "dinars": "dinar",
}  # fmt: skip
_CLAIM_UNITS = {"%", "times"}  # adding one to a plain number states a new result


def _written_out(text: str) -> str:
    """The same text with its figures written one way."""
    text = re.sub(r"[   ]", " ", PLACEHOLDER.sub(" ", text))
    for pattern, replacement in _SAID_OTHERWISE:
        text = pattern.sub(replacement, text)
    text = _NUMBER_WORD.sub(lambda match: str(_WORDS[match[1].casefold()]), text)
    text = _GROUPED.sub(lambda match: match[1] + re.sub(r"\D", "", match[2]), text)
    text = re.sub(r"(?<=\d),(?=\d)", ".", text)
    text = _SCALE.sub(
        lambda match: f"{float(match[1]) * _FACTORS[match[2].casefold()]:.10g}", text
    )
    return _CURRENCY_FIRST.sub(r"\2 \1", text)


def figures_of(text: str) -> dict[tuple[float, str], str]:
    """Each (value, unit) of the text, with the words that say it."""
    return {
        (float(match[1]), _UNITS.get((match[2] or "").casefold(), "")): match[0].strip()
        for match in _FIGURE.finditer(_written_out(text))
    }


def _vague(text: str) -> dict[str, str]:
    return {
        size: match[0]
        for size, words in _VAGUE.items()
        if (match := re.search(rf"(?<!\d )\b(?:{words})\b", text, re.IGNORECASE))
    }


def _number_reasons(written: str, source: str) -> list[Reason]:
    given = figures_of(source)
    reasons = []
    for (value, unit), words in figures_of(written).items():
        if (value, unit) in given:
            continue
        units = {other for amount, other in given if amount == value}
        # The same value with another unit is another fact, unless one of the two has none.
        refused = not units or unit in _CLAIM_UNITS or bool(unit and "" not in units)
        reasons.append(Reason("number", words, refused))
    sizes = _vague(source)
    reasons += [Reason("number", words, True) for size, words in _vague(written).items() if size not in sizes]
    return reasons


# Skills -------------------------------------------------------------------


def _says(text: str, words: str) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(words)}(?!\w)", text, re.IGNORECASE))


def _given(written: str, source: str, mention: str) -> bool:
    """The words of a mention are all in the source, apart from the verb that opens the sentence:
    the extractor only cut the same thing differently ("le schéma du réseau")."""
    opening = fold((written.split() or [""])[0])
    words = [word for word in _TOKEN.findall(mention) if len(word) >= 4 and fold(word) != opening]
    origin = fold(source)
    return bool(words) and all(holds(origin, word) for word in words)


def _skill_reasons(skills: list, written: str, source: str, cv: CvFacts, find_skills: Callable) -> list[Reason]:
    of_source = {skill.identity for skill in find_skills(source)}
    reasons = []
    for skill in skills:
        if skill.identity in of_source or _says(source, skill.mention):
            continue
        if skill.score < 1.0 and _given(written, source, skill.mention):
            continue
        elsewhere = skill.identity in cv.skills or _says(cv.text, skill.mention)
        # Named exactly, a skill is a claim; linked only by meaning, it is the extractor's guess.
        reasons.append(Reason("skill", skill.mention, not elsewhere and skill.score >= 1.0))
    return reasons


# Names --------------------------------------------------------------------

_TOKEN = re.compile(r"[^\W_][\w+#]*(?:[.\-/][\w+#]+)*")
_NOT_NAMES = {"I", "A", "À", "Y", "CV"}


def _names(written: str) -> list[str]:
    """Words written with a capital, or with one inside, that do not open a sentence."""
    text = PLACEHOLDER.sub(" ", written)
    names = []
    for match in _TOKEN.finditer(text):
        word = match[0]
        before = text[: match.start()].rstrip(" \t\"'«(")
        opens = not before or before[-1] in ".!?\n"
        capital = word[0].isupper() or any(letter.isupper() for letter in word[1:])
        inside = any(letter.isupper() for letter in word[1:])  # "iOS", "PowerBI": even first
        if capital and word not in _NOT_NAMES and not word[0].isdigit() and (not opens or inside):
            names.append(word)
    return names


def holds(folded: str, word: str) -> bool:
    forms = {fold(word), fold(word).removesuffix("s")}
    return any(re.search(rf"(?<![\w+#]){re.escape(form)}(?![\w+#])", folded) for form in forms)


def _name_reasons(written: str, source: str, cv: CvFacts, skills: list, about: str) -> list[Reason]:
    judged = fold(" ".join(skill.mention for skill in skills))  # already judged as skills
    origin = fold(source)
    reasons = []
    for word in dict.fromkeys(_names(written)):
        if holds(judged, word) or holds(origin, word):
            continue
        known = holds(cv.folded, word) or holds(fold(about), word)
        reasons.append(Reason("name", word, not known))
    return reasons


# Claims -------------------------------------------------------------------

_LEADING = (
    r"\bdirig\w*|\bled\b|\blead(?:s|ing|er|ers|ership)?\b|\bhead(?:ed|ing)\b|"
    r"\bspearhead\w*|\bpilot\w*|\bchef\b"
)
_MANAGING = r"\bmanag\w*|\bsupervis\w*|\bencadr\w*|\bresponsab\w*|\bresponsib\w*|\bowned\b|\b(?:en|in) charge\b"
_STRONGER = (
    r"\bexpert\w*|\bsenior\w*|\bsignificant\w*|\bsignificativ\w*|\bconsiderabl\w*|"
    r"\bconsidérabl\w*|\bdrastic\w*|\bdrastiqu\w*|\bdramatic\w*|\bmassiv\w*|\bsubstantial\w*|"
    r"\bfrom scratch\b|\bde zéro\b|\bentièrement\b|\bfortement\b|\bavancée?s?\b|\badvanced\b|"
    r"\bextensive\w*|\bapprofondi\w*|\bcomplex\w*|"
    r"\bma[iî]tris\w*|\bmaster(?:y|ed|ing)\b|\bproficien\w*"  # not "Master", the degree
)
# A personal quality is a claim too: the model likes to lend one.
_QUALITY = (
    r"\bcollaborati\w*|\brigoureu\w*|\brigorous\w*|\bautonom(?:e|es|ie|ous|y)\b|\bproacti\w*|"
    r"\bcréativ\w*|\bcreativ(?:e|ity)\b|\badaptab\w*|\besprit d['’]équipe|\bteam player"
)
# Each family is one claim: what one of its words says, the source must say too.
_CLAIMS = {"responsibility": (_LEADING, _MANAGING), "exaggeration": (_STRONGER, _QUALITY)}


# "In charge of it" becomes "made it": seen in the replies for lines that only name a charge.
_MAKING = r"\b(?:développ|conçu|concev|conception|créé|créer|crée|créat|built|build|develop|design|creat|implement|implément|organis|organiz)\w*"
# "gestion" only where it opens the line: inside, it usually names a product ("application de gestion").
_CHARGE_ONLY = r"\b(?:en charge|in charge|responsab|responsib|management of|particip)\w*|^\W*gestion\b"


def _claim_reasons(written: str, source: str) -> list[Reason]:
    reasons = []
    made = re.search(_MAKING, written, re.IGNORECASE)
    if made and re.search(_CHARGE_ONLY, source, re.IGNORECASE) and not re.search(_MAKING, source, re.IGNORECASE):
        reasons.append(Reason("creation", made[0], False))
    for kind, families in _CLAIMS.items():
        for family in families:
            found = re.search(family, written, re.IGNORECASE)
            if found and not re.search(family, source, re.IGNORECASE):
                reasons.append(Reason(kind, found[0], False))
    return reasons


def check(written: str, source: str, cv: CvFacts, find_skills: Callable,
          allowed: tuple[str, ...] = (), about: str = "", support: str | None = None) -> Verdict:
    """`find_skills(text)` returns the skills of a text, as core/extraction.py does.

    In a letter, `allowed` phrases (the employer, the job title) may be named without the source
    saying them, and a name taken from the offer (`about`) is to check rather than refused. `support`,
    when given, is where skills and names may come from (the whole CV for a sentence that cites no
    line); figures and claims are always held to `source`."""
    for phrase in filter(None, allowed):
        written = re.sub(re.escape(phrase), " ", written, flags=re.IGNORECASE)
    skills = [skill for skill in find_skills(written) if skill.key]
    return Verdict(
        _number_reasons(written, source)
        + _skill_reasons(skills, written, support or source, cv, find_skills)
        + _name_reasons(written, support or source, cv, skills, about)
        + _claim_reasons(written, source)
    )
