"""Scores a CV out of 100 with a grid anyone can read.

No data says what a good CV is, so nothing here is learned: each rule is written down, and each
lost point comes with its reason. A language model may answer one yes/no question per line
(see core/judge.py); it never gives the score.
"""

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from math import ceil

from core.facts import DATE_RANGE
from core.messages import cv_advice
from core.privacy import EMAIL, PHONE, mask_personal_data
from core.reading import Document
from core.sections import plain_words, split_sections

YEAR = re.compile(r"(?:19|20)\d{2}")
BULLET_MARKS = ("•", "-", "*", "–")
MAX_JUDGED_LINES = 40

# The first word of a line that tells what was done, without accents.
ACTION_WORDS = set(
    """achieved administered analysed analyzed assisted audited automated built coached
    collaborated conducted configured coordinated created cut defined delivered deployed designed
    developed directed documented drove established fixed generated handled implemented improved
    increased integrated introduced launched led maintained managed mentored migrated monitored
    negotiated operated optimised optimized organised organized performed planned prepared
    presented processed produced provided recruited reduced refactored researched resolved
    reviewed served sold spearheaded streamlined supervised supported taught tested trained wrote
    administering analysing analyzing architected architecting automating building coaching
    collaborating conducting configuring coordinating creating customizing debugging defining
    delivering deploying designing developing documenting establishing fixing generating handling
    implementing improving increasing integrating launching leading maintaining managing mentoring
    migrating monitoring negotiating operating optimising optimizing organising organizing
    performing planning preparing processing producing providing reducing refactoring researching
    resolving reviewing supervising supporting teaching testing training writing
    administration analysis configuration creation customization delivery deployment design
    development implementation improvement integration maintenance management migration
    optimization

    accompagne ameliore amelioration analyse anime animation assure augmente automatise
    automatisation concu conception conduit construit contribue coordonne coordination cree
    creation deploye deploiement developpe developpement dirige elabore elaboration encadre
    encadrement enseigne etude etudie forme gere gestion implemente installation installe
    integre integration lance livre maintenance maintenu migre migration mis mise negocie
    negociation optimise optimisation organise organisation participe pilote planifie
    planification prepare preparation produit realise realisation redaction redige reduit
    reduction resolu structure suivi supervise supervision teste traite vendu

    cleaned collected extracted modeled modelled evaluated visualised visualized predicted compared
    set read fine tracked shared responded backed authored held triaged ran drafted published
    scripted debugged upgraded secured contributed
    nettoye collecte extrait modelise entraine evalue visualise configure surveille documente
    presente predit compare ecrit affine effectue repondu sauvegarde dessine connecte corrige
    envoye demontre aide lu""".split()
)

FRENCH_WORDS = set("le la les de des du et une pour avec dans sur aux est que qui".split())
ENGLISH_WORDS = set("the and of to with for in on is by from that at an".split())


@dataclass(frozen=True)
class Check:
    category: str
    rule: str
    points: float
    maximum: int
    values: dict = field(default_factory=dict)  # the numbers quoted in the advice


@dataclass(frozen=True)
class CvReport:
    checks: list[Check]

    @property
    def total(self) -> int:
        return round(sum(check.points for check in self.checks))

    def category_scores(self) -> dict[str, tuple[int, int]]:
        totals: dict[str, list[float]] = {}
        for check in self.checks:
            obtained, maximum = totals.get(check.category, (0, 0))
            totals[check.category] = [obtained + check.points, maximum + check.maximum]
        return {name: (round(obtained), int(most)) for name, (obtained, most) in totals.items()}

    def advice(self, language: str = "fr") -> list[str]:
        """What to fix, the most costly first."""
        lost = [check for check in self.checks if check.points < check.maximum]
        lost.sort(key=lambda check: check.points - check.maximum)
        unreadable = [check for check in lost if check.rule == "text"]
        return [cv_advice(c.rule, language, c.values) for c in unreadable or lost]


def score_cv(document: Document, find_skills: Callable, judge: Callable | None = None) -> CvReport:
    """`find_skills(text, listed="")` returns skills; `judge(lines)` returns yes/no answers."""
    sections = split_sections(document.text)
    items = experience_items(sections)
    checks = [
        *_readability(document),
        *_structure(document.text, sections),
        *_achievements(document.text, items, judge),
        *_skills(document.text, sections, find_skills),
        *_language(document.text, items),
    ]
    if document.scanned:
        checks = [replace(check, points=0) for check in checks]
    return CvReport(checks)


def merged_lines(sections: dict[str, str]) -> list[str]:
    """The lines of the experience and projects sections, each cut line put back together."""
    lines: list[str] = []
    for line in f"{sections.get('experience', '')}\n{sections.get('projects', '')}".split("\n"):
        if not line:
            continue
        if lines and line[0].islower():  # the end of a line the page cut in two
            lines[-1] += f" {line}"
        else:
            lines.append(line)
    return lines


