import pytest

from core.facts import (
    degree_asked,
    degree_held,
    languages_named,
    mentions_driving_licence,
    years_asked,
    years_worked,
)


@pytest.mark.parametrize(
    "text, years",
    [
        ("We require 3 years of experience in sales", 3),
        ("5+ years of professional experience", 5),
        ("3-5 years experience with Java", 3),
        ("Vous avez au moins 2 ans d'expérience", 2),
        ("Expérience de 4 années exigée", 4),
        ("Experience: minimum 7 years", 7),
        ("2 years of experience in Java and 6 years of experience overall", 6),
        ("Our company was founded 20 years ago", None),
        ("Débutant accepté", None),
    ],
)
def test_reads_the_years_an_offer_asks_for(text, years):
    assert years_asked(text) == years


def test_adds_up_the_years_worked_without_counting_overlaps_twice():
    text = "Analyst 01/2018 - 12/2020\nConsultant 2019 - 2022\nIntern 2015 to 2016"

    assert years_worked(text, this_year=2026) == 5


@pytest.mark.parametrize(
    "text",
    ["Developer 2023 - Present", "Développeur 2023 - aujourd'hui", "January 2023 to Current"],
)
def test_a_current_job_runs_until_this_year(text):
    assert years_worked(text, this_year=2026) == 3


def test_a_total_written_in_the_cv_wins_over_the_dates():
    text = "Accountant with over 8 years of experience.\nClerk 2022 - 2024"

    assert years_worked(text, this_year=2026) == 8


def test_a_cv_without_dates_says_nothing_about_years():
    assert years_worked("I love cooking", this_year=2026) is None


@pytest.mark.parametrize(
    "text, level",
    [
        ("PhD in physics", 5),
        ("Master of Science in Finance", 4),
        ("Master's degree, 2020", 4),
        ("Diplôme d'ingénieur en informatique", 4),
        ("Bachelor's degree in accounting", 3),
        ("Licence en gestion", 3),
        ("BTS comptabilité", 2),
        ("High school diploma", 1),
        ("Scrum master, certified", None),
        ("Permis et licence de conduire", None),
    ],
)
def test_reads_the_highest_degree_of_a_cv(text, level):
    assert degree_held(text) == level


def test_an_offer_asks_for_the_lowest_degree_it_accepts():
    assert degree_asked("Bachelor's degree required, Master of Science preferred") == 3
    assert degree_asked("No diploma needed") is None


def test_finds_the_spoken_languages_named():
    text = "Fluent English and French; anglais courant, allemand apprécié"

    assert languages_named(text) == {"english", "french", "german"}


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Permis B exigé", True),
        ("A valid driver's license is required", True),
        ("Driving licence", True),
        ("Software license management", False),
    ],
)
def test_notices_a_driving_licence(text, expected):
    assert mentions_driving_licence(text) is expected


@pytest.mark.parametrize("text", ["2019 till 2022", "2019 until 2022", "2019 \u2010 2022"])
def test_reads_other_ways_of_writing_a_period(text):
    assert years_worked(text, this_year=2026) == 3
