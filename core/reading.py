"""Reads a CV file (PDF or Word) into clean text.

Text that a person cannot see is left out of the analysis and reported: white text on a white
background, tiny text, text placed outside the page, and Word's "hidden" text. Such text is used
to slip keywords past screening software, so it must not raise a score here.

Not detected: PDF text drawn in "invisible" rendering mode, which scanned documents also use for
their legitimate text layer; and, in a Word file that draws a large coloured shape, white text,
because the file does not say which words fall on the shape. A PDF does, and is judged exactly.
"""

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

import pdfplumber
from docx import Document as WordDocument
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from docx.text.run import Run
from pdfplumber.utils import extract_text

from core.cleaning import clean_text

MAX_BYTES = 5_000_000
MAX_PAGES = 10
MAX_UNPACKED_BYTES = 50_000_000
MAX_XML_BYTES = 8_000_000  # a CV's text part is far below 1 MB; parsing more costs memory
MAX_TEXT_CHARACTERS = 60_000  # ten full pages of text
MAX_WORD_CHARACTERS = 200  # no real word, address or link is longer
MIN_FONT_SIZE = 4.0
MIN_READABLE_CHARACTERS = 50  # below this, a PDF is a picture of a CV
# Two letters further apart than this share of the font size belong to two words. A fixed
# distance would glue words together in small or tightly set text, as LaTeX produces.
WORD_SPACING = 0.15

# Two columns are separated by at least this much blank space (in points).
COLUMN_GAP = 14
MIN_COLUMN_LINES = 5
MAX_CROSSING_SHARE = 0.2

DATE_WORDS = re.compile(r"(19|20)\d{2}|\b(present|présent|aujourd|current)", re.IGNORECASE)
FALLBACK_TAG = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
OLD_SHAPES = "{urn:schemas-microsoft-com:vml}"
SHAPE_PROPERTIES = "{http://schemas.microsoft.com/office/word/2010/wordprocessingShape}spPr"
PICTURE = "{http://schemas.openxmlformats.org/drawingml/2006/picture}pic"
POINTS_PER_UNIT = {"pt": 1.0, "in": 72.0, "cm": 28.35, "mm": 2.835, "px": 0.75}
EMU_PER_POINT = 12700
# A drawn shape this large, in points, can hold text.
MIN_AREA_WIDTH, MIN_AREA_HEIGHT = 100, 30
# A stray symbol in white or in a tiny size is a leftover of layout, not a trick.
MIN_HIDDEN_CHARACTERS = 3


class UnreadableDocument(ValueError):
    """The file cannot be analysed. `reason` is a code the interface translates."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class HiddenText:
    reason: str  # "white", "tiny", "off_page" or "hidden"
    text: str


@dataclass(frozen=True)
class Document:
    text: str
    pages: int | None  # None for Word files, which have no fixed pages
    hidden: list[HiddenText]
    scanned: bool


def read_document(path) -> Document:
    """The format is read from the file's content, not from its name."""
    path = Path(path)
    if path.stat().st_size > MAX_BYTES:
        raise UnreadableDocument("too_large")
    with path.open("rb") as file:
        start = file.read(5)
    if start == b"%PDF-":
        return _read_pdf(path)
    if start.startswith(b"PK\x03\x04"):
        return _read_docx(path)
    raise UnreadableDocument("unknown_format")


_LONG_WORD = re.compile(rf"\S{{{MAX_WORD_CHARACTERS}}}(?=\S)")


def _bounded(text: str) -> str:
    """Longer than any CV is refused; a "word" longer than any word is cut, so that no pattern
    that reads it can take minutes."""
    if len(text) > MAX_TEXT_CHARACTERS:
        raise UnreadableDocument("too_long")
    return _LONG_WORD.sub(lambda match: match[0] + " ", text)


def _report(hidden: dict[str, str]) -> list[HiddenText]:
    cleaned = ((reason, clean_text(text)) for reason, text in hidden.items())
    return [
        HiddenText(reason, text)
        for reason, text in cleaned
        if sum(character.isalnum() for character in text) >= MIN_HIDDEN_CHARACTERS
    ]


# PDF


