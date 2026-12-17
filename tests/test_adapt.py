"""Adapting a CV to one offer: separate changes, each checked, and what is missing said plainly."""

import json

import pytest

from core.adapt import SCHEMA, adapt, missing_skills, reordered_skills
from core.resume import Resume
from core.rewrite import Unusable
from tests.test_faithful import finder

RESUME = Resume.model_validate({
    "headline": "Analyste de données junior",
    "summary": "Étudiant en science des données.",
    "experiences": [{"title": "Stage", "organisation": "Exemple", "start": "2025",
                     "lines": ["rapports de vente avec Python pour 3000 clients", "Mis à jour les tableaux de bord"]}],
    "projects": [{"title": "Application", "lines": ["Développé une application avec Docker"]}],
    "skills": [{"name": "Outils", "items": ["Excel", "Docker"]}, {"name": "Langages", "items": ["SQL", "Python"]}],
})
OFFER = "Nova cherche un analyste : Python, Docker et Kubernetes. Contact rh@example.com"


def writer(reply):
    asked = []

    def write(prompt, schema=None):
        asked.append((prompt, schema))
        return reply if isinstance(reply, str) else json.dumps(reply)

    write.asked = asked
    return write


def run(reply, **options):
    values = {"resume": RESUME, "offer_text": OFFER, "company": "Nova", "title": "Analyste", "language": "fr", **options}
    return adapt(write=writer(reply), find_skills=finder, **values)


def test_each_proposal_says_where_it_goes_and_what_the_check_found():
    result = run({"summary": "Étudiant en science des données, à l'aise avec Python.",
                  "lines": [{"id": 1, "text": "Produit des rapports de vente avec Python pour 3000 clients"}]})

    summary, line = result.changes[0], result.changes[1]
    assert (summary.kind, summary.status, summary.before) == ("summary", "verified", "Étudiant en science des données.")
    assert (line.kind, line.section, line.status) == ("line", "experiences", "verified")
    assert line.before == "rapports de vente avec Python pour 3000 clients"


def test_an_invention_is_never_proposed():
    result = run({"summary": "Expert Kubernetes depuis 5 ans.",
                  "lines": [{"id": 1, "text": "Produit des rapports de vente avec Kubernetes"},
                            {"id": 2, "text": "Mis à jour 12 tableaux de bord"}]})

    assert [change.kind for change in result.changes if change.kind != "skills"] == []
    assert result.refused == 3


def test_a_line_the_model_keeps_is_not_a_change():
    result = run({"summary": "", "lines": [{"id": 2, "text": "Mis à jour les tableaux de bord."}]})

    assert [change.kind for change in result.changes] == ["skills"]


def test_the_skills_the_offer_asks_come_first_without_adding_any():
    groups = reordered_skills(RESUME, OFFER, finder)

    assert [group.items for group in groups] == [["Docker", "Excel"], ["Python", "SQL"]]
    assert sorted(item for group in groups for item in group.items) == ["Docker", "Excel", "Python", "SQL"]


def test_the_skills_the_offer_asks_and_the_cv_lacks_are_only_listed():
    assert missing_skills(RESUME, OFFER, finder) == ["Kubernetes"]


def test_the_model_sees_the_lines_and_the_offer_without_contacts():
    write = writer({"summary": "", "lines": []})

    adapt(resume=RESUME, offer_text=OFFER, company="Nova", title="Analyste", language="fr", write=write,
          find_skills=finder)

    prompt, schema = write.asked[0]
    assert "1. rapports de vente" in prompt and "rh@example.com" not in prompt and schema == SCHEMA


def test_a_reply_that_is_not_the_shape_asked_for_is_an_error():
    with pytest.raises(Unusable):
        run("nothing")


def test_the_summary_is_asked_to_speak_of_the_person_not_of_the_document():
    write = writer({"summary": "", "lines": []})

    adapt(resume=RESUME, offer_text=OFFER, company="Nova", title="Analyste", language="fr", write=write,
          find_skills=finder)

    assert "« this CV »" in write.asked[0][0]
