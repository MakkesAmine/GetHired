"""What the candidate reads when points are lost, in French and in English."""

CV_ADVICE = {
    "text": {
        "fr": "Aucun texte n'est lisible : votre CV est une image. Exportez-le en PDF depuis votre "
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
        "fr": "Votre CV fait {pages} pages. Visez une page, deux au maximum.",
        "en": "Your CV is {pages} pages long. Aim for one page, two at most.",
    },
    "experience_section": {
        "fr": "Ajoutez une section « Expérience », sous ce titre, avec vos postes et vos stages. "
        "Sans expérience, des projets détaillés comptent en partie.",
        "en": "Add a section titled “Experience” with your jobs and internships. Without any, "
        "detailed projects count in part.",
    },
    "education_section": {
        "fr": "Ajoutez une section « Formation » avec vos diplômes et leurs années.",
        "en": "Add a section titled “Education” with your degrees and their years.",
    },
    "skills_section": {
        "fr": "Ajoutez une section « Compétences » : c'est la première chose qu'un logiciel "
        "de recrutement cherche.",
        "en": "Add a section titled “Skills”: it is the first thing recruitment software "
        "looks for.",
    },
    "email": {
        "fr": "Aucune adresse e-mail trouvée : mettez-la en haut de votre CV.",
        "en": "No e-mail address found: put it at the top of your CV.",
    },
    "phone": {
        "fr": "Aucun numéro de téléphone trouvé : ajoutez-le à côté de votre e-mail.",
        "en": "No phone number found: add it next to your e-mail.",
    },
    "dates": {
        "fr": "Vos expériences n'ont pas de dates lisibles. Écrivez-les ainsi : 2022 - 2024.",
        "en": "Your experience has no readable dates. Write them like this: 2022 - 2024.",
    },
    "chronology": {
        "fr": "Rangez vos expériences de la plus récente à la plus ancienne, avec leurs dates.",
        "en": "Order your experience from the most recent to the oldest, with its dates.",
    },
    "action_verbs": {
        "fr": "{share} % de vos lignes d'expérience commencent par une action. Commencez-les par "
        "« Développé », « Réduit », « Organisé »…",
        "en": "{share}% of your experience lines start with an action. Start them with "
        "“Built”, “Reduced”, “Organised”…",
    },
    "quantified": {
        "fr": "{share} % de vos lignes d'expérience donnent un résultat concret. Ajoutez des "
        "chiffres vrais : combien, en combien de temps, quel gain.",
        "en": "{share}% of your experience lines give a concrete result. Add true figures: how "
        "many, how fast, what was gained.",
    },
    "skill_count": {
        "fr": "Nombre de compétences reconnues : {found}. Nomme précisément les outils et les "
        "savoir-faire que vous maîtrisez.",
        "en": "Skills recognised: {found}. Name precisely the tools and know-how you master.",
    },
    "skills_proven": {
        "fr": "Compétences listées que vos expériences montrent : {proven} sur {listed}. Dites où "
        "vous avez utilisé les autres.",
        "en": "Listed skills that your experience shows: {proven} of {listed}. Say where you "
        "used the others.",
    },
    "skills_unlisted": {
        "fr": "Listez vos compétences, puis montrez dans vos expériences où vous les avez utilisées.",
        "en": "List your skills, then show in your experience where you used them.",
    },
    "short_sentences": {
        "fr": "Certaines lignes sont trop longues (plus de 30 mots). Un fait par ligne.",
        "en": "Some lines are too long (over 30 words). One fact per line.",
    },
    "varied_verbs": {
        "fr": "Vos lignes commencent souvent par le même mot. Variez les verbes.",
        "en": "Your lines often start with the same word. Vary your verbs.",
    },
    "one_language": {
        "fr": "Votre CV mélange le français et l'anglais. Choisissez la langue de l'offre.",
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
    "too_long": {"fr": "Ce fichier contient bien plus de texte qu'un CV.", "en": "This file holds far more text than a CV."},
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
        "model_rank": "Repère du modèle entraîné : mieux que {score} % des paires CV-offre "
        "étudiées",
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
    },
    "en": {
        "cv_score": "CV score: {score}/100",
        "to_fix": "To fix, the most important first:",
        "match": "Match with the ad: {score}/100",
        "model_rank": "Trained model, for reference: better than {score}% of the CV-ad pairs "
        "studied",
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
    },
}


