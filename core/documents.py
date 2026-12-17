"""The files a person downloads: a PDF (Typst) and a Word file (python-docx).

The person's text is never made part of a Typst template: it is passed as data (JSON), and Typst
shows a string as it is, so nothing typed can read a file or run code. Both formats use one column
and ordinary headings, so that screening software reads them in order.
"""

import io
import json
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import typst
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Mm, Pt

# Characters that XML (a Word file) refuses, and that have no place in a letter or a CV.
_CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


def clean(text: str) -> str:
    return _CONTROL.sub("", text).replace("\r\n", "\n").replace("\r", "\n")


@dataclass(frozen=True)
class Header:
    """The contact details, from the account: added to the document, never sent to a model."""

    name: str = ""
    email: str = ""
    phone: str = ""
    city: str = ""
    links: list[str] = field(default_factory=list)

    def contacts(self) -> list[str]:
        return [clean(value) for value in (self.city, self.email, self.phone, *self.links) if value]


def paragraphs(body: str) -> list[str]:
    return [part.strip() for part in re.split(r"\n\s*\n", clean(body)) if part.strip()]


def pdf_from(template: str, data: dict) -> bytes:
    with tempfile.TemporaryDirectory() as folder:
        # The root and the package folders are empty: the template can reach no other file.
        source = Path(folder) / "document.typ"
        source.write_text(template, encoding="utf-8")
        return typst.compile(source, format="pdf", root=folder, package_path=folder, package_cache_path=folder,
                             sys_inputs={"data": json.dumps(data, ensure_ascii=False)})


def new_word_document(paper: str, title: str, author: str) -> "Document":
    document = Document()
    section = document.sections[0]
    width, height = (Mm(215.9), Mm(279.4)) if paper == "us-letter" else (Mm(210), Mm(297))
    section.page_width, section.page_height = width, height
    section.left_margin = section.right_margin = Mm(20)
    section.top_margin = section.bottom_margin = Mm(16)
    normal = document.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(10.5)
    document.core_properties.title = clean(title)[:255]
    document.core_properties.author = clean(author)[:255]
    document.core_properties.comments = ""
    return document


def word_bytes(document) -> bytes:
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


# Cover letters --------------------------------------------------------------

_LETTER_TEMPLATE = """
#let data = json(bytes(sys.inputs.data))
#set document(title: data.title, author: data.name)
#set page(paper: data.paper, margin: (x: 22mm, y: 20mm))
#set text(size: 10.5pt, lang: data.lang)
#set par(leading: 0.62em, spacing: 1.15em)

#if data.name != "" { text(size: 17pt, weight: "bold", data.name); linebreak() }
#if data.contacts.len() > 0 { text(size: 9.5pt, data.contacts.join("  ·  ")) }

#v(6mm)
#align(right, data.date)

#text(weight: "bold", data.company)

#text(weight: "bold", data.subject)

#for part in data.body { par(part) }

#if data.name != "" { v(4mm); data.name }
"""


def _letter_data(header: Header, date: str, company: str, title: str, language: str, body: str) -> dict:
    subject = f"Objet : candidature au poste de {title}" if language == "fr" else f"Application for the {title} position"
    return {"name": clean(header.name), "contacts": header.contacts(), "date": clean(date), "company": clean(company),
            "subject": clean(subject), "body": paragraphs(body), "lang": language, "paper": "a4",
            "title": clean(subject)}


def letter_pdf(header: Header, date: str, company: str, title: str, language: str, body: str) -> bytes:
    return pdf_from(_LETTER_TEMPLATE, _letter_data(header, date, company, title, language, body))


def letter_docx(header: Header, date: str, company: str, title: str, language: str, body: str) -> bytes:
    data = _letter_data(header, date, company, title, language, body)
    document = new_word_document(data["paper"], data["title"], data["name"])
    if data["name"]:
        run = document.add_paragraph().add_run(data["name"])
        run.bold, run.font.size = True, Pt(17)
    if data["contacts"]:
        document.add_paragraph("  ·  ".join(data["contacts"]))
    document.add_paragraph(data["date"]).alignment = WD_ALIGN_PARAGRAPH.RIGHT
    document.add_paragraph().add_run(data["company"]).bold = True
    document.add_paragraph().add_run(data["subject"]).bold = True
    for part in data["body"]:
        document.add_paragraph(part)
    if data["name"]:
        document.add_paragraph(data["name"])
    return word_bytes(document)


# CVs -------------------------------------------------------------------------

_RESUME_TEMPLATE = """
#let data = json(bytes(sys.inputs.data))
#set document(title: data.title, author: data.name)
#set page(paper: data.paper, margin: (x: 18mm, y: 15mm))
#set text(size: 10pt, lang: data.lang)
#set par(leading: 0.55em, spacing: 0.62em)

#for item in data.blocks {
  if item.kind == "name" { par(text(size: 18pt, weight: "bold", item.text)) }
  else if item.kind == "headline" { par(text(size: 11.5pt, item.text)) }
  else if item.kind == "contacts" { par(text(size: 9pt, item.text)) }
  else if item.kind == "heading" {
    v(5pt)
    block(below: 4pt, stroke: (bottom: 0.6pt), inset: (bottom: 3pt), width: 100%,
          text(size: 11.5pt, weight: "bold", item.text))
  }
  else if item.kind == "entry" { par(text(weight: "bold", item.text)) }
  else if item.kind == "bullet" { grid(columns: (9pt, 1fr), [•], item.text) }
  else { par(item.text) }
}
"""


def _resume_data(header: Header, blocks: list[tuple[str, str]], language: str, paper: str) -> dict:
    name = clean(header.name)
    return {"blocks": [{"kind": kind, "text": clean(text)} for kind, text in blocks], "lang": language,
            "paper": paper, "name": name, "title": f"CV {name}".strip()}


def resume_pdf(header: Header, blocks: list[tuple[str, str]], language: str, paper: str) -> bytes:
    return pdf_from(_RESUME_TEMPLATE, _resume_data(header, blocks, language, paper))


def resume_docx(header: Header, blocks: list[tuple[str, str]], language: str, paper: str) -> bytes:
    data = _resume_data(header, blocks, language, paper)
    document = new_word_document(paper, data["title"], data["name"])
    sizes = {"name": 18, "headline": 11.5, "contacts": 9, "heading": 11.5}
    for block in data["blocks"]:
        kind, text = block["kind"], block["text"]
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.space_after = Pt(1.5)
        if kind == "bullet":
            # A typed bullet, not a list style: any reader, and screening software, sees it.
            paragraph.paragraph_format.left_indent = Mm(5)
            paragraph.paragraph_format.first_line_indent = Mm(-3.5)
            text = f"• {text}"
        if kind == "heading":
            paragraph.paragraph_format.space_before = Pt(8)
        run = paragraph.add_run(text)
        run.bold = kind in ("name", "heading", "entry")
        if kind in sizes:
            run.font.size = Pt(sizes[kind])
    return word_bytes(document)
