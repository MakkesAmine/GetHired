"""French sentences from job offers, to measure the skill extractor in French.

  training/.venv/Scripts/python.exe training/french_sample.py           prepare the sentences
  training/.venv/Scripts/python.exe training/french_sample.py --score [file]   measure the model
      against the annotation in data/french-skills/<file> (default: to-check.txt)

Preparing writes data/french-skills/to-check.txt: one sentence per line. The first sentences have no
suggestion, the others show the model's guesses between brackets, for a person to correct. Someone
correcting a suggestion tends to accept it, so the two parts are scored separately: the part without
suggestions is the honest measure. The file stays on this computer (data/ is not published).
Sentences with an e-mail, a phone number or a web address are left out.
"""

from __future__ import annotations

import json
import os
import random
import re
import sys
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["USE_HUB_KERNELS"] = "NO"

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ml.offers import SECTORS, add_texts, drop_duplicate_offers, load_offers
from ml.skills import (
    bootstrap_interval,
    read_brackets,
    span_scores,
    split_words,
    write_brackets,
)

RAW = ROOT / "data" / "raw" / "france-travail-offers"
FOLDER = ROOT / "data" / "french-skills"
TO_CHECK = FOLDER / "to-check.txt"
GUESS = FOLDER / "model-guess.txt"
PARTS = FOLDER / "parts.json"
MODEL = ROOT / "models" / "skill-extractor"
SENTENCES, PER_SECTOR, SEED = 150, 20, 2026
BLIND = 40  # sentences shown without the model's suggestions

CONTACT = re.compile(r"@|www\.|https?:|(?:\d[\s.\-]?){8,}|\bcontact|\bpostul|\benvoy", re.IGNORECASE)

HELP = """# Marque les compétences : environ une heure et quart.
#
# Chaque ligne est une phrase d'offre d'emploi. Une compétence se met [entre crochets].
#   - PARTIE 1 : aucune suggestion, mets toi-même les crochets ;
#   - PARTIE 2 : le modèle propose des crochets, corrige-les (ajoute, enlève, ajuste).
# Ne change pas les mots eux-mêmes.
#
# Une compétence : un savoir-faire (« [souder] », « [gérer une équipe] »), une connaissance
# (« la [comptabilité] », « [Excel] »), une qualité utile au travail (« [rigueur] »),
# un permis ou une certification (« [permis B] »).
# Ce n'en est pas une : le nom du poste, l'entreprise, le salaire, les horaires, le lieu.
#
# Une phrase sans compétence reste sans crochet. Les lignes qui commencent par # sont ignorées.
"""


def candidate_sentences(description: str) -> list[str]:
    parts = re.split(r"[\n\r•·]|(?<=[.!?;])\s+|\s[-–*]\s", description)
    cleaned = (part.strip(" -–*\t") for part in parts)
    return [p for p in cleaned if 5 <= len(p.split()) <= 30 and not CONTACT.search(p)]


def choose_sentences() -> list[list[str]]:
    offers = drop_duplicate_offers(load_offers(RAW))
    per_sector = offers.groupby("sector", group_keys=False).sample(PER_SECTOR, random_state=SEED)
    (texted,) = add_texts(RAW, per_sector)
    rng = random.Random(SEED)
    pools = {}
    for sector, group in texted.groupby("sector"):
        found = []
        for description in group.description:
            options = candidate_sentences(description)
            found += rng.sample(options, min(2, len(options)))  # at most two per offer
        rng.shuffle(found)
        pools[sector] = found
    chosen: list[str] = []
    while len(chosen) < SENTENCES and any(pools.values()):
        for sector in SECTORS:  # one sector after the other, so that all are represented
            if pools.get(sector) and len(chosen) < SENTENCES:
                chosen.append(pools[sector].pop())
    rng.shuffle(chosen)
    return [split_words(text) for text in chosen]


