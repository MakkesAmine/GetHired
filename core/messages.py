"""What the candidate reads when points are lost, in French and in English."""

CV_ADVICE = {
    "text": {
        "fr": "Aucun texte n'est lisible : ton CV est une image. Exporte-le en PDF depuis ton "
        "traitement de texte, sinon les logiciels de recrutement ne le liront pas.",
        "en": "No text can be read: your CV is a picture. Export it as a PDF from your text "
        "editor, or recruitment software will not read it.",
    },
    "hidden_text": {
        "fr": "Du texte invisible a été trouvé ({reasons}). Il n'est pas pris en compte, et les "
        "recruteurs le considèrent comme une tricherie : supprime-le.",
        "en": "Invisible text was found ({reasons}). It is not counted, and recruiters treat it "
        "as cheating: remove it.",
    },
    "length": {
        "fr": "Ton CV fait {pages} pages. Vise une page, deux au maximum.",
        "en": "Your CV is {pages} pages long. Aim for one page, two at most.",
    },
    "experience_section": {
        "fr": "Ajoute une section « Expérience », sous ce titre, avec tes postes et tes stages. "
        "Sans expérience, des projets détaillés comptent en partie.",
        "en": "Add a section titled “Experience” with your jobs and internships. Without any, "
        "detailed projects count in part.",
    },
    "education_section": {
        "fr": "Ajoute une section « Formation » avec tes diplômes et leurs années.",
        "en": "Add a section titled “Education” with your degrees and their years.",
    },
    "skills_section": {
        "fr": "Ajoute une section « Compétences » : c'est la première chose qu'un logiciel "
        "de recrutement cherche.",
        "en": "Add a section titled “Skills”: it is the first thing recruitment software "
        "looks for.",
    },
    "email": {
        "fr": "Aucune adresse e-mail trouvée : mets-la en haut de ton CV.",
        "en": "No e-mail address found: put it at the top of your CV.",
    },
    "phone": {
        "fr": "Aucun numéro de téléphone trouvé : ajoute-le à côté de ton e-mail.",
        "en": "No phone number found: add it next to your e-mail.",
    },
    "dates": {
        "fr": "Tes expériences n'ont pas de dates lisibles. Écris-les ainsi : 2022 - 2024.",
        "en": "Your experience has no readable dates. Write them like this: 2022 - 2024.",
    },
    "chronology": {
        "fr": "Range tes expériences de la plus récente à la plus ancienne, avec leurs dates.",
        "en": "Order your experience from the most recent to the oldest, with its dates.",
    },
    "action_verbs": {
        "fr": "{share} % de tes lignes d'expérience commencent par une action. Commence-les par "
        "« Développé », « Réduit », « Organisé »…",
        "en": "{share}% of your experience lines start with an action. Start them with "
        "“Built”, “Reduced”, “Organised”…",
    },
    "quantified": {
        "fr": "{share} % de tes lignes d'expérience donnent un résultat concret. Ajoute des "
        "chiffres vrais : combien, en combien de temps, quel gain.",
        "en": "{share}% of your experience lines give a concrete result. Add true figures: how "
        "many, how fast, what was gained.",
    },
    "skill_count": {
        "fr": "Nombre de compétences reconnues : {found}. Nomme précisément les outils et les "
        "savoir-faire que tu maîtrises.",
        "en": "Skills recognised: {found}. Name precisely the tools and know-how you master.",
    },
    "skills_proven": {
        "fr": "Compétences listées que tes expériences montrent : {proven} sur {listed}. Dis où "
        "tu as utilisé les autres.",
        "en": "Listed skills that your experience shows: {proven} of {listed}. Say where you "
        "used the others.",
    },
    "short_sentences": {
        "fr": "Certaines lignes sont trop longues (plus de 30 mots). Un fait par ligne.",
        "en": "Some lines are too long (over 30 words). One fact per line.",
    },
    "varied_verbs": {
        "fr": "Tes lignes commencent souvent par le même mot. Varie les verbes.",
        "en": "Your lines often start with the same word. Vary your verbs.",
    },
    "one_language": {
        "fr": "Ton CV mélange le français et l'anglais. Choisis la langue de l'offre.",
        "en": "Your CV mixes French and English. Pick the language of the job ad.",
    },
}

