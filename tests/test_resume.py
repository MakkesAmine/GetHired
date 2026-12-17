"""A CV written in the app: validated strictly, rendered once, scored and exported from the same lines."""

import pytest
from pydantic import ValidationError

from core.cv_score import experience_items, score_cv
from core.documents import Header, resume_docx, resume_pdf
from core.reading import Document, read_document
from core.resume import Resume, blocks_of, line_checks, score_resume, text_of
from core.sections import split_sections
from tests.test_faithful import finder

HEADER = Header(name="Camille Exemple", email="camille@example.com", phone="20 000 000", city="Tunis",
                links=["https://github.com/camille-exemple"])
LONG = ("Développé des tableaux de bord de suivi des ventes pour la direction commerciale avec Power BI, "
        "en reliant trois sources de données et en automatisant la mise à jour chaque nuit avec Python et SQL")
RESUME = Resume.model_validate({
    "headline": "Analyste de données junior",
    "summary": "Jeune diplômée en science des données, à l'aise avec Python et SQL.",
    "experiences": [{"title": "Analyste stagiaire", "organisation": "Société Exemple", "city": "Tunis",
                     "start": "2025", "end": "2026",
                     "lines": [LONG, "Nettoyé 3000 fiches clients avec Python"]}],
    "education": [{"title": "Diplôme d'ingénieur", "organisation": "École Exemple", "start": "2021", "end": "2026"}],
    "projects": [{"title": "Prévision des ventes", "lines": ["Modélisé les ventes avec scikit-learn sur 3 ans"]}],
    "skills": [{"name": "Langages", "items": ["Python", "SQL"]}, {"name": "Outils", "items": ["Power BI", "Docker"]}],
    "languages": [{"name": "Français", "level": "C1"}, {"name": "Anglais", "level": "B2"}],
    "certifications": ["Certification Exemple, 2025"],
    "interests": "Randonnée",
})


def as_document(text):
    return Document(text, 1, [], scanned=False)


def test_the_text_has_the_headings_the_reader_knows_in_the_order_given():
    text = text_of(blocks_of(RESUME, HEADER, "fr"))

    sections = split_sections(text)
    assert list(sections) == ["header", "profile", "experience", "education", "projects", "skills", "languages",
                              "certifications", "interests"]
    assert "Analyste stagiaire — Société Exemple, Tunis (2025 - 2026)" in sections["experience"]
    assert "• Nettoyé 3000 fiches clients avec Python" in sections["experience"]


def test_english_uses_english_headings():
    text = text_of(blocks_of(RESUME, HEADER, "en"))

    assert "Experience\n" in text and "Education\n" in text and "Compétences" not in text


def test_the_order_of_the_sections_can_be_chosen():
    text = text_of(blocks_of(RESUME, HEADER, "fr", order=("education", "experiences")))

    assert text.index("Formation") < text.index("Expérience professionnelle") and "Compétences" not in text


@pytest.mark.parametrize("kind", ["pdf", "docx"])
def test_an_exported_file_reads_back_the_same(tmp_path, kind):
    make = resume_pdf if kind == "pdf" else resume_docx
    path = tmp_path / f"cv.{kind}"
    path.write_bytes(make(HEADER, blocks_of(RESUME, HEADER, "fr"), "fr", "a4"))

    read = read_document(path)

    written = text_of(blocks_of(RESUME, HEADER, "fr"))
    assert list(split_sections(read.text)) == list(split_sections(written))
    assert experience_items(split_sections(read.text)) == experience_items(split_sections(written))
    assert read.hidden == []
    assert score_cv(read, finder).total == score_cv(as_document(written), finder).total


def test_the_score_is_the_one_of_the_cv_grid_with_the_lines_that_need_work():
    report = score_resume(RESUME, HEADER, "fr", finder)

    assert 0 < report.total <= 100
    checks = line_checks(RESUME)
    assert [c.text for c in checks] == [LONG, "Nettoyé 3000 fiches clients avec Python",
                                        "Modélisé les ventes avec scikit-learn sur 3 ans"]
    assert checks[0].problems == ["no_figure", "too_long"] and checks[1].problems == []


def test_fields_are_one_line_and_free_of_control_characters():
    resume = Resume.model_validate({"headline": "  Data\nanalyst\x00 ", "experiences": [{"lines": ["a\tb\r\nc"]}]})

    assert resume.headline == "Data analyst" and resume.experiences[0].lines == ["a b c"]


@pytest.mark.parametrize(
    "data",
    [
        {"headline": "x" * 201},
        {"experiences": [{"lines": ["x" * 401]}]},
        {"experiences": [{}] * 16},
        {"skills": [{"items": ["a"] * 31}]},
        {"unknown": 1},
        {"experiences": [{"salary": "1"}]},
    ],
)
def test_what_does_not_fit_is_refused(data):
    with pytest.raises(ValidationError):
        Resume.model_validate(data)


def test_a_cv_longer_than_any_real_one_is_refused():
    # Each calculation of the note reads all of it: a huge CV would cost seconds of computer.
    line = "Développé un outil " + "x" * 370
    with pytest.raises(ValidationError, match="too long"):
        Resume.model_validate({"experiences": [{"lines": [line] * 12}] * 8})


def test_an_empty_resume_renders_and_exports():
    empty = Resume()

    assert text_of(blocks_of(empty, Header(), "fr")) == ""
    assert resume_pdf(Header(), blocks_of(empty, Header(), "fr"), "fr", "a4").startswith(b"%PDF")


def test_text_typed_by_a_person_is_never_run_by_the_pdf_engine(tmp_path):
    hostile = Resume.model_validate({"summary": '#read("C:/Windows/win.ini") #import "x.typ" $x$'})
    path = tmp_path / "cv.pdf"
    path.write_bytes(resume_pdf(Header(name="#{panic()}"), blocks_of(hostile, Header(name="#{panic()}"), "en"), "en", "a4"))

    text = read_document(path).text

    assert "#read(" in text and "#{panic()}" in text
