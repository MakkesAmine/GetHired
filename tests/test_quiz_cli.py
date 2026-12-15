"""The quiz in the terminal, with stand-ins for every model."""

import itertools
import json
import re

import numpy as np
import pytest
from docx import Document as WordDocument

from core.extraction import Skill
from core.llm import LlmNotReady, LlmQuota
from core.quiz.cli import main, questions_per_level
from core.quiz.questions import CRITIC_SCHEMA, REVIEW_SCHEMA
from core.quiz.skills import SkillCatalog


def row(key, title):
    return {
        "uri": key,
        "labels": {"en": title, "fr": title},
        "desc": {"en": f"About {title}."},
        "skillType": "knowledge",
        "schemes": [],
    }


CATALOG = SkillCatalog([row("esco:py", "Python"), row("esco:sql", "SQL")])


class FakeFinder:
    def find(self, text, listed=""):
        where = f"{text}\n{listed}".lower()
        return [
            Skill(name, f"esco:{key}", name, 1.0)
            for key, name in (("py", "Python"), ("sql", "SQL"))
            if name.lower() in where
        ]


class FakeEmbedder:
    def queries(self, texts):
        return np.ones((len(texts), 2), dtype=np.float32)

    passages = queries


sent = []
clients = []  # the settings of every model the command connected to
numbers = itertools.count(1)  # so that no two written questions are alike, run after run


def fake_connect(provider, **options):
    """The writing model writes a question; the checking one picks the text "yes"."""

    def write(prompt):
        sent.append(prompt)
        number = next(numbers)
        name = re.search(r"Skill: (.+)", prompt)[1]
        return json.dumps(
            {
                "stem": f"Question {number} about {name}: which is it?",
                "choice_a": f"yes, number {number}",
                "choice_b": "no",
                "choice_c": "perhaps",
                "choice_d": "never",
                "answer": "a",
                "explanation": "Because.",
            }
        )

    def solve(prompt):
        number = int(re.search(r"^(\d)\. yes, number \d+$", prompt, re.MULTILINE)[1])
        return json.dumps({"answer": number, "unclear": False})

    def review(prompt):
        return '{"marked_is_correct": true, "other_correct": []}'

    def critic(prompt):
        return '{"error_found": false, "problem": ""}'

    clients.append(options)
    if "model" not in options:
        return write
    if options["schema"] == CRITIC_SCHEMA:
        return critic
    return review if options["schema"] == REVIEW_SCHEMA else solve


BOTH = "• Built reports with Python and queried data with SQL"
PYTHON_ONLY = "• Built reports with Python"


def files(tmp_path, experience=BOTH):
    word = WordDocument()
    for line in ["Experience", experience, "Camille Exemple secret project"]:
        word.add_paragraph(line)
    word.save(tmp_path / "cv.docx")
    ad = "Analyst wanted at Secretive Ltd. We need Python and SQL."
    (tmp_path / "ad.txt").write_text(ad, encoding="utf-8")
    return str(tmp_path / "cv.docx"), str(tmp_path / "ad.txt")


def run(tmp_path, answers, experience=BOTH, connect=fake_connect, extra=()):
    sent.clear()
    clients.clear()
    replies = iter(answers)
    cv, ad = files(tmp_path, experience)
    return main(
        [cv, ad, "--lang", "en", *extra],
        load=lambda: (FakeFinder(), FakeEmbedder()),
        connect=connect,
        ask=lambda prompt: next(replies),
        bank_path=tmp_path / "bank.json",
        catalog=CATALOG,
    )


def test_asks_three_questions_per_shared_skill_and_judges_each_one(tmp_path, capsys):
    assert run(tmp_path, ["1"] * 6 + [""]) == 0

    printed = capsys.readouterr().out
    assert "Question 1 of 6" in printed and "Question 6 of 6" in printed
    assert "level 1 of 3" in printed and "level 3 of 3" in printed
    assert re.search(r"Result: \d/6", printed)
    assert len(re.findall(r"(?:Python|SQL): \d/3, (?:solid|to strengthen|to review)", printed)) == 2
    assert "not checked by a person" in printed and "Because." in printed
    assert ["basic notions" in p for p in sent] == [True, False, False, True, False, False]


def test_asks_only_about_what_the_cv_shows(tmp_path, capsys):
    assert run(tmp_path, ["1"] * 3 + [""], experience=PYTHON_ONLY) == 0

    printed = capsys.readouterr().out
    assert "Question 3 of 3" in printed and "SQL" not in printed