def experience_items(sections: dict[str, str]) -> list[str]:
    """The lines that describe work, in the experience and projects sections."""
    return [
        line.lstrip("•-*– ")
        for line in merged_lines(sections)
        if line.startswith(BULLET_MARKS)
        or (len(line.split()) >= 6 and not DATE_RANGE.search(line))
    ]


def _share(part: float, whole: float, enough: float) -> float:
    """1.0 once `part` reaches the share `enough` of `whole`, proportionally less before."""
    return min(1.0, part / whole / enough) if whole else 0.0


def _check(category, rule, maximum, earned: float, **values) -> Check:
    """`earned` goes from 0 to 1."""
    return Check(category, rule, round(maximum * earned, 2), maximum, values)


def _readability(document: Document) -> list[Check]:
    pages = document.pages or max(1, ceil(len(document.text.split()) / 500))
    length = 1.0 if pages <= 2 else 0.5 if pages == 3 else 0.0
    reasons = [item.reason for item in document.hidden]
    return [
        _check("readability", "text", 8, not document.scanned),
        _check("readability", "hidden_text", 8, not document.hidden, reasons=reasons),
        _check("readability", "length", 4, length, pages=pages),
    ]


def _structure(text: str, sections: dict[str, str]) -> list[Check]:
    experience = 1.0 if "experience" in sections else 0.6 if "projects" in sections else 0.0
    worked = sections.get("experience") or sections.get("projects", "")
    ends = [int(end) if end.isdigit() else 9999 for _, end in DATE_RANGE.findall(worked)]
    in_order = bool(ends) and ends == sorted(ends, reverse=True)
    return [
        _check("structure", "experience_section", 5, experience),
        _check("structure", "education_section", 4, "education" in sections),
        _check("structure", "skills_section", 4, "skills" in sections),
        _check("structure", "email", 2, bool(EMAIL.search(text))),
        _check("structure", "phone", 1, bool(PHONE.search(text))),
        _check("structure", "dates", 2, bool(ends)),
        _check("structure", "chronology", 2, in_order),
    ]


def starts_with_action(item: str) -> bool:
    words = plain_words(item).split()
    if words[:1] == ["j'ai"]:
        words = words[1:]
    if not words:
        return False
    first = words[0]
    forms = {first, first.rstrip("s"), first.removesuffix("e")}
    return bool(forms & ACTION_WORDS)


def has_figure(item: str) -> bool:
    """A number that is not a year."""
    return any(not YEAR.fullmatch(number) for number in re.findall(r"\d+(?:[.,]\d+)*", item))


def _achievements(text: str, items: list[str], judge: Callable | None) -> list[Check]:
    actions = sum(map(starts_with_action, items))
    results, enough = [has_figure(item) for item in items], 0.4
    if judge and items:
        masked = experience_items(split_sections(mask_personal_data(text)))
        answers = judge(masked[:MAX_JUDGED_LINES])
        if answers is not None:
            results, enough = answers, 0.5

    def percent(count, total):
        return round(100 * count / total) if total else 0

    return [
        _check(
            "achievements",
            "action_verbs",
            10,
            _share(actions, len(items), 0.6),
            share=percent(actions, len(items)),
        ),
        _check(
            "achievements",
            "quantified",
            15,
            _share(sum(results), len(results), enough),
            share=percent(sum(results), len(results)),
        ),
    ]


def _skills(text: str, sections: dict[str, str], find_skills: Callable) -> list[Check]:
    skills_section = sections.get("skills", "")
    found = sum(1 for skill in find_skills(text, listed=skills_section) if skill.key)
    listed = find_skills("", listed=skills_section) if skills_section else []
    work = f"{sections.get('experience', '')}\n{sections.get('projects', '')}".strip()
    used = {skill.identity for skill in find_skills(work)} if work else set()
    proven = sum(
        skill.identity in used
        or bool(re.search(rf"(?<!\w){re.escape(skill.mention)}(?!\w)", work, re.IGNORECASE))
        for skill in listed
    )
    return [
        _check("skills", "skill_count", 12, _share(found, 8, 1.0), found=found),
        _check(
            "skills",
            "skills_proven",
            13,
            _share(proven, len(listed), 0.5),
            proven=proven,
            listed=len(listed),
        ),
    ]


def _language(text: str, items: list[str]) -> list[Check]:
    short = sum(len(item.split()) <= 30 for item in items)
    firsts = Counter(words[0] for item in items if (words := plain_words(item).split()))
    repeated = max(firsts.values(), default=0) > max(2, 0.3 * len(items))
    words = re.findall(r"[^\W\d_]+", text.lower())
    french = sum(word in FRENCH_WORDS for word in words)
    english = sum(word in ENGLISH_WORDS for word in words)
    mixed = french + english >= 15 and min(french, english) > 0.2 * (french + english)
    return [
        _check("language", "short_sentences", 4, _share(short, len(items), 0.8)),
        _check("language", "varied_verbs", 3, bool(items) and not repeated),
        _check("language", "one_language", 3, bool(words) and not mixed),
    ]