def _read_pdf(path: Path) -> Document:
    try:
        with pdfplumber.open(path) as pdf:
            pages = len(pdf.pages)
            if pages == 0:
                raise UnreadableDocument("damaged")
            if pages > MAX_PAGES:
                raise UnreadableDocument("too_many_pages")
            texts = []
            hidden: dict[str, str] = {}
            for page in pdf.pages:
                text, concealed = _read_page(page)
                texts.append(text)
                if sum(map(len, texts)) > MAX_TEXT_CHARACTERS:
                    raise UnreadableDocument("too_long")
                for reason, words in concealed.items():
                    hidden[reason] = f"{hidden.get(reason, '')}\n{words}"
    except UnreadableDocument:
        raise
    except Exception as error:  # the PDF parser raises many unrelated types on damaged files
        raise UnreadableDocument("damaged") from error
    text = _bounded(clean_text("\n".join(texts)))
    return Document(text, pages, _report(hidden), scanned=len(text) < MIN_READABLE_CHARACTERS)


def _read_page(page) -> tuple[str, dict[str, str]]:
    """The visible text of a page, and the invisible text by reason."""
    coloured = _coloured_areas(page)
    concealed: dict[str, list] = {}
    for char in page.chars:
        reason = _hidden_reason(char, page.bbox, coloured)
        if reason:
            concealed.setdefault(reason, []).append(char)
    visible = page.filter(
        lambda item: item["object_type"] != "char"
        or _hidden_reason(item, page.bbox, coloured) is None
    )
    text = _layout_text(visible.extract_words(x_tolerance_ratio=WORD_SPACING), page.width)
    return text, {
        reason: extract_text(chars, x_tolerance_ratio=WORD_SPACING)
        for reason, chars in concealed.items()
    }


def _hidden_reason(char, page_box, coloured) -> str | None:
    left, top, right, bottom = page_box
    if char["x1"] <= left or char["x0"] >= right or char["bottom"] <= top or char["top"] >= bottom:
        return "off_page"
    if char["size"] < MIN_FONT_SIZE:
        return "tiny"
    if _is_white(char.get("non_stroking_color")):
        x = (char["x0"] + char["x1"]) / 2
        y = (char["top"] + char["bottom"]) / 2
        if not any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1 in coloured):
            return "white"
    return None


def _is_white(colour) -> bool:
    values = colour if isinstance(colour, (list, tuple)) else (colour,)
    if not values or not all(isinstance(value, (int, float)) for value in values):
        return False
    if len(values) == 4:  # CMYK: white is "no ink"
        return all(value <= 0.05 for value in values)
    return len(values) in (1, 3) and all(value >= 0.95 for value in values)


def _coloured_areas(page) -> list[tuple]:
    """Where white text can be read: filled shapes that are not white, and pictures."""
    shapes = [
        shape
        for shape in page.rects + page.curves
        if shape.get("fill") and not _is_white(shape.get("non_stroking_color"))
    ]
    return [(item["x0"], item["top"], item["x1"], item["bottom"]) for item in shapes + page.images]


def _layout_text(words: list[dict], width: float) -> str:
    """Lines from top to bottom; two columns are read one after the other."""
    lines = _group_lines(words)
    gap = _column_gap(lines, width)
    if gap is None:
        return "\n".join(_join(line) for line in _rejoin_bullets(lines))
    output, left, right = [], [], []
    for line in lines:
        if _crosses(line, gap):  # a heading over both columns ends the block above it
            output += left + right + [_join(line)]
            left, right = [], []
            continue
        for side, column in ((left, _before(line, gap)), (right, _after(line, gap))):
            if column:
                side.append(_join(column))
    return "\n".join(output + left + right)


def _group_lines(words: list[dict]) -> list[list[dict]]:
    lines: list[list[dict]] = []
    for word in sorted(words, key=lambda word: (word["bottom"], word["x0"])):
        if lines and word["bottom"] - lines[-1][0]["bottom"] <= 3:
            lines[-1].append(word)
        else:
            lines.append([word])
    return [sorted(line, key=lambda word: word["x0"]) for line in lines]


BULLETS = ("•", "◦", "▪", "‣", "-", "–", "*")


