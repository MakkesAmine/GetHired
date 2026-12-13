"""Comparing a CV with a job ad. Skills and vectors are written by hand."""

import math

import numpy as np
import pytest

from core.extraction import Skill
from core.matching import (
    Profile,
    hand_points,
    hand_score,
    missing_skills,
    read_cv,
    signals,
    windows,
)
from core.offer import read_offer, split_requirements

OFFER = """Data analyst

Missions
• Build dashboards in Power BI
• Write SQL queries

Required skills
Python, SQL
A good command of Excel is a plus.

Compétences souhaitées
Docker

Profil requis
Rigueur, 3 years of experience, Bachelor's degree, fluent English
"""


def skill(name):
    return Skill(name, f"known:{name}", name, 1.0)


def profile(skills=(), optional=(), years=None, degree=None, languages=(), driving=False,
            vector=(1.0, 0.0), text=""):
    return Profile(
        skills=[skill(name) for name in skills],
        optional=[skill(name) for name in optional],
        years=years,
        degree=degree,
        languages=set(languages),
        driving=driving,
        vectors=np.array([vector], dtype=np.float32),
        text=text,
    )


class FakeFinder:
    VOCABULARY = ("python", "sql", "excel", "docker", "power bi")

    def find(self, text, listed=""):
        where = f"{text}\n{listed}".lower()
        return [skill(word) for word in self.VOCABULARY if word in where]


def fake_embed(texts):
    return np.ones((len(texts), 2), dtype=np.float32) / np.sqrt(2)


def test_one_word_does_not_make_a_whole_long_sentence_welcome():
    """Ads pasted as one block have long sentences: only the part that says so is welcome."""
    filler = "for our reporting platform and our data teams across the whole company " * 2
    text = f"We need Python and SQL {filler}, and some Docker is preferred, in a friendly team"

    required, welcome = split_requirements(text)

    assert "Python and SQL" in required and "friendly team" in required
    assert welcome == "and some Docker is preferred"


def test_separates_what_is_required_from_what_is_welcome():
    required, optional = split_requirements(OFFER)

    assert "Python, SQL" in required and "Power BI" in required and "Rigueur" in required
    assert "Excel" in optional and "Docker" in optional
    assert "Excel" not in required and "Docker" not in required


def test_reads_what_an_offer_asks_for():
    offer = read_offer(OFFER, FakeFinder(), fake_embed)

    assert {s.title for s in offer.skills} == {"python", "sql", "power bi"}
    assert {s.title for s in offer.optional} == {"excel", "docker"}
    assert (offer.years, offer.degree, offer.languages) == (3, 3, {"english"})


def test_reads_what_a_cv_offers():
    text = (
        "Experience\nAnalyst 2020 - 2024\nBuilt Power BI dashboards\n\n"
        "Education\nMaster of Science, 2020\n\nSkills\nPython, SQL\n\nLanguages\nEnglish"
    )

    cv = read_cv(text, FakeFinder(), fake_embed)

    assert {s.title for s in cv.skills} == {"python", "sql", "power bi"}
    assert (cv.years, cv.degree, cv.languages) == (4, 4, {"english"})


def test_a_long_text_is_read_in_windows_of_sixty_words():
    text = " ".join(["word"] * 130)

    assert [len(w.split()) for w in windows(text)] == [60, 60, 10]
    assert windows("") == [""]


def test_a_cv_with_everything_asked_gets_full_signals():
    offer = profile(["python", "sql"], ["docker"], years=3, degree=3, languages=["english"])
    cv = profile(["python", "sql", "docker"], years=5, degree=4, languages=["english", "french"])

    assert signals(cv, offer) == pytest.approx(
        {
            "required_skills": 1.0,
            "optional_skills": 1.0,
            "meaning": 1.0,
            "experience": 1.0,
            "degree": 1.0,
            "languages": 1.0,
        }
    )


def test_a_skill_written_in_the_cv_counts_even_if_extraction_missed_it():
    offer = profile(["python", "sql", "docker"])
    cv = profile(["python"], text="Python scripts and SQL queries")

    assert signals(cv, offer)["required_skills"] == pytest.approx(2 / 3)
    assert missing_skills(cv, offer) == (["docker"], [])


def test_a_phrase_that_matches_no_known_skill_is_not_reported_missing():
    offer = profile(["python"])
    offer.skills.append(Skill("drive alignment", None, "drive alignment", 0.4))
    cv = profile(["python"])

    assert signals(cv, offer)["required_skills"] == 1.0
    assert missing_skills(cv, offer) == ([], [])


def test_less_experience_and_a_lower_degree_count_in_part():
    found = signals(profile(years=1, degree=2), profile(years=4, degree=4))

    assert (found["experience"], found["degree"]) == (0.25, 0.5)


def test_what_is_asked_but_not_shown_counts_for_nothing():
    found = signals(profile(), profile(years=2, degree=3, languages=["german"], driving=True))

    assert (found["experience"], found["degree"], found["languages"]) == (0.0, 0.0, 0.0)


def test_what_is_not_asked_has_no_value():
    """"Nothing asked" must not look like "everything shown": the model would mix them up."""
    found = signals(profile(), profile())

    asked_or_not = [name for name in found if name != "meaning"]
    assert all(math.isnan(found[name]) for name in asked_or_not)
    assert found["meaning"] == pytest.approx(1.0)


def test_the_hand_score_averages_only_what_is_asked():
    names = ["required_skills", "optional_skills", "experience", "degree", "languages"]
    nothing_asked = dict.fromkeys(names, math.nan)

    assert hand_score({**nothing_asked, "meaning": 1.0}) == 100
    only_skills = {**nothing_asked, "required_skills": 0.0, "meaning": 1.0}
    assert hand_score(only_skills) == round(100 * 0.20 / 0.55)


def test_the_hand_score_goes_from_zero_to_a_hundred():
    names = ["required_skills", "optional_skills", "meaning", "experience", "degree", "languages"]

    assert hand_score(dict.fromkeys(names, 1.0)) == 100
    assert hand_score(dict.fromkeys(names, 0.0)) == 0
    only_required = {**dict.fromkeys(names, 0.0), "required_skills": 1.0}
    assert hand_score(only_required) == round(100 * 0.35 / 0.85)


SIGNALS = ["required_skills", "optional_skills", "meaning", "experience", "degree", "languages"]


def test_the_points_of_what_is_asked_add_up_to_the_score():
    """Whatever the signals: worths add up to 100, points to the score, none above its worth."""
    rng = np.random.default_rng(0)
    for _ in range(500):
        values = [0, 0.2, 1 / 3, 0.5, 2 / 3, 0.875, 1, math.nan]
        found = {name: float(rng.choice(values)) for name in SIGNALS}
        found["meaning"] = float(rng.uniform(0.2, 0.6))

        points = hand_points(found)

        assert set(points) == {name for name in SIGNALS if not math.isnan(found[name])}
        assert sum(worth for _, worth in points.values()) == 100
        assert sum(got for got, _ in points.values()) == hand_score(found)
        assert all(0 <= got <= worth for got, worth in points.values())


def test_everything_shown_earns_all_the_points_and_nothing_earns_none():
    found = {**dict.fromkeys(SIGNALS, 1.0), "optional_skills": 0.0, "degree": math.nan}

    points = hand_points(found)

    assert points["optional_skills"][0] == 0
    assert all(got == worth for name, (got, worth) in points.items() if name != "optional_skills")

