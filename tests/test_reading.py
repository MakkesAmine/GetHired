"""Reading CV files. Every file is built by the test itself; no real CV is used."""

import zipfile

import pytest
from docx import Document as WordDocument
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Pt, RGBColor
from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from core.reading import UnreadableDocument, clean_text, read_document

WIDTH, HEIGHT = A4
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
BODY = [
    "Experience",
    "Data analyst, 2022 - 2024",
    "Built dashboards with Python and SQL",
    "Education",
    "Engineering degree in computer science",
    "Skills: Python, SQL, Power BI",
]


def make_pdf(tmp_path, draw):
    path = tmp_path / "cv.pdf"
    sheet = canvas.Canvas(str(path), pagesize=A4)
    draw(sheet)
    sheet.save()
    return path


def write_lines(sheet, lines, x=60, y=760, size=11, step=16):
    sheet.setFont("Helvetica", size)
    for line in lines:
        sheet.drawString(x, y, line)
        y -= step


def save_word(tmp_path, word):
    path = tmp_path / "cv.docx"
    word.save(path)
    return path


# PDF


def test_reads_the_text_of_a_pdf(tmp_path):
    document = read_document(make_pdf(tmp_path, lambda sheet: write_lines(sheet, BODY)))

    assert document.text.splitlines() == BODY
    assert document.pages == 1
    assert document.hidden == []
    assert document.scanned is False


def test_words_set_close_together_are_not_glued(tmp_path):
    """LaTeX places words with narrow gaps and no space character."""

    def draw(sheet):
        sheet.setFont("Helvetica", 9)
        x = 60
        for word in ["Built", "reporting", "dashboards", "for", "the", "sales", "team"]:
            sheet.drawString(x, 760, word)
            x += sheet.stringWidth(word, "Helvetica", 9) + 2.4

    text = read_document(make_pdf(tmp_path, draw)).text

    assert text == "Built reporting dashboards for the sales team"


def test_white_text_on_white_is_removed_and_reported(tmp_path):
    def draw(sheet):
        write_lines(sheet, BODY)
        sheet.setFillColorRGB(1, 1, 1)
        write_lines(sheet, ["kubernetes terraform kafka"], y=300)

    document = read_document(make_pdf(tmp_path, draw))

    assert "kubernetes" not in document.text
    assert [(item.reason, item.text) for item in document.hidden] == [
        ("white", "kubernetes terraform kafka")
    ]


def test_white_text_on_a_coloured_band_stays(tmp_path):
    def draw(sheet):
        sheet.setFillColorRGB(0.1, 0.2, 0.5)
        sheet.rect(0, 780, WIDTH, 62, stroke=0, fill=1)
        sheet.setFillColorRGB(1, 1, 1)
        write_lines(sheet, ["Software engineer"], y=805, size=18)
        sheet.setFillColorRGB(0, 0, 0)
        write_lines(sheet, BODY, y=740)

    document = read_document(make_pdf(tmp_path, draw))

    assert "Software engineer" in document.text
    assert document.hidden == []


def test_a_white_background_does_not_make_white_text_visible(tmp_path):
    def draw(sheet):
        sheet.setFillColorRGB(1, 1, 1)
        sheet.rect(0, 0, WIDTH, HEIGHT, stroke=0, fill=1)
        write_lines(sheet, ["kubernetes terraform"], y=300)
        sheet.setFillColorRGB(0, 0, 0)
        write_lines(sheet, BODY)

    document = read_document(make_pdf(tmp_path, draw))

    assert "kubernetes" not in document.text


def test_tiny_text_is_removed(tmp_path):
    def draw(sheet):
        write_lines(sheet, BODY)
        write_lines(sheet, ["kubernetes terraform"], y=300, size=1)

    document = read_document(make_pdf(tmp_path, draw))

    assert "kubernetes" not in document.text
    assert [item.reason for item in document.hidden] == ["tiny"]


def test_text_outside_the_page_is_removed(tmp_path):
    def draw(sheet):
        write_lines(sheet, BODY)
        write_lines(sheet, ["kubernetes terraform"], x=WIDTH + 80, y=300)

    document = read_document(make_pdf(tmp_path, draw))

    assert "kubernetes" not in document.text
    assert [item.reason for item in document.hidden] == ["off_page"]