QUIZ = {
    "fr": {
        "intro": "Compétences demandées par l'offre et présentes dans votre CV : {skills}.\n"
        "{count} questions, 60 secondes chacune. Vous seul voyez le résultat. "
        "Répondez avec 1, 2, 3 ou 4.",
        "preparing": "Préparation de la question suivante…",
        "question": "Question {number} sur {count} : {skill} (niveau {level} sur 3)",
        "level": "niveau {level}",
        "prompt": "Votre réponse (1-4) > ",
        "too_late": "Trop tard : plus de 60 secondes, la réponse n'est pas comptée.",
        "skipped": "Pas de question fiable pour « {skill} » au niveau {level} : elle est passée.",
        "no_skill": "Aucune compétence à la fois demandée par l'offre et montrée par votre CV ne "
        "peut être testée par un QCM.",
        "nothing": "Aucune question n'a pu être préparée.",
        "quota": "La limite gratuite de Groq pour aujourd'hui est atteinte pour au moins un "
        "modèle : certaines questions ne peuvent pas être écrites pour le moment (le quota "
        "revient peu à peu sur 24 heures). Les questions déjà en banque restent posées.",
        "result": "Résultat : {right}/{total}",
        "skill_line": "{skill} : {right}/{asked}, {verdict}",
        "solid": "solide",
        "partial": "à consolider",
        "weak": "à revoir",
        "too_few": "trop peu de questions pour conclure",
        "good": "bonne réponse",
        "review": "à revoir",
        "your": "Ta réponse : {choice}",
        "none": "aucune",
        "right": "Bonne réponse : {choice}",
        "rights": "Deux réponses étaient acceptées : {choice}",
        "report": "Numéro d'une question fausse à retirer (Entrée pour finir) > ",
        "reported": "Question {number} retirée, merci.",
        "limits": "Trois questions donnent une indication, pas une preuve : une question fausse "
        "suffit à faire baisser une compétence.",
        "warning": "Ces questions sont écrites par une IA et ne sont pas vérifiées par une "
        "personne : environ une sur cinq peut être fausse ou ambiguë. Si une réponse vous semble "
        "fausse, signalez le numéro de la question.",
    },
    "en": {
        "intro": "Skills asked by the ad and shown in your CV: {skills}.\n"
        "{count} questions, 60 seconds each. Only you see the result. Answer with 1, 2, 3 or 4.",
        "preparing": "Preparing the next question…",
        "question": "Question {number} of {count}: {skill} (level {level} of 3)",
        "level": "level {level}",
        "prompt": "Your answer (1-4) > ",
        "too_late": "Too late: over 60 seconds, the answer does not count.",
        "skipped": "No reliable question for “{skill}” at level {level}: skipped.",
        "no_skill": "No skill both asked by the ad and shown in your CV can be tested by a "
        "multiple-choice question.",
        "nothing": "No question could be prepared.",
        "quota": "The free daily limit of Groq is reached for at least one model: some "
        "questions cannot be written for now (the quota comes back little by little over 24 "
        "hours). Questions already in the bank are still asked.",
        "result": "Result: {right}/{total}",
        "skill_line": "{skill}: {right}/{asked}, {verdict}",
        "solid": "solid",
        "partial": "to strengthen",
        "weak": "to review",
        "too_few": "too few questions to tell",
        "good": "right",
        "review": "to review",
        "your": "Your answer: {choice}",
        "none": "none",
        "right": "Right answer: {choice}",
        "rights": "Two answers were accepted: {choice}",
        "report": "Number of a wrong question to remove (Enter to finish) > ",
        "reported": "Question {number} removed, thank you.",
        "limits": "Three questions give a hint, not a proof: one wrong question is enough to "
        "lower a skill.",
        "warning": "These questions are written by an AI and not checked by a person: about one "
        "in five may be wrong or ambiguous. If an answer looks wrong, report the number of the "
        "question.",
    },
}


def cv_advice(rule: str, language: str, values: dict) -> str:
    if rule == "skills_proven" and not values.get("listed"):
        rule = "skills_unlisted"  # "0 of 0" says nothing
    if "reasons" in values:
        values = {
            **values,
            "reasons": ", ".join(HIDDEN_REASONS[r][language] for r in values["reasons"]),
        }
    return CV_ADVICE[rule][language].format(**values)
