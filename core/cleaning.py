"""Takes the layout out of a text. Kept apart so it needs no PDF or Word library."""

import html
import re
import unicodedata

BULLETS = "▪▫■□●○◦‣⁃∙➢➤►▶❖◆◇✓✔"


def clean_text(text: str) -> str:
    """Same words, no layout: web codes, odd Unicode forms and invisible characters removed."""
    text = html.unescape(text)
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"\r\n?|[\u2028\u2029]", "\n", text)
    text = re.sub(r"\(cid:\d+\)", "", text)  # glyphs the PDF reader could not decode
    kept = []
    for character in text:
        category = unicodedata.category(character)
        if character == "\n":
            kept.append(character)
        elif category in ("Cf", "Co", "Cn", "Cs"):  # zero-width, icon-font and broken characters
            continue
        elif category == "Cc":
            kept.append(" ")
        else:
            kept.append("•" if character in BULLETS else character)
    lines = [re.sub(r"\s+", " ", line).strip() for line in "".join(kept).split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
