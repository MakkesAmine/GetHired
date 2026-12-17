"""Choosing the weak lines, asking the model once, checking what it wrote, one repair at most."""

import json

import pytest

from core.rewrite import MAX_LINES, Unusable, rewrite, weak_lines
from tests.test_faithful import finder

CV = """Camille Exemple
camille@example.com | 20 123 456
EXPERIENCE
Analyste junior, Société Exemple
• rapports de vente en Python pour 3000 clients
• Développé 4 tableaux de bord pour 3000 clients
• Responsable des sauvegardes, contact camille@example.com ou 20 123 456
PROJETS
• Application de suivi avec Docker pour le club
COMPETENCES
Python, Docker"""


def writer(*replies):
    """A fake model: gives the replies in turn and keeps what it was asked."""
    asked, waiting = [], list(replies)

    def write(prompt, schema=None):
        asked.append(prompt)
        return json.dumps({"rewrites": [{"id": i, "text": text} for i, text in waiting.pop(0).items()]})

    write.asked = asked
    write.model = "fake/model"
    return write


def test_only_the_weak_lines_are_chosen_with_what_is_wrong():
    lines = weak_lines(CV)

    assert [line.text for line in lines] == [
        "rapports de vente en Python pour 3000 clients",
        "Responsable des sauvegardes, contact camille@example.com ou 20 123 456",
        "Application de suivi avec Docker pour le club",
    ]
    assert lines[0].problems == ["no_action_verb"]
    assert lines[2].problems == ["no_action_verb", "no_figure"]


def test_a_cv_with_many_weak_lines_gives_the_first_ones_only():
    cv = "EXPERIENCE\n" + "\n".join(f"• rapport numéro {i} pour le service" for i in range(30))

    assert len(weak_lines(cv)) == MAX_LINES


def test_a_line_that_only_lacks_a_figure_counts_and_comes_after_the_others_when_there_are_too_many():
    figureless = [f"• Développé le module {'x' * i} pour le service" for i in range(1, MAX_LINES + 1)]
    cv = "EXPERIENCE\n" + "\n".join([*figureless, "• parc informatique du site à tenir"])

    lines = weak_lines(cv)

    assert len(lines) == MAX_LINES and lines[0].problems == ["no_figure"]
    assert lines[-1].text == "parc informatique du site à tenir"  # kept, in its place in the CV


def test_one_call_rewrites_all_lines_and_each_gets_its_verdict():
    write = writer({
        1: "Produit des rapports de vente en Python pour 3000 clients",
        2: "Assuré les sauvegardes [chiffre ?]",
        3: "Développé une application de suivi avec Docker pour le club",
    })

    result = rewrite(CV, write, finder, may_repair=lambda: True)

    assert [item.status for item in result] == ["verified", "verified", "verified"]
    assert result[0].line == "rapports de vente en Python pour 3000 clients"
    assert result[0].suggestion == "Produit des rapports de vente en Python pour 3000 clients"
    assert result[0].problems == ["no_action_verb"]
    assert len(write.asked) == 1


def test_contacts_never_reach_the_model():
    write = writer({1: "a", 2: "b", 3: "c"})

    rewrite(CV, write, finder, may_repair=lambda: False)

    for secret in ("camille@example.com", "20 123 456", "Camille"):
        assert secret not in write.asked[0]


def test_an_invention_is_repaired_once_and_checked_again():
    write = writer(
        {1: "Produit des rapports chez Google, 40 % plus vite", 2: "Assuré les sauvegardes", 3: "Créé un suivi"},
        {1: "Produit des rapports de vente en Python pour 3000 clients"},
    )

    result = rewrite(CV, write, finder, may_repair=lambda: True)

    assert len(write.asked) == 2 and "40 %" in write.asked[1] and "Google" in write.asked[1]
    assert "sauvegardes" not in write.asked[1]  # only what was refused is asked again
    assert result[0].status == "verified"


def test_a_line_still_inventing_after_the_repair_keeps_no_suggestion():
    bad = "Produit des rapports 40 % plus vite"
    write = writer({1: bad, 2: "Assuré les sauvegardes", 3: "Créé un suivi"}, {1: bad})

    result = rewrite(CV, write, finder, may_repair=lambda: True)

    assert result[0].status == "refused" and result[0].suggestion is None
    assert [reason.kind for reason in result[0].reasons] == ["number"]
    assert len(write.asked) == 2


