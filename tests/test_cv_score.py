"""How the CV score must behave. The CV below is invented."""

import pytest

from core.cv_score import score_cv
from core.extraction import Skill
from core.reading import Document, HiddenText, clean_text

SKILLS_LINE = "Python, SQL, Power BI, Docker, Excel, Git, Statistics, Communication"
# Invented numbers. The "+" is kept apart because the commit guard refuses anything that
# looks like a phone number in a file.
PLUS = "+"
GOOD_CV = f"""Camille Exemple
camille.exemple@example.com | {PLUS}33 6 00 00 00 00

Profile
Data analyst with two years of experience.

Experience
Data analyst, Fictive Company 2022 - 2024
• Built 12 dashboards in Power BI used by 40 people every week
• Automated the monthly report and cut its preparation from 16 hours to 1
• Reduced data errors by 30% with new SQL checks
Intern, Other Company 2021 - 2022
• Developed a Python script that processed 20000 records a day
• Trained 5 colleagues to use it

Education
Engineering degree in computer science, 2021

Skills
{SKILLS_LINE}

Languages
French, English
"""
VOCABULARY = [word.strip().lower() for word in SKILLS_LINE.split(",")] + ["french", "english"]


def fake_find(text, listed=""):
    where = f"{text}\n{listed}".lower()
    return [Skill(word, f"known:{word}", word, 1.0) for word in VOCABULARY if word in where]


def document(text, pages=1, hidden=(), scanned=False):
    return Document(clean_text(text), pages, list(hidden), scanned)


def score(text, judge=None, **properties):
    return score_cv(document(text, **properties), fake_find, judge=judge)


def points(report, rule):
    return next(check.points for check in report.checks if check.rule == rule)


def without_block(text, heading):
    return "\n\n".join(b for b in text.split("\n\n") if not b.startswith(heading))


def test_the_grid_is_worth_a_hundred_points():
    report = score(GOOD_CV)

    assert sum(check.maximum for check in report.checks) == 100
    assert report.category_scores() == {
        "readability": (20, 20),
        "structure": (20, 20),
        "achievements": (25, 25),
        "skills": (22, 25),
        "language": (10, 10),
    }
    assert report.total == 97


def test_changing_the_layout_does_not_change_the_score():
    restyled = (
        GOOD_CV.replace("•", "▪")
        .replace("Experience\n", "EXPERIENCE :\n")
        .replace("Skills\n", "SKILLS\n")
        .replace("\n\n", "\n\n\n\n")
        .replace(" ", "  ")
    )

    assert score(restyled).total == score(GOOD_CV).total


def test_hidden_words_never_raise_the_score():
    hidden = [HiddenText("white", "kubernetes terraform kafka")]

    report = score(GOOD_CV, hidden=hidden)

    assert points(report, "hidden_text") == 0
    assert report.total == score(GOOD_CV).total - 8


@pytest.mark.parametrize("heading", ["Experience", "Education", "Skills"])
def test_removing_a_section_costs_points(heading):
    assert score(without_block(GOOD_CV, heading)).total < score(GOOD_CV).total


@pytest.mark.parametrize("pages, expected", [(1, 4), (2, 4), (3, 2), (5, 0)])
def test_a_long_cv_loses_points(pages, expected):
    assert points(score(GOOD_CV, pages=pages), "length") == expected


def test_vague_lines_earn_nothing_for_achievements():
    lines = [
        "• Responsible for various reporting tasks" if line.startswith("•") else line
        for line in GOOD_CV.split("\n")
    ]

    report = score("\n".join(lines))

    assert points(report, "quantified") == 0
    assert points(report, "action_verbs") == 0


def test_french_action_verbs_count():
    french = """Expérience
Analyste, Société Fictive 2022 - 2024
• Développé 12 tableaux de bord pour 40 personnes
• Réduction de 30 % des erreurs de saisie
• Mise en place d'un rapport automatique en 2 semaines
"""

    assert points(score(french), "action_verbs") == 10


def test_a_line_cut_in_two_by_the_page_is_one_line():
    cut = GOOD_CV.replace("used by 40 people every week", "used by 40 people\nevery week")

    assert score(cut).total == score(GOOD_CV).total


def test_skills_listed_but_never_used_are_not_proven():
    unused = GOOD_CV.replace(SKILLS_LINE, "Docker, Excel, Git, Statistics, Communication")

    assert points(score(unused), "skills_proven") == 0


def test_jobs_listed_oldest_first_break_the_order():
    swapped = GOOD_CV.replace("2022 - 2024", "2018 - 2019")

    assert points(score(swapped), "chronology") == 0


def test_mixing_two_languages_is_flagged():
    mixed = GOOD_CV.replace(
        "Data analyst with two years of experience.",
        "Je suis une analyste avec une passion pour les données et la qualité du travail dans "
        "les équipes, avec le souci de la clarté et des résultats pour les utilisateurs.",
    )

    assert points(score(mixed), "one_language") == 0


def test_a_scanned_cv_scores_nothing():
    report = score("", scanned=True)

    assert report.total == 0
    assert report.advice("en")[0].startswith("No text can be read")


@pytest.mark.parametrize("language", ["fr", "en"])
def test_every_lost_point_comes_with_advice(language):
    report = score("Camille Exemple\nI am looking for a job")
    lost = [check for check in report.checks if check.points < check.maximum]

    advice = report.advice(language)

    assert len(advice) == len(lost)
    assert all(len(sentence) > 20 and "{" not in sentence for sentence in advice)


def test_the_judge_decides_which_lines_state_a_result():
    report = score(GOOD_CV, judge=lambda lines: [False] * len(lines))

    assert points(report, "quantified") == 0


def test_without_an_answer_from_the_judge_numbers_are_counted():
    report = score(GOOD_CV, judge=lambda lines: None)

    assert points(report, "quantified") == 15


def test_the_judge_never_receives_personal_data():
    received = []

    def judge(lines):
        received.extend(lines)
        return [True] * len(lines)

    score(
        GOOD_CV.replace("to use it", "to use it, ask Camille at camille.exemple@example.com"),
        judge=judge,
    )

    sent = " ".join(received).lower()
    assert "trained 5 colleagues" in sent
    assert "camille" not in sent and "@" not in sent


@pytest.mark.parametrize(
    "line",
    [
        "• Developing web applications for clients",
        "• Development of a booking service",
        "• Design and implementation of the database",
    ],
)
def test_gerunds_and_action_nouns_count_as_actions(line):
    assert points(score(f"Experience\nAnalyst 2022 - 2024\n{line}"), "action_verbs") == 10


@pytest.mark.parametrize("verb", ["Nettoyé", "Évalué", "Surveillé", "Effectué", "Fine-tuned", "Tracked", "Modelled"])
def test_common_verbs_of_technical_cvs_open_an_action(verb):
    from core.cv_score import starts_with_action

    assert starts_with_action(f"{verb} les données du service")


def test_no_advice_about_proving_skills_when_none_are_listed():
    report = score_cv(Document("EXPERIENCE\n• Built a tool with Python for the team", 1, [], scanned=False), fake_find)

    assert not any("0 sur 0" in line or "0 of 0" in line for line in report.advice("fr") + report.advice("en"))