def _rejoin_bullets(lines: list[list[dict]]) -> list[list[dict]]:
    """A bullet cut by the edge of the page goes on, indented under its text: it is one line."""
    joined: list[list[dict]] = []
    indent = None  # where the text of the bullet being read starts
    for line in lines:
        first = line[0]
        if first["text"].startswith(BULLETS):
            indent = line[1]["x0"] if first["text"] in BULLETS and len(line) > 1 else first["x0"] + 4
            joined.append(list(line))
            continue
        close = joined and line[0]["top"] - joined[-1][-1]["bottom"] < 0.9 * (line[0]["bottom"] - line[0]["top"])
        if indent is not None and close and first["x0"] >= indent - 1.5:
            joined[-1] += line
            continue
        indent = None
        joined.append(list(line))
    return joined


def _join(words: list[dict]) -> str:
    return " ".join(word["text"] for word in words)


def _before(line, x):
    return [word for word in line if word["x1"] <= x]


def _after(line, x):
    return [word for word in line if word["x0"] >= x]


def _crosses(line, x) -> bool:
    """True when the line runs through position x without a column-sized blank there."""
    before, after = _before(line, x), _after(line, x)
    if len(before) + len(after) < len(line):
        return True
    return bool(before and after) and after[0]["x0"] - before[-1]["x1"] < COLUMN_GAP


def _column_gap(lines, width: float) -> float | None:
    """The position of the blank strip between two columns, or None for a single column."""
    best = None
    for x in range(int(width * 0.2), int(width * 0.8), 3):
        crossing = sum(_crosses(line, x) for line in lines)
        if crossing > MAX_CROSSING_SHARE * len(lines) or (best and crossing >= best[0]):
            continue
        whole = [line for line in lines if not _crosses(line, x)]
        sides = [
            [_join(column) for line in whole if (column := cut(line, x))]
            for cut in (_before, _after)
        ]
        if all(len(side) >= MIN_COLUMN_LINES and not _is_date_margin(side) for side in sides):
            best = (crossing, x)
    return best[1] if best else None


def _is_date_margin(texts: list[str]) -> bool:
    """Dates set apart in a margin belong to the line beside them, not to a column of their own."""
    dates = sum(len(text) <= 30 and bool(DATE_WORDS.search(text)) for text in texts)
    return dates > 0.6 * len(texts)


# Word


def _read_docx(path: Path) -> Document:
    try:
        with zipfile.ZipFile(path) as archive:
            if sum(member.file_size for member in archive.infolist()) > MAX_UNPACKED_BYTES:
                raise UnreadableDocument("too_large")
            if sum(m.file_size for m in archive.infolist() if m.filename.endswith(".xml")) > MAX_XML_BYTES:
                raise UnreadableDocument("too_long")
            if "word/document.xml" not in archive.namelist():
                raise UnreadableDocument("unknown_format")
        word = WordDocument(str(path))
        headers = [s.header for s in word.sections if not s.header.is_linked_to_previous]
        footers = [s.footer for s in word.sections if not s.footer.is_linked_to_previous]
        blocks = [(h, h._element) for h in headers]
        blocks.append((word._body, word.element.body))
        blocks += [(f, f._element) for f in footers]
        page = word.element.find(qn("w:background"))
        coloured = page is not None and _is_coloured(page.get(qn("w:color"), "white"))
        coloured = coloured or any(_draws_coloured_area(root) for _, root in blocks)

        lines = []
        hidden: dict[str, str] = {}
        for container, root in blocks:
            for element in root.iter(qn("w:p")):
                if any(parent.tag == FALLBACK_TAG for parent in element.iterancestors()):
                    continue  # Word stores each text box twice; this is the old-format copy
                lines.append(_read_paragraph(Paragraph(element, container), hidden, coloured))
                if len(lines) > MAX_TEXT_CHARACTERS:  # even empty lines cost time
                    raise UnreadableDocument("too_long")
    except UnreadableDocument:
        raise
    except Exception as error:
        raise UnreadableDocument("damaged") from error
    text = _bounded(clean_text("\n".join(lines)))
    return Document(text, None, _report(hidden), scanned=not text)


def _is_coloured(colour: str) -> bool:
    """False for white and nearly white, whatever way the file writes it."""
    name = colour.split()[0].lstrip("#").lower() if colour.strip() else "white"
    if len(name) == 3:
        name = "".join(character * 2 for character in name)
    if re.fullmatch(r"[0-9a-f]{6}", name):
        return min(bytes.fromhex(name)) < 0xF2
    return name not in ("white", "window", "none", "auto")