def test_two_columns_are_read_one_after_the_other(tmp_path):
    left = ["Skills", "Python", "SQL", "Docker", "Languages", "French", "English"]
    right = [
        "Experience",
        "Data analyst at a retail company",
        "Built weekly sales dashboards",
        "Automated the monthly reporting",
        "Education",
        "Engineering degree in computing",
        "Graduated with honours",
    ]

    def draw(sheet):
        write_lines(sheet, ["A header that runs across the whole width of this page"], y=800, size=16)
        write_lines(sheet, left, x=50, y=740)
        write_lines(sheet, right, x=260, y=740)

    document = read_document(make_pdf(tmp_path, draw))

    assert document.text.splitlines() == [
        "A header that runs across the whole width of this page",
        *left,
        *right,
    ]


def test_right_aligned_dates_stay_on_their_line(tmp_path):
    def draw(sheet):
        sheet.setFont("Helvetica", 11)
        y = 760
        for number in range(6):
            sheet.drawString(60, y, f"Analyst position {number}")
            sheet.drawRightString(WIDTH - 60, y, "2021 - 2023")
            sheet.drawString(60, y - 16, "Built dashboards")
            y -= 40

    lines = read_document(make_pdf(tmp_path, draw)).text.splitlines()

    assert lines[0] == "Analyst position 0 2021 - 2023"
    assert lines[1] == "Built dashboards"


def test_dates_in_a_left_margin_stay_on_their_line(tmp_path):
    def draw(sheet):
        sheet.setFont("Helvetica", 11)
        y = 760
        for number in range(6):
            sheet.drawString(50, y, "2021 - 2023")
            sheet.drawString(200, y, f"Analyst position {number}")
            sheet.drawString(200, y - 16, "Built dashboards")
            y -= 40

    lines = read_document(make_pdf(tmp_path, draw)).text.splitlines()

    assert lines[0] == "2021 - 2023 Analyst position 0"


def test_a_page_that_is_only_a_picture_is_reported_as_scanned(tmp_path):
    def draw(sheet):
        picture = ImageReader(Image.new("RGB", (200, 300), "gray"))
        sheet.drawImage(picture, 0, 0, WIDTH, HEIGHT)

    document = read_document(make_pdf(tmp_path, draw))

    assert document.scanned is True
    assert document.text == ""


# Word


def test_reads_the_header_paragraphs_and_tables_of_a_docx_in_order(tmp_path):
    word = WordDocument()
    word.sections[0].header.paragraphs[0].text = "Software engineer"
    word.add_paragraph("Experience")
    table = word.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "2022 - 2024"
    table.cell(0, 1).text = "Built dashboards with Python"
    word.add_paragraph("Skills: SQL")

    document = read_document(save_word(tmp_path, word))

    assert document.text.splitlines() == [
        "Software engineer",
        "Experience",
        "2022 - 2024",
        "Built dashboards with Python",
        "Skills: SQL",
    ]
    assert document.pages is None
    assert document.scanned is False


def test_reads_the_text_of_a_box_once(tmp_path):
    word = WordDocument()
    box = parse_xml(
        f'<w:r {nsdecls("w")} xmlns:v="urn:schemas-microsoft-com:vml">'
        "<w:pict><v:shape><v:textbox><w:txbxContent>"
        "<w:p><w:r><w:t>Skills written in a box</w:t></w:r></w:p>"
        "</w:txbxContent></v:textbox></v:shape></w:pict></w:r>"
    )
    word.add_paragraph("Experience")._p.append(box)

    text = read_document(save_word(tmp_path, word)).text

    assert text.count("Skills written in a box") == 1
    assert "Experience" in text


def test_hidden_white_and_tiny_text_of_a_docx_is_removed(tmp_path):
    word = WordDocument()
    paragraph = word.add_paragraph("Skills: SQL")
    paragraph.add_run(" kubernetes").font.hidden = True
    paragraph.add_run(" terraform").font.color.rgb = WHITE
    paragraph.add_run(" kafka").font.size = Pt(1)

    document = read_document(save_word(tmp_path, word))

    assert document.text == "Skills: SQL"
    assert [(item.reason, item.text) for item in document.hidden] == [
        ("hidden", "kubernetes"),
        ("white", "terraform"),
        ("tiny", "kafka"),
    ]


def test_white_text_in_a_coloured_docx_cell_stays(tmp_path):
    word = WordDocument()
    cell = word.add_table(rows=1, cols=1).cell(0, 0)
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:fill"), "1F3864")
    cell._tc.get_or_add_tcPr().append(shading)
    cell.paragraphs[0].add_run("Software engineer").font.color.rgb = WHITE

    document = read_document(save_word(tmp_path, word))

    assert document.text == "Software engineer"
    assert document.hidden == []


