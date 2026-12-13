"""The CV-ad pairs of resume-job-fit, each document read once by the application's own code.

    training/.venv/Scripts/python.exe training/matching_data.py

Reading the thousand documents takes a few minutes on the graphics card; the result is kept in
data/processed/ (never committed). Delete that file after changing how documents are read.
"""

import pickle
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd

from core.cleaning import clean_text
from core.matching import read_cv, signals
from core.offer import read_offer

RAW = ROOT / "data" / "raw" / "resume-job-fit"
CACHE = ROOT / "data" / "processed" / "matching-profiles.pkl"
LABEL_VALUE = {"No Fit": 0.0, "Potential Fit": 0.5, "Good Fit": 1.0}
YEAR_OF_THE_DATA = 2024  # for jobs that say "present"
PAIR = ["resume_text", "job_description_text"]


def load_pairs() -> tuple[pd.DataFrame, dict]:
    """Both files together, without doubtful pairs; also what their own split shares."""
    train, test = pd.read_csv(RAW / "train.csv"), pd.read_csv(RAW / "test.csv")
    shared = {
        "CVs of the test file also in training": (
            f"{len(set(test.resume_text) & set(train.resume_text))} of "
            f"{test.resume_text.nunique()}"
        ),
        "ads of the test file also in training": (
            f"{len(set(test.job_description_text) & set(train.job_description_text))} of "
            f"{test.job_description_text.nunique()}"
        ),
    }
    pairs = pd.concat([train, test], ignore_index=True)
    shared["pairs in both files together"] = len(pairs)
    labels_per_pair = pairs.groupby(PAIR).label.transform("nunique")
    shared["pairs given two different labels, removed"] = int((labels_per_pair > 1).sum())
    pairs = pairs[labels_per_pair == 1]
    shared["repeated pairs, removed"] = int(pairs.duplicated(PAIR).sum())
    pairs = pairs.drop_duplicates(PAIR).reset_index(drop=True)
    pairs["cv"] = pd.factorize(pairs.resume_text)[0]
    pairs["ad"] = pd.factorize(pairs.job_description_text)[0]
    pairs["y"] = pairs.label.map(LABEL_VALUE)
    return pairs, shared


def profiles(pairs: pd.DataFrame) -> tuple[list, list]:
    """One profile per CV and per ad, in the order of their numbers."""
    if CACHE.exists():
        return pickle.loads(CACHE.read_bytes())  # written by this function, just below
    from core.extraction import SkillFinder, SkillIndex, SkillLinker
    from core.models import LINK_THRESHOLD, MODELS, Embedder, Tagger

    embedder = Embedder()
    index = SkillIndex.load(MODELS / "skill-index")
    finder = SkillFinder(Tagger(), SkillLinker(index, embedder.queries, LINK_THRESHOLD))
    started = time.time()
    cvs = [
        read_cv(clean_text(text), finder, embedder.passages, YEAR_OF_THE_DATA)
        for text in pairs.drop_duplicates("cv").resume_text
    ]
    print(f"{len(cvs)} CVs read in {time.time() - started:.0f} s", flush=True)
    started = time.time()
    ads = [
        read_offer(clean_text(text), finder, embedder.queries)
        for text in pairs.drop_duplicates("ad").job_description_text
    ]
    print(f"{len(ads)} ads read in {time.time() - started:.0f} s", flush=True)
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_bytes(pickle.dumps((cvs, ads)))
    return cvs, ads


def signal_table(pairs: pd.DataFrame, cvs: list, ads: list) -> pd.DataFrame:
    return pd.DataFrame([signals(cvs[c], ads[a]) for c, a in zip(pairs.cv, pairs.ad)])


if __name__ == "__main__":
    pairs, _ = load_pairs()
    cvs, ads = profiles(pairs)
    table = signal_table(pairs, cvs, ads)
    print(f"{len(table)} pairs")
    quantiles = np.quantile(table.meaning, [0.01, 0.05, 0.5, 0.95, 0.99])
    print("closeness of meaning, 1/5/50/95/99 %:", quantiles.round(3).tolist())
    print("skills found per CV (median):", int(np.median([len(p.skills) for p in cvs])))
    print("skills asked per ad (median):", int(np.median([len(p.skills) for p in ads])))