def _points(value: str) -> float | None:
    match = re.fullmatch(r"\s*(\d*\.?\d+)(pt|in|cm|mm|px)\s*", value)
    return float(match[1]) * POINTS_PER_UNIT[match[2]] if match else None


def _is_large(width: float | None, height: float | None) -> bool:
    return bool(width and height) and width >= MIN_AREA_WIDTH and height >= MIN_AREA_HEIGHT


def _old_shape_is_large(shape) -> bool:
    """A shape inside a group may have no size of its own: the group's then counts."""
    while shape is not None:
        style = dict(p.split(":", 1) for p in shape.get("style", "").split(";") if ":" in p)
        width, height = _points(style.get("width", "")), _points(style.get("height", ""))
        if width is not None and height is not None:
            return _is_large(width, height)
        shape = shape.getparent()
    return False


def _draws_coloured_area(root) -> bool:
    """True when something large and coloured is drawn, that white text may be meant to sit on."""
    for element in root.iter():  # the older drawing format of Word
        fill = element.get("fillcolor") if str(element.tag).startswith(OLD_SHAPES) else None
        filled = fill and element.get("filled") not in ("f", "false") and _is_coloured(fill)
        if filled and _old_shape_is_large(element):
            return True
    for frame in root.iter(qn("wp:anchor"), qn("wp:inline")):  # the current one
        extent = frame.find(qn("wp:extent"))
        if extent is None:
            continue
        width, height = (int(extent.get(side, 0)) / EMU_PER_POINT for side in ("cx", "cy"))
        if not _is_large(width, height):
            continue
        if frame.get("behindDoc") == "1" and next(frame.iter(PICTURE), None) is not None:
            return True
        for properties in frame.iter(SHAPE_PROPERTIES):
            for colour in properties.iterfind(f"{qn('a:solidFill')}/*"):
                value = colour.get("val", "")
                if colour.tag == qn("a:srgbClr") and _is_coloured(value):
                    return True
                if colour.tag == qn("a:schemeClr") and value not in ("lt1", "bg1"):
                    return True
    return False


def _read_paragraph(paragraph: Paragraph, hidden: dict[str, str], coloured: bool) -> str:
    """The visible text of one paragraph; invisible runs are added to `hidden`."""
    visible = []
    for element in paragraph._p.iter(qn("w:r")):
        # A text box sits inside a run: its own runs belong to its own paragraphs.
        if next(element.iterancestors(qn("w:p"))) is not paragraph._p:
            continue
        run = Run(element, paragraph)
        text = run.text
        reason = _run_hidden_reason(run, paragraph, coloured) if text.strip() else None
        if reason:
            hidden[reason] = hidden.get(reason, "") + text
        else:
            visible.append(text)
    return "".join(visible)


def _run_hidden_reason(run: Run, paragraph: Paragraph, coloured: bool) -> str | None:
    fonts = [run.font]
    fonts += [style.font for style in (run.style, paragraph.style) if style is not None]

    def setting(read):
        return next((value for font in fonts if (value := read(font)) is not None), None)

    if setting(lambda font: font.hidden):
        return "hidden"
    size = setting(lambda font: font.size)
    if size is not None and size.pt < MIN_FONT_SIZE:
        return "tiny"
    colour = setting(lambda font: font.color.rgb)
    pale = colour is not None and min(bytes.fromhex(str(colour))) >= 0xF2
    if pale and not coloured and not _on_coloured_background(run._r):
        return "white"
    return None


def _on_coloured_background(element) -> bool:
    while element is not None:
        if element.tag == qn("w:txbxContent"):  # a box may have a dark fill of its own
            return True
        for name in ("w:rPr", "w:pPr", "w:tcPr", "w:tblPr"):
            properties = element.find(qn(name))
            if properties is None:
                continue
            shading = properties.find(qn("w:shd"))
            fill = "auto" if shading is None else shading.get(qn("w:fill"), "auto")
            if fill.upper() not in ("AUTO", "FFFFFF"):
                return True
            highlight = properties.find(qn("w:highlight"))
            if highlight is not None and highlight.get(qn("w:val")) not in ("white", "none"):
                return True
            if properties.find(qn("w:tblStyle")) is not None:  # table styles can colour cells
                return True
        element = element.getparent()
    return False
