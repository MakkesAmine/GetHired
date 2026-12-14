"""The data sources of the exploration, with what is known about each one (read on 06/12/2026).

Nothing is downloaded from here: download.py reads this list. Each source goes in its own
folder under data/raw/<id>/, next to a MANIFEST.json that records where every file came from.
The downloaded files are untrusted data: they are only ever read, never executed.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class File:
    url: str
    name: str
    size: int | None = None  # expected size in bytes, when the source tells it


@dataclass(frozen=True)
class Source:
    id: str
    title: str
    licence: str  # as stated by the source, or "not stated"
    provenance: str  # what is known and what is not
    use: str  # what we want to learn from it
    files: tuple[File, ...] = ()
    fetcher: str | None = None  # name of a custom fetcher in download.py
    long: bool = False  # slow: only downloaded when asked by name
    repo: str = ""  # for the "github_tree" fetcher: every file of this repository...
    commit: str = ""  # ...as it was at this commit


def hf(repo: str, name: str, size_mb: float | None = None) -> File:
    size = None if size_mb is None else int(size_mb * 1e6)
    return File(f"https://huggingface.co/datasets/{repo}/resolve/main/{name}", name, size)


def github(repo: str, commit: str, path: str, size: int) -> File:
    url = f"https://raw.githubusercontent.com/{repo}/{commit}/{path}"
    return File(url, path.split("/")[-1], size)


AUDIT = "nusratrita/resume-job-benchmark-audit"
AUDIT_COMMIT = "bd227e1762e2e88c55267c7854af5777687a2aa6"

SOURCES: tuple[Source, ...] = (
    Source(
        id="resume-job-fit",
        title="Resume and job description fit (Hugging Face: cnamuangtoun)",
        licence="not stated: the repository has no dataset card",
        provenance="Origin and labelling method not documented. A 2026 preprint reports weak "
        "agreement with a blind relabelling of 150 pairs (kappa 0.324, fit vs no fit).",
        use="Evaluate resume-offer matching: labels No Fit / Potential Fit / Good Fit.",
        files=(hf("cnamuangtoun/resume-job-description-fit", "train.csv", 53.44),
               hf("cnamuangtoun/resume-job-description-fit", "test.csv", 15.18)),
    ),
    Source(
        id="resume-ats-score",
        title="Resume ATS score v1 (Hugging Face: 0xnbk)",
        licence="Apache-2.0 (tag and card)",
        provenance="Derived from resume-job-fit. Scores are computed from semantic similarity, "
        "not annotated by people.",
        use="See what a similarity-derived score adds to the labels of resume-job-fit.",
        files=(hf("0xnbk/resume-ats-score-v1-en", "train.csv", 43.32),
               hf("0xnbk/resume-ats-score-v1-en", "validation.csv", 10.68),
               hf("0xnbk/resume-ats-score-v1-en", "README.md"),
               hf("0xnbk/resume-ats-score-v1-en", "ats_data_fixed_quality_report.json"),
               hf("0xnbk/resume-ats-score-v1-en", "dataset_metadata.json")),
    ),
    Source(
        id="resume-atlas",
        title="Resume Atlas (Hugging Face: ahmedheakl)",
        licence="MIT (tag)",
        provenance="Origin not described on the card. Rows look like sample resumes; some "
        "contain e-mail addresses and phone numbers.",
        use="Resume text: structure, length, language, sections, duplicates, personal data.",
        files=(hf("ahmedheakl/resume-atlas", "train.csv", 53.57),
               hf("ahmedheakl/resume-atlas", "README.md")),
    ),
    Source(
        id="skill-sentences-test",
        title="Skill extraction, sentences with ESCO skills (TechWolf)",
        licence="CC BY 4.0",
        provenance="Job-ad sentences annotated with ESCO v1.1.0 skills (588 sentences).",
        use="Evaluate extraction and linking of skills to ESCO.",
        files=(hf("TechWolf/skill-extraction-techwolf", "test.csv", 0.1),
               hf("TechWolf/skill-extraction-techwolf", "README.md")),
    ),
    Source(
        id="skill-xl",
        title="Skill-XL (TechWolf)",
        licence="CC BY 4.0 (the README is empty)",
        provenance="Method not described.",
        use="Evaluate extraction and linking of skills to ESCO on more sentences.",
        files=(hf("TechWolf/Skill-XL", "development.csv", 1.25),
               hf("TechWolf/Skill-XL", "test.csv", 1.38),
               hf("TechWolf/Skill-XL", "README.md")),
    ),
    Source(
        id="skill-sentences-synthetic",
        title="Synthetic ESCO skill sentences (TechWolf)",
        licence="CC BY 4.0",
        provenance="Synthetic: 10 generated job-ad sentences for 99.5% of the ESCO v1.1.0 skills.",
        use="Train a skill linker (a possible deep-learning part of the project).",
        files=(hf("TechWolf/Synthetic-ESCO-skill-sentences", "dataset.csv", 18.85),
               hf("TechWolf/Synthetic-ESCO-skill-sentences", "README.md")),
    ),
    Source(
        id="skillmatch-1k",
        title="SkillMatch-1K (TechWolf)",
        licence="MIT",
        provenance="2,000 pairs of skills labelled related or not.",
        use="Test whether an embedding model knows which skills are related.",
        files=(hf("TechWolf/SkillMatch-1K", "test.csv", 0.06),
               hf("TechWolf/SkillMatch-1K", "README.md")),
    ),
    Source(
        id="skillspan",
        title="SkillSpan (GitHub: kris927b/SkillSpan)",
        licence="MIT (repository licence)",
        provenance="English job postings, skill and knowledge spans (14.5K sentences in the "
        "paper). Spans are not linked to ESCO codes.",
        use="Evaluate span extraction of skills in real job postings.",
        files=tuple(File(f"https://raw.githubusercontent.com/kris927b/SkillSpan/HEAD/data/json/{n}.json",
                         f"{n}.json") for n in ("train", "dev", "test")),
    ),
    Source(
        id="kompetencer",
        title="Kompetencer, English side (GitHub: jjzha/kompetencer)",
        licence="MIT (repository licence)",
        provenance="391 English job postings with skill and knowledge components; some labels "
        "are distantly supervised with ESCO.",
        use="Second skill-extraction check on real postings.",
        files=(File("https://raw.githubusercontent.com/jjzha/kompetencer/HEAD/data/1_en_train.tsv",
                    "1_en_train.tsv"),),
    ),
    Source(
        id="green-skills",
        title="Skill Extraction Green (Zenodo 17935615, adapted release of 2025-12-15)",
        licence="CC BY 4.0 (Zenodo record)",
        provenance="Job postings with Skill and Occupation annotations.",
        use="Third skill-extraction check, and occupation mentions.",
        files=tuple(File(f"https://zenodo.org/records/17935615/files/{n}.json?download=1", f"{n}.json")
                    for n in ("train", "validation", "test")),
    ),
    Source(
        id="job-listings-olivergn",
        title="Job listings (Hugging Face: OliverGN)",
        licence="Apache-2.0 (tag)",
        provenance="Origin not described.",
        use="Small set of English job listings: text length, structure.",
        files=(hf("OliverGN/job_listings", "job_listings_full.csv", 3.6),),
    ),
    Source(
        id="linkedin-postings",
        title="LinkedIn job postings (Hugging Face: xanderios)",
        licence="MIT (tag); the origin of the postings is not described",
        provenance="Mirror of a public LinkedIn postings collection; provenance and the rights "
        "of the original postings are not verified. Analysis only, never republished.",
        use="Real English job postings with full text: skills, seniority, structure.",
        files=(hf("xanderios/linkedin-job-postings", "job_postings.csv", 134.8),),
    ),
    Source(
        id="france-travail-offers",
        title="France Travail job offers, January to June 2026 (Hugging Face: France-Travail-ML)",
        licence="Apache-2.0 (card header only: the README has no text)",
        provenance="601,213 French offers in the format of the France Travail API. The API itself "
        "is suspended (data.gouv.fr notice of 2026-10-20: mass automated use by AI products that "
        "ignored its licence). That this Hugging Face organisation is the official publisher is "
        "NOT verified. The data has contact fields (names, e-mails, phones): they are never "
        "read in the analysis. Analysis only, never republished.",
        use="The only large French job-offer corpus with full text and structured skills (ROME).",
        files=(hf("France-Travail-ML/Offres-Emplois-JAN-26-JUIN-26-RAW", "train-00000-of-00002.parquet", 180.0),
               hf("France-Travail-ML/Offres-Emplois-JAN-26-JUIN-26-RAW", "train-00001-of-00002.parquet", 186.2)),
    ),
    Source(
        id="arbeitnow-jobs",
        title="Arbeitnow job board API (free, no key)",
        licence="No licence: terms in the API reply: free public API, do not abuse, link back to "
        "the site, commercial use needs a fee agreed with the owner",
        provenance="Offers published by companies through applicant-tracking systems; full "
        "descriptions are returned. A few pages are read, one request every 2 seconds.",
        use="Real European job offers with full text, English and German mostly (to be checked).",
        fetcher="arbeitnow",
    ),
    Source(
        id="esco",
        title="ESCO v1.2.1 skills and occupations (official web API)",
        licence="Free reuse for any purpose; statement required: 'This service uses the ESCO "
        "classification of the European Commission.' A modified version must be marked as such.",
        provenance="Read from ec.europa.eu/esco/api with selectedVersion=v1.2.1 (the API serves "
        "v1.0 by default: 13,485 skills; v1.2.1 has 13,939 skills and 3,039 occupations). "
        "Labels, alternative labels and descriptions are kept in English, French and Arabic.",
        use="The skills referential: labels, synonyms, descriptions, types.",
        fetcher="esco",
    ),
    Source(
        id="esco-relations",
        title="ESCO v1.2.1 occupation to skill relations (official web API)",
        licence="Same as esco",
        provenance="One request per occupation (3,039), 0.4 s apart: about 25 minutes.",
        use="Which skills are essential or optional for each occupation.",
        fetcher="esco_relations",
        long=True,
    ),
    Source(
        id="human-labels-audit",
        title="Human labels on resume-job-fit pairs (benchmark audit, Rita 2026)",
        licence="MIT (the repository's LICENSE); the paper is CC BY 4.0",
        provenance="150 test pairs relabelled without seeing the dataset label by the author, 40 "
        "of them by a second person; IDs only, no text. Preprint, not peer reviewed "
        "(doi 10.21203/rs.3.rs-11697563/v1).",
        use="Check the matching score against human judgments.",
        files=(
            github(AUDIT, AUDIT_COMMIT, "release/labels/author_labels.csv", 7030),
            github(AUDIT, AUDIT_COMMIT, "release/labels/second_annotator_labels.csv", 1542),
            github(AUDIT, AUDIT_COMMIT, "release/labels/self_check_labels.csv", 1278),
        ),
    ),
    Source(
        id="vacancy-resume-matching",
        title="Vacancy-resume matching with recruiter rankings (Vanetik and Kogan, 2023)",
        licence="GPL-3.0 (the repository's LICENSE)",
        provenance="65 anonymised CVs of real people (.docx) and 5 vacancies; two annotators "
        "ranked the vacancies for the first 30 CVs. Information 14(8), 468.",
        use="Private check of CV reading and scores. Never republished, never sent to a model online.",
        fetcher="github_tree",
        repo="NataliaVanetik/vacancy-resume-matching-dataset",
        commit="7ee8f043c6e31ee94cb67f5e60b069901b533adf",
    ),
)
