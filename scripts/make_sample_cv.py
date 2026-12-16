"""Makes the two sample CVs of the home page: "try with an example CV". The person on them does not exist.

    .venv/Scripts/python.exe scripts/make_sample_cv.py

The weaknesses are on purpose (no figures in the experience, no phone): the example shows what the score
looks like and what the corrections say.
"""

from pathlib import Path

from docx import Document

TARGET = Path(__file__).resolve().parent.parent / "web" / "public"

# (style, text): "h" is a section title, "p" a line.
SAMPLES = {
    "fr": [
        ("t", "Camille Exemple"),
        ("p", "CV d'exemple : personne fictive"),
        ("p", "Data analyst junior · camille@example.com"),
        ("h", "Expérience"),
        ("p", "Stage data analyst, Société Exemple, 2025"),
        ("p", "Construction de tableaux de bord avec Python, SQL et Pandas."),
        ("p", "Automatisation de rapports hebdomadaires."),
        ("p", "Projet de fin d'études : prévision de la demande avec une régression, versionné avec Git."),
        ("h", "Formation"),
        ("p", "Diplôme d'ingénieur en data science, École Exemple, 2026"),
        ("h", "Compétences"),
        ("p", "Python, SQL, Pandas, Git, Docker, Power BI, Excel"),
        ("h", "Langues"),
        ("p", "Français, anglais"),
    ],
    "en": [
        ("t", "Camille Example"),
        ("p", "Sample CV: a person who does not exist"),
        ("p", "Junior data analyst · camille@example.com"),
        ("h", "Experience"),
        ("p", "Data analyst intern, Example Company, 2025"),
        ("p", "Built dashboards with Python, SQL and Pandas."),
        ("p", "Automated weekly reports."),
        ("p", "Final-year project: demand forecasting with a regression model, versioned with Git."),
        ("h", "Education"),
        ("p", "Engineering degree in data science, Example School, 2026"),
        ("h", "Skills"),
        ("p", "Python, SQL, Pandas, Git, Docker, Power BI, Excel"),
        ("h", "Languages"),
        ("p", "French, English"),
    ],
}


def main() -> None:
    TARGET.mkdir(exist_ok=True)
    for language, lines in SAMPLES.items():
        document = Document()
        for style, text in lines:
            if style == "t":
                document.add_heading(text, level=0)
            elif style == "h":
                document.add_heading(text, level=1)
            else:
                document.add_paragraph(text)
        target = TARGET / f"sample-cv-{language}.docx"
        document.save(target)
        print(target.name, target.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
