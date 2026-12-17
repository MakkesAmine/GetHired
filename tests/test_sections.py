import pytest

from core.sections import split_sections

FRENCH_CV = """Camille Exemple
Data analyst

PROFIL
Analyste curieuse.

Expérience professionnelle :
Data analyst, 2022 - 2024
• Built dashboards

Formation
Diplôme d'ingénieur

Compétences techniques
Python, SQL

Langues : français, anglais

Projets personnels
A chess engine

Certifications
AZ-900

Centres d'intérêt
Échecs
"""


def test_splits_a_cv_into_its_sections():
    assert split_sections(FRENCH_CV) == {
        "header": "Camille Exemple\nData analyst",
        "profile": "Analyste curieuse.",
        "experience": "Data analyst, 2022 - 2024\n• Built dashboards",
        "education": "Diplôme d'ingénieur",
        "skills": "Python, SQL",
        "languages": "français, anglais",
        "projects": "A chess engine",
        "certifications": "AZ-900",
        "interests": "Échecs",
    }


@pytest.mark.parametrize(
    "title, section",
    [
        ("Work Experience", "experience"),
        ("EMPLOYMENT HISTORY", "experience"),
        ("EXPÉRIENCES PROFESSIONNELLES", "experience"),
        ("• Education", "education"),
        ("— FORMATION —", "education"),
        ("Technical Skills", "skills"),
        ("Skills & Abilities", "skills"),
        ("Summary", "profile"),
        ("À propos de moi", "profile"),
        ("Languages:", "languages"),
        ("Key Projects", "projects"),
        ("Licenses & Certifications", "certifications"),
        ("Hobbies and interests", "interests"),
    ],
)
def test_recognises_the_usual_headings(title, section):
    assert split_sections(f"{title}\ncontent") == {section: "content"}


@pytest.mark.parametrize(
    "line",
    [
        "Experience with Python and SQL in production",
        "My education taught me to learn quickly.",
        "Strong communication skills",
        "5 years of experience",
    ],
)
def test_a_sentence_is_not_a_heading(line):
    assert split_sections(f"Profile\n{line}") == {"profile": line}


def test_a_label_inside_an_experience_does_not_end_it():
    text = "Experience\nDeveloper, 2020\nSkills: Java, Spring\nIntern, 2019"

    assert split_sections(text) == {
        "experience": "Developer, 2020\nIntern, 2019",
        "skills": "Java, Spring",
    }


def test_two_blocks_of_the_same_section_are_joined():
    text = "Experience\nA\nSkills\nB\nWork experience\nC"

    assert split_sections(text) == {"experience": "A\nC", "skills": "B"}


def test_a_text_without_headings_is_all_header():
    assert split_sections("just one line") == {"header": "just one line"}


@pytest.mark.parametrize(
    "title, section",
    [
        ("Experience Summary", "experience"),
        ("Relevant Experience Summary", "experience"),
        ("Professional Skills", "skills"),
        ("Skills Summary", "skills"),
        ("Skills & Expertise", "skills"),
        ("Programming Languages:", "skills"),
        ("Langages de programmation", "skills"),
        ("Education and Courses", "education"),
        ("Spoken Languages", "languages"),
        ("Working Experience", "experience"),
    ],
)
def test_recognises_headings_met_on_real_cvs(title, section):
    assert split_sections(f"{title}\ncontent") == {section: "content"}


def test_a_list_of_programming_languages_stays_with_the_skills():
    text = "Compétences\nLanguages: Python, Java, SQL\nFrameworks: React"
    assert split_sections(text) == {"skills": "Python, Java, SQL\nFrameworks: React"}


def test_spoken_languages_labelled_inside_the_skills_are_still_languages():
    text = "Skills\nPython\nLanguages: French, English (fluent)"
    assert split_sections(text) == {"skills": "Python", "languages": "French, English (fluent)"}