def test_no_repair_when_the_quota_does_not_allow_it():
    write = writer({1: "40 % plus vite", 2: "Assuré les sauvegardes", 3: "Créé un suivi"})

    result = rewrite(CV, write, finder, may_repair=lambda: False)

    assert result[0].status == "refused" and len(write.asked) == 1


def test_a_line_the_model_leaves_alone_or_forgets_has_no_suggestion():
    write = writer({1: "rapports de vente en Python pour 3000 clients", 2: "Assuré les sauvegardes"})

    result = rewrite(CV, write, finder, may_repair=lambda: True)

    assert [(item.status, item.suggestion) for item in result] == [
        ("unchanged", None), ("verified", "Assuré les sauvegardes"), ("unchanged", None),
    ]


def test_nothing_to_rewrite_asks_nothing():
    write = writer()

    assert rewrite("EXPERIENCE\n• Développé 4 tableaux de bord pour 3000 clients", write, finder,
                   may_repair=lambda: True) == []
    assert write.asked == []


def test_a_reply_that_is_not_the_list_asked_for_is_an_error():
    with pytest.raises(Unusable):
        rewrite(CV, lambda prompt, schema=None: "sorry, I cannot", finder, may_repair=lambda: True)


def test_a_repair_that_fails_keeps_what_the_first_reply_gave():
    write = writer({1: "40 % plus vite", 2: "Assuré les sauvegardes", 3: "Créé un suivi"})
    first = write("")  # one reply only: the repair then finds none and fails

    def failing(prompt, schema=None):
        if failing.calls:
            raise RuntimeError("HTTP 500")
        failing.calls += 1
        return first

    failing.calls = 0
    result = rewrite(CV, failing, finder, may_repair=lambda: True)

    assert [item.status for item in result] == ["refused", "verified", "verified"]


def test_the_title_of_a_job_is_not_a_line_to_rewrite():
    cv = "EXPERIENCE\nBackend developer intern, Beta Labs, 2025\n• unit tests for the payment module with pytest"

    assert [line.text for line in weak_lines(cv)] == ["unit tests for the payment module with pytest"]


def test_without_bullets_a_line_ending_with_a_year_is_a_title():
    cv = "EXPERIENCE\nAnalyste de données stagiaire, Société Alpha, 2025\nNettoyage des fichiers clients avant leur import"

    assert [line.text for line in weak_lines(cv)] == ["Nettoyage des fichiers clients avant leur import"]


ENGLISH = """EXPERIENCE
• was in charge of the REST API of the booking application
• writing unit tests for the payment module"""


def test_each_line_is_asked_in_its_language():
    write = writer({1: "Maintained the REST API of the booking application", 2: "Wrote unit tests for the payment module"})

    rewrite(ENGLISH, write, finder, may_repair=lambda: False)

    assert "1. (English) was in charge" in write.asked[0] and "2. (English) writing" in write.asked[0]
    assert write.asked[0].endswith("Write every sentence in English.")


def test_a_translated_sentence_is_refused_and_asked_again_in_the_right_language():
    write = writer(
        {1: "Responsable de l'API REST de l'application de réservation", 2: "Wrote unit tests for the payment module"},
        {1: "Maintained the REST API of the booking application"},
    )

    result = rewrite(ENGLISH, write, finder, may_repair=lambda: True)

    assert "not in English" in write.asked[1]
    assert result[0].suggestion == "Maintained the REST API of the booking application"


def test_a_translation_left_after_the_repair_is_not_shown():
    translated = {1: "Écrit des tests pour le module de paiement"}
    write = writer({**translated, 2: "Wrote unit tests for the payment module"}, translated)

    result = rewrite(ENGLISH, write, finder, may_repair=lambda: True)

    assert result[0].suggestion is None and [r.kind for r in result[0].reasons] == ["language"]


def test_a_sentence_that_only_adds_a_final_period_changes_nothing():
    write = writer({1: "rapports de vente en Python pour 3000 clients.", 2: "Assuré les sauvegardes"})

    result = rewrite(CV, write, finder, may_repair=lambda: True)

    assert (result[0].status, result[0].suggestion) == ("unchanged", None)