def test_says_when_the_cv_and_the_ad_share_nothing_to_test(tmp_path, capsys):
    assert run(tmp_path, [], experience="• Cooked meals") == 0

    assert "both asked by the ad and shown in your CV" in capsys.readouterr().out
    assert sent == []


def test_numbers_stay_those_of_the_results_when_a_question_is_skipped(tmp_path, capsys):
    def refusing(provider, **options):
        made = fake_connect(provider, **options)
        if "model" in options:
            return made

        def write(prompt):
            if "Skill: Python" in prompt and "practical use" in prompt:
                return "no"
            return made(prompt)

        return write

    assert run(tmp_path, ["1"] * 5 + [""], connect=refusing) == 0

    printed = capsys.readouterr().out
    asked = re.findall(r"Question (\d) of 6", printed)
    assert asked == ["1", "2", "3", "4", "5"]
    assert "No reliable question for “Python” at level 2" in printed
    assert re.search(r"Python: \d/2, too few questions to tell", printed)


def test_sends_the_model_nothing_from_the_cv_or_the_ad(tmp_path):
    run(tmp_path, ["1"] * 6 + [""])

    everything = " ".join(sent)
    assert "Camille" not in everything and "secret project" not in everything
    assert "Secretive" not in everything and "Analyst" not in everything


def test_a_question_reported_as_wrong_leaves_the_bank(tmp_path):
    run(tmp_path, ["1"] * 6 + ["2", ""])

    rows = json.loads((tmp_path / "bank.json").read_text(encoding="utf-8"))
    assert [row["reported"] for row in rows] == [False, True, False, False, False, False]


def test_explains_a_missing_key(tmp_path, capsys):
    def no_key(provider, **options):
        raise LlmNotReady("GROQ_API_KEY")

    assert run(tmp_path, [], connect=no_key) == 1
    assert "GROQ_API_KEY" in capsys.readouterr().out


def out_of_quota_after(count):
    """Fake models whose writer has no quota left after `count` questions."""

    def connect(provider, **options):
        made = fake_connect(provider, **options)
        if "model" in options:
            return made

        def write(prompt):
            if len(sent) >= count:
                raise LlmQuota("requests per day")
            return made(prompt)

        return write

    return connect


def test_stops_with_what_it_has_when_the_quota_is_used_up(tmp_path, capsys):
    assert run(tmp_path, ["1"] * 2 + [""], connect=out_of_quota_after(2)) == 0

    printed = capsys.readouterr().out
    assert printed.count("daily limit") == 1
    assert "Question 2 of 6" in printed and "Question 3 of 6" not in printed
    assert "No reliable question" not in printed and "Python: " in printed


def test_says_so_when_there_is_no_quota_at_all(tmp_path, capsys):
    assert run(tmp_path, [], connect=out_of_quota_after(0)) == 1

    assert "daily limit" in capsys.readouterr().out


def test_a_second_reader_of_another_family_is_asked_slowly_for_advanced_questions(tmp_path):
    run(tmp_path, ["1"] * 6 + [""])

    [critic] = [options for options in clients if options.get("schema") == CRITIC_SCHEMA]
    assert critic["model"] == "qwen/qwen3.8-27b" and critic["min_interval"] == 45
    assert critic["options"]["max_completion_tokens"] == 900


def test_ollama_has_no_second_reader(tmp_path):
    assert run(tmp_path, ["1"] * 6 + [""], extra=["--llm", "ollama"]) == 0

    assert not [options for options in clients if options.get("schema") == CRITIC_SCHEMA]


def test_keeps_several_questions_a_level_before_reusing_them(tmp_path):
    run(tmp_path, ["1"] * 3 + [""], experience=PYTHON_ONLY, extra=["--per-level", "2"])
    run(tmp_path, ["1"] * 3 + [""], experience=PYTHON_ONLY, extra=["--per-level", "2"])
    assert len(sent) == 3  # the second quiz wrote three more

    run(tmp_path, ["1"] * 3 + [""], experience=PYTHON_ONLY, extra=["--per-level", "2"])
    assert sent == []
    assert len(json.loads((tmp_path / "bank.json").read_text(encoding="utf-8"))) == 6


@pytest.mark.parametrize("asked, expected", [(None, 3), ("5", 5), ("0", 1), ("many", 3)])
def test_the_number_of_questions_a_level_comes_from_the_settings(
    tmp_path, monkeypatch, asked, expected
):
    if asked is None:
        monkeypatch.delenv("QUIZ_QUESTIONS_PER_LEVEL", raising=False)
    else:
        monkeypatch.setenv("QUIZ_QUESTIONS_PER_LEVEL", asked)

    assert questions_per_level(tmp_path / "no .env here") == expected
