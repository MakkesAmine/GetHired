"""The match of a CV and an ad as data (the command line and the API both show it)."""

import numpy as np

from core.extraction import Skill
from core.match_report import match_details
from core.matching import read_cv
from core.messages import REPORT
from core.offer import read_offer

CV = """Camille Exemple
Experience
Data analyst, 2023 - 2024
Built 12 dashboards with Python and SQL
Skills
Python, SQL
"""
AD = """Data analyst
We need Python, SQL and Docker.
3 years of experience required.
"""


class FakeFinder:
    NAMES = ("Python", "SQL", "Docker")

    def find(self, text, listed=""):
        where = f"{text}\n{listed}".lower()
        return [Skill(n, f"known:{n}", n, 1.0) for n in self.NAMES if n.lower() in where]


def embed(texts):
    return np.ones((len(texts), 2), dtype=np.float32) / np.sqrt(2)


class Ranking:
    def score(self, signals):
        return 50


def details(model=None, language="en"):
    cv = read_cv(CV, FakeFinder(), embed)
    offer = read_offer(AD, FakeFinder(), embed)
    return match_details(cv, offer, model, language)


def line(found, name):
    return next(each for each in found.lines if each.name == name)


def test_the_score_is_the_sum_of_the_points_of_what_the_ad_asks():
    found = details()

    earned = [each.earned for each in found.lines if each.earned is not None]
    assert found.score == sum(earned) and 0 < found.score <= 100
    assert sum(each.worth for each in found.lines if each.worth is not None) == 100


def test_the_skills_line_counts_what_was_found_and_names_what_is_missing():
    skills = line(details(), "required_skills")

    assert (skills.detail, skills.missing) == ("2 of 3", ("Docker",))


def test_what_the_ad_does_not_ask_earns_and_costs_nothing():
    degree = line(details(), "degree")

    assert (degree.earned, degree.worth, degree.detail) == (None, None, "not asked")


def test_the_experience_line_compares_years():
    assert line(details(), "experience").detail == "1 year(s) for 3 asked"


def test_the_rank_of_the_trained_model_comes_apart_from_the_score_and_only_if_there_is_one():
    assert details().model_rank is None
    assert details(Ranking()).model_rank == 50


def test_the_words_follow_the_language():
    found = details(language="fr")

    assert line(found, "required_skills").label == REPORT["fr"]["required_skills"]
    assert found.note == REPORT["fr"]["meaning_note"]
