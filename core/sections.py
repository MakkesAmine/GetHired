"""Cuts a CV into its sections, from the headings people usually write in French and English.

It needs the document's line breaks, so it works on uploaded files, not on the flattened CV
texts of the public datasets.
"""

import re
import unicodedata

_HEADINGS = {
    "profile": """profile; profil; summary; professional summary; career summary;
        executive summary; professional profile; summary of qualifications; about me; a propos;
        a propos de moi; objective; career objective; objectif; profil professionnel""",
    "experience": """experience; experiences; work experience; professional experience;
        relevant experience; employment history; work history; employment; career history;
        experience professionnelle; experiences professionnelles; parcours professionnel;
        internships; stages; experience and internships; experience summary;
        relevant experience summary; responsibilities and experience;
        experience and participated projects; working experience""",
    "education": """education; education and training; academic background;
        academic qualifications; formation; formations; formation academique;
        parcours academique; etudes; diplomes; formation et diplomes; education and courses""",
    "skills": """skills; technical skills; key skills; core skills; hard skills; soft skills;
        skills and abilities; skill highlights; highlights; competencies; core competencies;
        areas of expertise; expertise; technologies; competences; competences techniques;
        competences cles; savoir faire; outils; professional skills; skills summary;
        skills and expertise; programming languages; langages de programmation;
        competences professionnelles""",
    "languages": """languages; langues; language skills; competences linguistiques;
        spoken languages; languages knowledge""",
    "projects": """projects; key projects; personal projects; academic projects; projets;
        projets personnels; projets academiques; realisations""",
    "certifications": """certifications; certification; certificates; certificats;
        licenses and certifications; certifications and licenses""",
    "interests": """interests; hobbies; hobbies and interests; interests and hobbies;
        activities; centres d'interet; centre d'interet; loisirs""",
}


# "Languages: Python, Java" lists skills: the spoken languages are the ones that are named.
_SPOKEN = re.compile(r"\b(?:french|english|arabic|german|spanish|italian|chinese|portuguese|russian|turkish|"
                     r"dutch|japanese|francais|anglais|arabe|allemand|espagnol|italien|native|bilingual|mother tongue)\b")


def plain_words(line: str) -> str:
    """Lower case, no accents, no punctuation: "— EXPÉRIENCES :" becomes "experiences"."""
    decomposed = unicodedata.normalize("NFD", line.lower().replace("’", "'").replace("&", " and "))
    letters = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z']+", " ", letters).split())


_SECTION_OF = {
    plain_words(title): section
    for section, titles in _HEADINGS.items()
    for title in titles.split(";")
}


def _heading(line: str) -> str | None:
    if any(character.isdigit() for character in line):
        return None
    return _SECTION_OF.get(plain_words(line))


def split_sections(text: str) -> dict[str, str]:
    """Section name to its text. What comes before the first heading is the "header"."""
    sections: dict[str, list[str]] = {}
    current = "header"
    for line in text.split("\n"):
        if title := _heading(line):
            current = title
            continue
        # "Skills: Java, Spring" files its content without ending the section around it.
        label, colon, content = line.partition(":")
        labelled = colon and content.strip() and not line.lstrip().startswith("•")
        if labelled and (title := _heading(label)):
            if plain_words(label) == "languages" and not _SPOKEN.search(plain_words(content)):
                title = "skills"
            sections.setdefault(title, []).append(content.strip())
            continue
        sections.setdefault(current, []).append(line)
    return {name: body for name, lines in sections.items() if (body := "\n".join(lines).strip())}
