"""Filling the structured CV from the text of an existing one: the model copies, the code checks."""

import json

import pytest

from core.importer import SCHEMA, contacts_of, draft_from_text
from core.resume import Resume
from core.rewrite import Unusable

TEXT = """Camille Exemple
camille@example.com | 20 123 456 | https://github.com/camille-exemple
Analyste de données junior
EXPERIENCE
Analyste stagiaire, Société Exemple (2025)
• Développé des rapports de vente en Python pour 3000 clients
FORMATION
Diplôme d'ingénieur, École Exemple, 2026
COMPETENCES
Python, SQL"""

REPLY = {
    "headline": "Analyste de données junior", "summary": "",
    "experiences": [{"title": "Analyste stagiaire", "organisation": "Société Exemple", "city": "", "start": "2025",
                     "end": "", "lines": ["Développé des rapports de vente en Python pour 3000 clients"]}],
    "education": [{"title": "Diplôme d'ingénieur", "organisation": "École Exemple", "city": "", "start": "",
                   "end": "2026", "lines": []}],
    "projects": [], "skills": [{"name": "", "items": ["Python", "SQL"]}], "languages": [], "certifications": [],
    "interests": "",
}


def writer(reply):
    asked = []

    def write(prompt, schema=None):
        asked.append((prompt, schema))
        return reply if isinstance(reply, str) else json.dumps(reply)

    write.asked = asked
    return write


def test_the_structure_is_filled_from_the_text_and_nothing_to_check():
    write = writer(REPLY)

    draft = draft_from_text(TEXT, write)

    assert isinstance(draft.resume, Resume)
    assert draft.resume.experiences[0].lines == ["Développé des rapports de vente en Python pour 3000 clients"]
    assert draft.checks == []
    assert write.asked[0][1] == SCHEMA


def test_the_model_never_sees_the_name_or_the_contacts():
    write = writer(REPLY)

    draft_from_text(TEXT, write)

    prompt = write.asked[0][0]
    for secret in ("Camille", "camille@example.com", "20 123 456", "github.com"):
        assert secret not in prompt


def test_the_contacts_are_read_by_patterns_from_the_original_text():
    assert contacts_of(TEXT) == {"full_name": "Camille Exemple", "email": "camille@example.com",
                                 "phone": "20 123 456", "links": ["https://github.com/camille-exemple"]}


def test_what_is_not_in_the_cv_is_pointed_out():
    invented = json.loads(json.dumps(REPLY))
    invented["experiences"][0]["lines"] = ["Développé des rapports pour 5000 clients chez Google"]
    invented["headline"] = "Data analyste senior"

    draft = draft_from_text(TEXT, writer(invented))

    found = {check.path: check.words for check in draft.checks}
    assert found == {"headline": ["Data", "senior"], "experiences.0.lines.0": ["5000", "Google"]}


def test_placeholders_of_the_masking_are_removed():
    masked = json.loads(json.dumps(REPLY))
    masked["headline"] = "[name] — Analyste de données junior [email]"

    draft = draft_from_text(TEXT, writer(masked))

    assert draft.resume.headline == "Analyste de données junior"


def test_what_is_too_long_is_cut_to_fit():
    long = json.loads(json.dumps(REPLY))
    long["experiences"] = long["experiences"] * 20
    long["summary"] = "mot " * 1000

    draft = draft_from_text(TEXT, writer(long))

    assert len(draft.resume.experiences) == 15 and len(draft.resume.summary) <= 1200


@pytest.mark.parametrize("reply", ["not json", "[]", json.dumps({"headline": 3})])
def test_a_reply_that_is_not_a_cv_is_an_error(reply):
    with pytest.raises(Unusable):
        draft_from_text(TEXT, writer(reply))


def with_reply(**changes):
    return {**json.loads(json.dumps(REPLY)), **changes}


def test_skills_given_as_group_names_become_the_skills():
    reply = with_reply(skills=[{"name": "Python", "items": []}, {"name": "SQL", "items": []}])

    draft = draft_from_text(TEXT, writer(reply))

    assert [(g.name, g.items) for g in draft.resume.skills] == [("", ["Python", "SQL"])]


def test_a_city_the_entry_does_not_state_is_left_empty():
    text = "Tunis\n" + TEXT
    reply = json.loads(json.dumps(REPLY))
    reply["experiences"][0]["city"] = "Tunis"

    draft = draft_from_text(text, writer(reply))

    assert draft.resume.experiences[0].city == ""


def test_a_city_written_with_the_entry_is_kept():
    text = TEXT.replace("Société Exemple (2025)", "Société Exemple, Sfax (2025)")
    reply = json.loads(json.dumps(REPLY))
    reply["experiences"][0]["city"] = "Sfax"

    assert draft_from_text(text, writer(reply)).resume.experiences[0].city == "Sfax"


def test_sentences_given_as_titles_become_lines():
    text = TEXT + "\nPROJETS\n• application de gestion de bibliothèque avec Django\n• modèle de prévision des ventes avec Python"
    empty = {"organisation": "", "city": "", "start": "", "end": "", "lines": []}
    reply = with_reply(projects=[{"title": "application de gestion de bibliothèque avec Django", **empty},
                                 {"title": "modèle de prévision des ventes avec Python", **empty}])

    draft = draft_from_text(text, writer(reply))

    [project] = draft.resume.projects
    assert project.title == "" and project.lines == ["application de gestion de bibliothèque avec Django",
                                                     "modèle de prévision des ventes avec Python"]


def test_a_profile_the_model_forgot_is_taken_from_its_section():
    text = TEXT.replace("EXPERIENCE", "PROFIL\nPassionnée par les données.\nEXPERIENCE")

    assert draft_from_text(text, writer(REPLY)).resume.summary == "Passionnée par les données."


def test_the_lines_of_the_cv_that_were_left_out_are_listed():
    text = TEXT.replace("• Développé des rapports", "• Animé le club robotique de l'école\n• Développé des rapports")

    draft = draft_from_text(text, writer(REPLY))

    assert draft.omitted == ["Animé le club robotique de l'école"]
    assert draft_from_text(TEXT, writer(REPLY)).omitted == []


def test_a_group_name_the_cv_does_not_write_is_dropped():
    reply = with_reply(skills=[{"name": "Languages", "items": ["Python"]}, {"name": "Tools", "items": ["SQL"]}])

    draft = draft_from_text(TEXT, writer(reply))

    assert [(g.name, g.items) for g in draft.resume.skills] == [("", ["Python", "SQL"])]


def test_a_group_name_written_in_the_cv_is_kept():
    text = TEXT.replace("Python, SQL", "Langages : Python, SQL")
    reply = with_reply(skills=[{"name": "Langages", "items": ["Python", "SQL"]}])

    assert [g.name for g in draft_from_text(text, writer(reply)).resume.skills] == ["Langages"]


def test_a_section_of_the_cv_that_the_draft_left_out_is_pointed_out():
    draft = draft_from_text(TEXT + "\nLANGUES\nFrançais, Anglais", writer(REPLY))

    assert "Français, Anglais" in draft.omitted


def test_a_cv_without_spoken_languages_has_nothing_to_point_out():
    assert draft_from_text(TEXT, writer(REPLY)).omitted == []
