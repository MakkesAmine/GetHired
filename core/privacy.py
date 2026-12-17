"""Masks the candidate's personal data before a text is sent to a language model.

It works with patterns: the usual forms of an e-mail, link, birth date, street address and phone
number, and the name written at the top of a CV. It is a safety net, not a guarantee.
"""

import re

# Starting only at the start of a word: tried from every letter of a long one, it would be quadratic.
EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
LINK = re.compile(
    r"(?:https?://|www\.)[^\s|]+|\b(?:linkedin|github|gitlab|behance|kaggle|medium)\.com/[^\s|]+",
    re.IGNORECASE,
)
BIRTH_DATE = re.compile(
    r"\b(?:date de naissance|date of birth|birth date|born(?: on)?|n[ée]e? le)\s*:?\s*"
    r"\d{1,2}[/. -](?:\d{1,2}|[a-zéû]+)[/. -]\d{2,4}"
    r"|\b(?:âge|age)\s*:\s*\d{2}(?:\s*(?:ans|years old))?",
    re.IGNORECASE,
)
STREET = re.compile(
    r"\b\d{1,4}(?: ?(?:bis|ter))?,? +"
    r"(?:rue|avenue|av\.|boulevard|bd|chemin|impasse|allée|cité|route de|place d[eu]|"
    r"street|road|lane|drive)\b[^\n|]*",
    re.IGNORECASE,
)
POSTCODE = re.compile(
    r"(?:^|(?<=, ))\d{5} +[A-ZÀ-Ý][\w'-]+(?: [A-ZÀ-Ý][\w'-]+)*(?= *(?:$|\||,))", re.MULTILINE
)
PHONE = re.compile(
    r"(?<![\w+/.])(?:"
    r"\+\d{1,3}[ .-]?(?:\(\d{1,4}\)[ .-]?)?\d(?:[ .-]?\d){6,11}"  # international
    r"|\(\d{3}\)[ .-]?\d{3}[ .-]?\d{4}"  # (555) 010-0199
    r"|0\d(?:[ .-]?\d{2}){4}"  # French
    r"|\d{3}[.-]\d{3}[.-]\d{4}"  # 555-010-0199
    r"|[2459]\d[ .]?\d{3}[ .]?\d{3}"  # Tunisian
    r")(?![\w/])"
)
ROUND_AMOUNT = re.compile(r"[2459]\d[ .]?000[ .]?000")  # "25 000 000" is money, not a phone

# A first line made of these words is a title, not a person's name.
TITLE_WORDS = set(
    """about analyst analyste artificielle assistant assistante business chef commercial
    compétences comptable consultant contact curriculum customer cv data de designer
    details developer développeur développeuse director directeur directrice education
    employment engineer engineering enseignant étudiant étudiante experience expérience
    finance formation full head history human infirmier infirmière information informations
    ingénieur ingénieure intelligence intern junior lead learning machine manager marketing
    nurse objective officer personal product professional profil profile project projet
    resources responsable ressources resume résumé sales science scientist senior service
    skills software spécialiste specialist stack stagiaire student summary teacher
    technicien technicienne vitae web work""".split()
)
NAME_WORD = re.compile(r"[A-ZÀ-ÖØ-Þ](?:[A-Za-zÀ-ÖØ-öø-ÿ'’-]+|\.)")


def mask_contacts(text: str) -> str:
    """The patterns only: e-mail, link, birth date, address and phone. No name: on a few lines
    cut from a CV, a company written with capitals would be taken for one."""
    text = EMAIL.sub("[email]", text)
    text = LINK.sub("[link]", text)
    text = BIRTH_DATE.sub("[birth date]", text)
    text = STREET.sub("[address]", text)
    text = POSTCODE.sub("[address]", text)
    return PHONE.sub(_mask_phone, text)


def mask_personal_data(text: str) -> str:
    name = find_name(text)
    text = mask_contacts(text)
    if name:
        for part in name.split():
            if len(part.rstrip(".")) > 2:
                text = re.sub(rf"\b{re.escape(part)}\b", "[name]", text, flags=re.IGNORECASE)
        text = re.sub(r"\[name\](?: \[name\])+", "[name]", text)
    return text


def _mask_phone(match: re.Match) -> str:
    return match[0] if ROUND_AMOUNT.fullmatch(match[0]) else "[phone]"


def find_name(text: str) -> str | None:
    """A CV almost always opens with the candidate's name, sometimes under a title."""
    first_lines = [line.strip() for line in text.splitlines() if line.strip()][:3]
    return next((line for line in first_lines if _looks_like_a_name(line)), None)


def _looks_like_a_name(line: str) -> bool:
    words = line.split()
    return 2 <= len(words) <= 4 and all(
        NAME_WORD.fullmatch(word) and word.lower() not in TITLE_WORDS for word in words
    )