def model_spans(sentences: list[list[str]]):
    import torch
    import transformers
    from transformers import AutoModelForTokenClassification, AutoTokenizer

    from ml.skills import tag_spans, word_predictions

    transformers.logging.set_verbosity_error()
    transformers.logging.disable_progress_bar()
    tokenizer = AutoTokenizer.from_pretrained(MODEL)
    model = AutoModelForTokenClassification.from_pretrained(MODEL, device_map="cuda").eval()
    spans = []
    for first in range(0, len(sentences), 32):
        chosen = sentences[first : first + 32]
        batch = tokenizer(chosen, is_split_into_words=True, truncation=True, max_length=256,
                          padding=True, return_tensors="pt")
        word_ids = [batch.word_ids(i) for i in range(len(chosen))]
        with torch.no_grad(), torch.autocast("cuda", dtype=torch.bfloat16):
            best = model(**batch.to("cuda")).logits.argmax(-1).cpu().tolist()
        spans += [tag_spans(word_predictions(w, p, len(s))) for w, p, s in zip(word_ids, best, chosen)]
    return spans


def read_file(path: Path):
    lines = path.read_text(encoding="utf-8").splitlines()
    return [read_brackets(line) for line in lines if line.strip() and not line.startswith("#")]


def prepare() -> None:
    if TO_CHECK.exists():
        raise SystemExit(f"{TO_CHECK} already exists: it may hold corrections, so it is kept.")
    sentences = choose_sentences()  # already in random order
    guesses = model_spans(sentences)
    lines = [write_brackets(tokens, spans) for tokens, spans in zip(sentences, guesses)]
    blank = [write_brackets(tokens, []) for tokens in sentences[:BLIND]]
    FOLDER.mkdir(parents=True, exist_ok=True)
    GUESS.write_text("\n".join(lines) + "\n", encoding="utf-8")
    PARTS.write_text(json.dumps({"without_suggestions": BLIND}), encoding="utf-8")
    TO_CHECK.write_text(
        HELP
        + f"\n# ===== PARTIE 1 : {BLIND} phrases sans suggestion =====\n\n"
        + "\n\n".join(blank)
        + f"\n\n# ===== PARTIE 2 : {len(lines) - BLIND} phrases avec les suggestions à corriger =====\n\n"
        + "\n\n".join(lines[BLIND:])
        + "\n",
        encoding="utf-8",
    )
    print(f"{len(lines)} sentences written to {TO_CHECK.relative_to(ROOT)}")


def report(title: str, truth: list, found: list) -> None:
    scores = span_scores(truth, found)
    print(f"\n{title}: {len(truth)} sentences, {sum(map(len, truth))} skills")
    for key, label in [("exact_f1", "exact F1"), ("word_f1", "word by word F1")]:
        low, high = bootstrap_interval(truth, found, key)
        print(f"  {label}: {scores[key]:.2f}  (95 % between {low:.2f} and {high:.2f})")
    print(f"  precision {scores['exact_precision']:.2f}, recall {scores['exact_recall']:.2f}, "
          f"skills found are {scores['mean_found_length']:.1f} words long, "
          f"annotated ones {scores['mean_gold_length']:.1f}")


def score(name: str) -> None:
    reference, guessed = read_file(FOLDER / name), read_file(GUESS)
    if [tokens for tokens, _ in reference] != [tokens for tokens, _ in guessed]:
        raise SystemExit("words were changed: only the brackets should move.")
    blind = json.loads(PARTS.read_text(encoding="utf-8"))["without_suggestions"]
    print(f"model compared with the annotation in {name}")
    for title, part in [("part 1", slice(0, blind)), ("part 2", slice(blind, None)), ("all", slice(None))]:
        report(title, [s for _, s in reference[part]], [s for _, s in guessed[part]])
    other = FOLDER / "amine-part1.txt"
    if other.exists() and name != other.name:
        second = read_file(other)
        truth = [s for _, s in reference[: len(second)]]
        report(f"agreement of two annotators on part 1: {other.name} and {name}",
               truth, [s for _, s in second])
        report(f"model compared with {other.name} (part 1)", [s for _, s in second],
               [s for _, s in guessed[: len(second)]])


if __name__ == "__main__":
    if "--score" in sys.argv:
        rest = sys.argv[sys.argv.index("--score") + 1 :]
        score(rest[0] if rest else TO_CHECK.name)
    else:
        prepare()
