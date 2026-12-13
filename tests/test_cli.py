"""The command line, with stand-ins for the models."""

import re

import numpy as np
import pytest
from docx import Document as WordDocument

from core.cli import main
from core.extraction import Skill
from core.llm import LlmNotReady

CV = [
    "Camille Exemple",
    "camille.exemple@example.com",
    "Experience",
    "Data analyst, 2023 - 2024",
    "• Built 12 dashboards with Python and SQL",
    "Skills",
    "Python, SQL",
]
AD = """Data analyst
We need Python, SQL and Docker.
3 years of experience required.
"""


class FakeFinder:
    NAMES = ("Python", "SQL", "Docker")

    def find(self, text, listed=""):
        where = f"{text}\n{listed}".lower()
        return [Skill(n, f"known:{n}", n, 1.0) for n in self.NAMES if n.lower() in where]


class FakeEmbedder:
    def queries(self, texts):
        return np.ones((len(texts), 2), dtype=np.float32) / np.sqrt(2)

    passages = queries


def fake_models():
    return FakeFinder(), FakeEmbedder(), None


def files(tmp_path):
    word = WordDocument()
    for line in CV:
        word.add_paragraph(line)
    word.save(tmp_path / "cv.docx")
    (tmp_path / "ad.txt").write_text(AD, encoding="utf-8")
    return str(tmp_path / "cv.docx"), str(tmp_path / "ad.txt")


def test_prints_the_cv_score_and_what_to_fix(tmp_path, capsys):
    cv, _ = files(tmp_path)

    assert main([cv, "--lang", "en"], load=fake_models) == 0

    printed = capsys.readouterr().out
    assert "CV score:" in printed and "/100" in printed
    assert "No phone number found" in printed
    assert "Match" not in printed


def test_compares_the_cv_with_an_ad(tmp_path, capsys):
    cv, ad = files(tmp_path)

    assert main([cv, ad, "--lang", "en"], load=fake_models) == 0

    printed = capsys.readouterr().out
    assert "Match with the ad:" in printed
    assert "Required skills" in printed and "2 of 3" in printed
    assert "Missing: Docker" in printed
    assert "1 year(s) for 3 asked" in printed


class FakeModel:
    def score(self, signals):
        return 50


def test_the_rules_give_the_mark_and_the_model_only_a_reference(tmp_path, capsys):
    cv, ad = files(tmp_path)

    main([cv, ad, "--lang", "en"], load=lambda: (FakeFinder(), FakeEmbedder(), FakeModel()))

    printed = capsys.readouterr().out
    mark = printed.index("Match with the ad: ")
    reference = printed.index("Trained model, for reference: better than 50% of the CV-ad pairs")
    assert mark < reference
    assert "50/100" not in printed


def test_shows_the_points_each_asked_item_earns(tmp_path, capsys):
    cv, ad = files(tmp_path)

    main([cv, ad, "--lang", "en"], load=fake_models)

    match = capsys.readouterr().out.split("Match with the ad: ")[1]
    score = int(match.split("/")[0])
    earned = [int(got) for got in re.findall(r"(\d+)/\d+ {3}", match)]
    assert len(earned) == 3 and sum(earned) == score  # skills, closeness, experience
    degree = next(line for line in match.splitlines() if "Degree" in line)
    assert "not asked" in degree and "/" not in degree


def test_speaks_french_by_default(tmp_path, capsys):
    cv, ad = files(tmp_path)

    main([cv, ad], load=fake_models)

    printed = capsys.readouterr().out
    assert "Note du CV" in printed and "Absentes : Docker" in printed


def test_says_why_a_file_cannot_be_read_without_loading_the_models(tmp_path, capsys):
    path = tmp_path / "cv.pdf"
    path.write_text("not a cv")

    def never():
        raise AssertionError("the models must not be loaded")

    assert main([str(path), "--lang", "en"], load=never) == 1
    assert "neither a PDF nor a Word file" in capsys.readouterr().out


@pytest.mark.parametrize("missing", ["cv", "ad"])
def test_says_so_when_a_file_is_not_there(tmp_path, capsys, missing):
    cv, ad = files(tmp_path)
    paths = {"cv": cv, "ad": ad, missing: str(tmp_path / "nowhere.pdf")}

    assert main([paths["cv"], paths["ad"], "--lang", "en"], load=fake_models) == 1
    assert "not found: " in capsys.readouterr().out.lower()


def fake_connect(reply):
    def connect(provider):
        def complete(prompt):
            if isinstance(reply, Exception):
                raise reply
            return reply

        complete.model = f"{provider}/fake"
        return complete

    return connect


@pytest.mark.parametrize(
    "reply, expected",
    [
        ('{"answers": [true]}', "judged by groq/fake"),
        (ConnectionError("no network"), "did not answer (ConnectionError: no network)"),
    ],
)
def test_says_whether_the_language_model_judged_the_lines(tmp_path, capsys, reply, expected):
    cv, _ = files(tmp_path)

    code = main(
        [cv, "--llm", "groq", "--lang", "en"],
        load=fake_models,
        connect=fake_connect(reply),
        cache=tmp_path / "judge.json",
    )

    printed = capsys.readouterr().out
    assert code == 0 and "CV score:" in printed
    assert expected in printed


def test_explains_a_missing_key_before_loading_the_models(tmp_path, capsys):
    cv, _ = files(tmp_path)

    def no_key(provider):
        raise LlmNotReady("GROQ_API_KEY")

    def never():
        raise AssertionError("the models must not be loaded")

    assert main([cv, "--llm", "groq", "--lang", "en"], load=never, connect=no_key) == 1
    assert "GROQ_API_KEY" in capsys.readouterr().out