HIDDEN_REASONS = {
    "white": {"fr": "texte blanc", "en": "white text"},
    "tiny": {"fr": "caractères minuscules", "en": "tiny characters"},
    "off_page": {"fr": "texte hors de la page", "en": "text outside the page"},
    "hidden": {"fr": "texte masqué", "en": "hidden text"},
}


CATEGORIES = {
    "readability": {"fr": "Lisible par un logiciel", "en": "Readable by software"},
    "structure": {"fr": "Structure", "en": "Structure"},
    "achievements": {"fr": "Réalisations", "en": "Achievements"},
    "skills": {"fr": "Compétences", "en": "Skills"},
    "language": {"fr": "Langue", "en": "Writing"},
}

UNREADABLE = {
    "too_large": {"fr": "Le fichier dépasse 5 Mo.", "en": "The file is over 5 MB."},
    "too_many_pages": {"fr": "Le fichier a plus de 10 pages.", "en": "The file is over 10 pages."},
    "unknown_format": {
        "fr": "Ce fichier n'est ni un PDF ni un document Word.",
        "en": "This file is neither a PDF nor a Word file.",
    },
    "damaged": {
        "fr": "Le fichier est abîmé ou protégé par un mot de passe.",
        "en": "The file is damaged or protected by a password.",
    },
}

LANGUAGE_MODEL = {
    "used": {
        "fr": "Les résultats concrets ont été jugés par {model} (données personnelles masquées).",
        "en": "Concrete results were judged by {model} (personal data masked).",
    },
    "failed": {
        "fr": "Le modèle de langage n'a pas répondu ({error}) : les chiffres ont été comptés à "
        "sa place.",
        "en": "The language model did not answer ({error}): figures were counted instead.",
    },
    "no_key": {
        "fr": "Il manque {name} dans le fichier .env (voir .env.example).",
        "en": "{name} is missing from the .env file (see .env.example).",
    },
}

NOT_FOUND = {"fr": "Fichier introuvable : {path}", "en": "File not found: {path}"}

REPORT = {
    "fr": {
        "cv_score": "Note du CV : {score}/100",
        "to_fix": "À améliorer, du plus important au moins important :",
        "match": "Correspondance avec l'offre : {score}/100",
        "match_rank": "Correspondance avec l'offre, selon le modèle : mieux que {score} % des "
        "paires CV-offre étudiées",
        "by_rules": "Selon les règles fixes : {score}/100",
        "meaning_note": "La note dit à quel point le CV répond au texte de l'offre, pas les "
        "chances d'être embauché.",
        "required_skills": "Compétences demandées",
        "optional_skills": "Compétences souhaitées",
        "meaning": "Proximité du texte",
        "experience": "Expérience",
        "degree": "Diplôme",
        "languages": "Langues et permis",
        "of": "{found} sur {asked}",
        "missing": "Absentes : {names}",
        "not_asked": "pas demandé",
        "levels": ("faible", "moyenne", "forte"),
        "years": "{have} an(s) pour {asked} demandés",
        "enough": "suffisant",
        "not_enough": "en dessous de la demande",
        "raises": "fait monter la note",
        "lowers": "fait baisser la note",
    },
    "en": {
        "cv_score": "CV score: {score}/100",
        "to_fix": "To fix, the most important first:",
        "match": "Match with the ad: {score}/100",
        "match_rank": "Match with the ad, by the model: better than {score}% of the CV-ad pairs "
        "studied",
        "by_rules": "Fixed rules: {score}/100",
        "meaning_note": "The score says how well the CV answers the text of the ad, not the "
        "chances of being hired.",
        "required_skills": "Required skills",
        "optional_skills": "Welcome skills",
        "meaning": "Closeness of the text",
        "experience": "Experience",
        "degree": "Degree",
        "languages": "Languages and licence",
        "of": "{found} of {asked}",
        "missing": "Missing: {names}",
        "not_asked": "not asked",
        "levels": ("low", "medium", "high"),
        "years": "{have} year(s) for {asked} asked",
        "enough": "enough",
        "not_enough": "below what is asked",
        "raises": "raises the score",
        "lowers": "lowers the score",
    },
}


def cv_advice(rule: str, language: str, values: dict) -> str:
    if "reasons" in values:
        values = {
            **values,
            "reasons": ", ".join(HIDDEN_REASONS[r][language] for r in values["reasons"]),
        }
    return CV_ADVICE[rule][language].format(**values)