# Refused files


def refused(path):
    with pytest.raises(UnreadableDocument) as error:
        read_document(path)
    return error.value.reason


def test_refuses_what_is_neither_a_pdf_nor_a_docx(tmp_path):
    path = tmp_path / "cv.pdf"
    path.write_text("just some text")

    assert refused(path) == "unknown_format"


def test_refuses_a_damaged_pdf(tmp_path):
    path = tmp_path / "cv.pdf"
    path.write_bytes(b"%PDF-1.4 and nothing that makes sense")

    assert refused(path) == "damaged"


def test_refuses_a_file_over_five_megabytes(tmp_path):
    path = tmp_path / "cv.pdf"
    path.write_bytes(b"%PDF-" + b"0" * 5_000_001)

    assert refused(path) == "too_large"


def test_refuses_more_than_ten_pages(tmp_path):
    def draw(sheet):
        for _ in range(11):
            write_lines(sheet, BODY)
            sheet.showPage()

    assert refused(make_pdf(tmp_path, draw)) == "too_many_pages"


def test_refuses_a_docx_that_unpacks_into_something_huge(tmp_path):
    path = tmp_path / "cv.docx"
    packed = zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED)
    with packed as archive, archive.open("word/document.xml", "w") as member:
        for _ in range(60):
            member.write(b"0" * 1_000_000)

    assert refused(path) == "too_large"


# Cleaning


def test_clean_text_removes_web_codes_invisible_characters_and_layout():
    raw = "Data &amp; AI\u200b   engineer\u00ad\n\n\n\n\ufeff▪ Pyt\u200bhon\u00a0(3\u00a0years)  "

    assert clean_text(raw) == "Data & AI engineer\n\n• Python (3 years)"


def test_clean_text_repairs_ligatures_and_drops_unreadable_glyphs():
    assert clean_text("Certiﬁé (cid:127) ofﬁce \uf095 here") == "Certifié office here"


# White text over drawn shapes, and stray symbols (found on real CVs)


def old_style_shape(width, height, fill="#376d8b"):
    return parse_xml(
        f'<w:r {nsdecls("w")} xmlns:v="urn:schemas-microsoft-com:vml">'
        f'<w:pict><v:group style="position:absolute;width:{width};height:{height}">'
        f'<v:rect fillcolor="{fill}" style="width:4593;height:16845"/></v:group></w:pict></w:r>'
    )


def new_style_shape(width_points, height_points, colour="376D8B"):
    return parse_xml(
        f'<w:r {nsdecls("w", "wp", "a")} '
        'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape">'
        '<w:drawing><wp:anchor behindDoc="1">'
        f'<wp:extent cx="{width_points * 12700}" cy="{height_points * 12700}"/>'
        "<a:graphic><a:graphicData><wps:wsp><wps:spPr>"
        f'<a:solidFill><a:srgbClr val="{colour}"/></a:solidFill>'
        "</wps:spPr></wps:wsp></a:graphicData></a:graphic></wp:anchor></w:drawing></w:r>"
    )


def word_with_white_words(shape=None):
    word = WordDocument()
    first = word.add_paragraph("Experience")
    if shape is not None:
        first._p.append(shape)
    word.add_paragraph().add_run("Kubernetes and Terraform").font.color.rgb = WHITE
    return word


@pytest.mark.parametrize(
    "shape", [old_style_shape("229pt", "842pt"), new_style_shape(230, 842)], ids=["old", "new"]
)
def test_white_text_is_not_accused_when_a_large_coloured_shape_is_drawn(tmp_path, shape):
    document = read_document(save_word(tmp_path, word_with_white_words(shape)))

    assert document.hidden == []
    assert "Kubernetes and Terraform" in document.text


@pytest.mark.parametrize(
    "shape",
    [None, old_style_shape("3pt", "3pt"), new_style_shape(230, 842, "FFFFFF")],
    ids=["no shape", "a small dot", "a white shape"],
)
def test_a_dot_or_a_white_shape_does_not_excuse_white_text(tmp_path, shape):
    document = read_document(save_word(tmp_path, word_with_white_words(shape)))

    assert [item.reason for item in document.hidden] == ["white"]
    assert "Kubernetes" not in document.text


def test_a_stray_tiny_symbol_is_not_reported_as_cheating(tmp_path):
    word = WordDocument()
    word.add_paragraph("Experience").add_run(" . ").font.size = Pt(1)

    document = read_document(save_word(tmp_path, word))

    assert document.hidden == []
    assert document.text == "Experience"
