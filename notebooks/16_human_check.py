# %% [markdown]
# # 16. Do our scores agree with people?
#
# Until now the matching score was measured against the labels of resume-job-fit, which are of
# unknown origin. Two small sets judged by people let us check from another side:
#
# 1. **150 pairs of resume-job-fit labelled again by hand**, without seeing the original label
#    (benchmark audit, Rita 2026, MIT licence; preprint, not peer reviewed);
# 2. **30 real, anonymised CVs**, each ranking 5 software developer ads, by two annotators
#    (Vanetik and Kogan, 2023, GPL-3.0).
#
# No CV text is printed, and nothing leaves this computer.

# %%
import ast
import hashlib
import os
import pickle
import re
import sys
import warnings
from pathlib import Path

ROOT = Path.cwd().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "training"))
warnings.filterwarnings("ignore", message="IProgress not found")
os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"

import lightgbm as lgb
import numpy as np
import pandas as pd
import transformers
from scipy.stats import spearmanr
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import cohen_kappa_score, roc_auc_score

from core.cleaning import clean_text
from core.cv_score import score_cv
from core.match_model import MatchModel
from core.matching import hand_score, read_cv, signals
from core.models import MODELS, load_finder
from core.offer import read_offer
from core.reading import read_document
from core.sections import split_sections
from matching_data import load_pairs, profiles, signal_table

transformers.logging.set_verbosity_error()
transformers.logging.disable_progress_bar()
SEED = 42
RAW = ROOT / "data" / "raw"

# %% [markdown]
# ## 1. Finding the 150 pairs again
#
# The audit names each pair by a fingerprint of its two texts. We compute the same fingerprints.
# The check: every pair must be found, with the same original label.

# %%
pairs, _ = load_pairs()


def their_id(text, prefix):
    cleaned = re.sub(r"\s+", " ", str(text).replace(" ", " ")).strip()
    return prefix + hashlib.md5(cleaned.encode("utf-8")).hexdigest()[:10]


pairs["job_id"] = [their_id(t, "J") for t in pairs.job_description_text]
pairs["resume_id"] = [their_id(t, "R") for t in pairs.resume_text]
row_of = pd.Series(pairs.index, index=pd.MultiIndex.from_frame(pairs[["job_id", "resume_id"]]))


def read_labels(name):
    table = pd.read_csv(RAW / "human-labels-audit" / name)
    rows = row_of.loc[list(zip(table.job_id, table.resume_id))].to_numpy()
    return table, rows


author, rows = read_labels("author_labels.csv")
assert (pairs.label.to_numpy()[rows] == author.dataset_label.to_numpy()).all()
fit = (author.author_label != "No Fit").to_numpy()
dataset_fit = (author.dataset_label != "No Fit").to_numpy()
print(f"{len(rows)} pairs found, {pairs.ad.iloc[rows].nunique()} ads, {pairs.cv.iloc[rows].nunique()} CVs")
print(f"person against dataset, fit or not: same answer {np.mean(fit == dataset_fit):.0%}, "
      f"kappa {cohen_kappa_score(fit, dataset_fit):.3f} (0 is chance, 1 is full agreement)")

# %% [markdown]
# The kappa is the one the audit reports (0.324): the same pairs, read the same way.
#
# ## 2. A model that has never seen them
#
# The application's model learned from every pair, these included. So we train the same model again
# **without any pair of their ads or of their CVs**. The written rules learned nothing and need no
# change.

# %%
cvs, ads = profiles(pairs)
X = signal_table(pairs, cvs, ads)
y = pairs.y.to_numpy()
their_ads, their_cvs = pairs.ad.isin(pairs.ad.iloc[rows]), pairs.cv.isin(pairs.cv.iloc[rows])
train = np.flatnonzero(~(their_ads | their_cvs))
print(f"{len(train)} pairs left to learn from, out of {len(pairs)}")

SETTINGS = dict(n_estimators=300, learning_rate=0.02, num_leaves=7, min_child_samples=100,
                monotone_constraints=[1] * X.shape[1], random_state=SEED, verbose=-1, n_jobs=4)
model = lgb.LGBMRegressor(**SETTINGS).fit(X.iloc[train], y[train])


def witness(vectors):
    logistic = LogisticRegression(max_iter=3000).fit(vectors[train], (y[train] * 2).astype(int))
    return logistic.predict_proba(vectors[rows]) @ (logistic.classes_ / 2)


scores = {
    "written rules": np.array([hand_score(r) for r in X.iloc[rows].to_dict("records")], float),
    "learned model": model.predict(X.iloc[rows]),
    "closeness of the text alone": X.meaning.to_numpy()[rows],
    "witness: reads only the CV": witness(np.stack([cvs[c].vectors.mean(0) for c in pairs.cv])),
    "witness: reads only the ad": witness(np.stack([ads[a].vectors.mean(0) for a in pairs.ad])),
}

# %% [markdown]
# ## 3. Against the person's judgment
#
# **AUC**: take one pair the judge calls "fit" (good or potential) and one "no fit"; how often does
# the fit one get the higher score? 50 % is chance. The interval comes from drawing the ads again at
# random, 2 000 times. The last column asks the same of the dataset's own labels.

# %%
ad_of = pairs.ad.to_numpy()[rows]
groups = [np.flatnonzero(ad_of == number) for number in np.unique(ad_of)]
rng = np.random.default_rng(SEED)
DRAWS = [np.concatenate([groups[i] for i in rng.integers(len(groups), size=len(groups))])
         for _ in range(2000)]


def interval(truth, score):
    values = [roc_auc_score(truth[d], score[d]) for d in DRAWS if 0 < truth[d].sum() < len(d)]
    return "{:.0%} to {:.0%}".format(*np.quantile(values, [0.025, 0.975]))


table = {name: {"person: AUC": f"{roc_auc_score(fit, s):.1%}", "person: 95 %": interval(fit, s),
                "dataset: AUC": f"{roc_auc_score(dataset_fit, s):.1%}"} for name, s in scores.items()}
grade = author.dataset_label.map({"No Fit": 0, "Potential Fit": 1, "Good Fit": 2}).to_numpy(float)
table["the dataset's own label"] = {"person: AUC": f"{roc_auc_score(fit, grade):.1%}",
                                    "person: 95 %": interval(fit, grade), "dataset: AUC": "-"}
pd.DataFrame(table).T

# %% [markdown]
# Intervals that overlap do not say whether two scores differ. Since every score is judged on the
# same pairs, we look at their **difference** on each draw: if its interval contains zero, we cannot
# say one is better.

# %%
def difference(one, another):
    gap = [roc_auc_score(fit[d], one[d]) - roc_auc_score(fit[d], another[d])
           for d in DRAWS if 0 < fit[d].sum() < len(d)]
    low, high = np.quantile(gap, [0.025, 0.975])
    point = roc_auc_score(fit, one) - roc_auc_score(fit, another)
    return {"difference": f"{100 * point:+.1f} points",
            "95 %": f"{100 * low:+.1f} to {100 * high:+.1f}", "contains zero": bool(low <= 0 <= high)}


pd.DataFrame({
    "written rules minus the dataset's label": difference(scores["written rules"], grade),
    "written rules minus closeness alone": difference(scores["written rules"], scores["closeness of the text alone"]),
    "learned model minus written rules": difference(scores["learned model"], scores["written rules"]),
}).T

# %% [markdown]
# ### The second person
#
# 40 of the pairs were labelled by a second person. That is too few to conclude; it shows how far two
# people are from each other.

# %%
second, rows_2 = read_labels("second_annotator_labels.csv")
where = {row: position for position, row in enumerate(rows)}
at = np.array([where[row] for row in rows_2])
second_fit = (second.second_annotator_label != "No Fit").to_numpy()
print(f"{len(at)} pairs, {second_fit.sum()} fit for the second person")
print(f"first against second person: kappa {cohen_kappa_score(fit[at], second_fit):.3f}; "
      f"dataset against second person: kappa {cohen_kappa_score(dataset_fit[at], second_fit):.3f}")
pd.Series({name: f"{roc_auc_score(second_fit, s[at]):.0%}" for name, s in scores.items()},
          name="second person: AUC").to_frame()

# %% [markdown]
# ## 4. Real CVs
#
# 65 anonymised CVs in Word format: the first real files the application reads. Their contact details
# were removed, so the e-mail and phone rules fail for a reason that is not the candidate's.

# %%
folder = RAW / "vacancy-resume-matching"
paths = sorted((folder / "CV").glob("*.docx"), key=lambda p: int(p.stem))
documents = [read_document(p) for p in paths]
found = pd.Series([name for d in documents for name in split_sections(d.text)]).value_counts()
print(f"{len(documents)} CVs read; with hidden text reported: {sum(bool(d.hidden) for d in documents)}")
(found[[n for n in ["experience", "education", "skills", "languages", "profile", "projects"] if n in found]]
 / len(documents)).map("{:.0%}".format).to_frame("CVs where the section is found")

# %% [markdown]
# Reading 65 CVs and 5 ads takes a few minutes, so the numbers (no text) are kept in
# `data/processed/`. Delete that file after changing how documents are read.

# %%
folder = RAW / "vacancy-resume-matching"
vacancies = pd.read_csv(folder / "5_vacancies.csv")
CACHE = ROOT / "data" / "processed" / "human-check.pkl"
if CACHE.exists():
    saved = pickle.loads(CACHE.read_bytes())  # written just below
else:
    finder, embedder = load_finder()
    reports = [score_cv(d, finder.find) for d in documents]
    offers = [read_offer(clean_text(t), finder, embedder.queries) for t in vacancies.job_description]
    readers = [read_cv(d.text, finder, embedder.passages) for d in documents[:30]]
    saved = {
        "totals": [r.total for r in reports],
        "checks": [{c.rule: c.points / c.maximum for c in r.checks} for r in reports],
        "signals": [[signals(cv, offer) for offer in offers] for cv in readers],
    }
    CACHE.write_bytes(pickle.dumps(saved))
totals, checks = pd.Series(saved["totals"]), pd.DataFrame(saved["checks"])
print(f"CV score out of 100: lowest {totals.min()}, middle {int(totals.median())}, highest {totals.max()}")
pd.DataFrame({"average points earned": checks.mean(), "CVs earning all of them": (checks == 1).mean()}
             ).map("{:.0%}".format)

# %% [markdown]
# ## 5. Do the scores rank the ads like the annotators?
#
# Each annotator gave each of the 5 ads a rank for each CV (1 = most relevant): in each array the
# position is the ad and the number its rank, as the authors describe and average them. (Two arrays
# repeat a number, which a list of the ads in order could not do.) The five ads are all software
# developer jobs, so this is a hard question. For each of the 30 ranked CVs we compare the
# order given by a score with the annotators' order (**Spearman**: 1 same order, 0 unrelated, -1
# reversed). The first figure to read is how much the **two annotators agree with each other**: no
# score can be expected to do better than that.

# %%
print(" | ".join(vacancies.job_title))
source = (folder / "annotations-for-the-first-30-vacancies.txt").read_text(encoding="utf-8")
first, other = (np.array(ast.literal_eval(node.value), float)
                for node in ast.parse(source[source.index("ANNOTATOR_1"):]).body)
assert first.shape == other.shape == (30, 5)
found = saved["signals"]
application = MatchModel(MODELS / "matching")  # trained on resume-job-fit: it never saw these CVs


def same_order(score, wanted):
    """Spearman for one CV. Unknown when the annotators give no order; 0 when the score does not."""
    if np.ptp(wanted) == 0:
        return np.nan
    return spearmanr(score, wanted).statistic if np.ptp(score) > 0 else 0.0


def agreement(score):
    """Per CV, between a score of the five ads (higher is better) and the annotators' mean rank."""
    return np.array([same_order(s, w) for s, w in zip(score, -(first + other) / 2)])


def with_interval(values):
    values = values[~np.isnan(values)]
    rng = np.random.default_rng(SEED)
    means = [values[rng.integers(len(values), size=len(values))].mean() for _ in range(2000)]
    return {"CVs": len(values), "mean Spearman": round(values.mean(), 2),
            "95 %": "{:.2f} to {:.2f}".format(*np.quantile(means, [0.025, 0.975]))}


between = np.array([same_order(a, b) for a, b in zip(first, other)])
# A witness that never looks at the CV: the order the annotators gave to the other 29 CVs.
both = (first + other) / 2
blind = np.array([-(both.sum(0) - both[i]) / 29 for i in range(30)])
rules = np.array([[hand_score(s) for s in row] for row in found], float)
learned = application.booster.predict(
    np.array([[s[name] for name in application.features] for row in found for s in row])).reshape(30, 5)
closeness = np.array([[s["meaning"] for s in row] for row in found])
pd.DataFrame({
    "the two annotators with each other": with_interval(between),
    "written rules": with_interval(agreement(rules)),
    "learned model": with_interval(agreement(learned)),
    "closeness of the text alone": with_interval(agreement(closeness)),
    "witness: never looks at the CV": with_interval(agreement(blind)),
}).T

# %% [markdown]
# Could the arrays be read the other way, as the ads listed from best to worst? Two of them repeat a
# number and cannot. On the others, the agreement between the annotators is no better:

# %%
def as_order(rows):
    ranks = np.full(rows.shape, np.nan)
    for i, row in enumerate(rows):
        if sorted(row) == [1, 2, 3, 4, 5]:
            for place, ad in enumerate(row.astype(int), 1):
                ranks[i, ad - 1] = place
    return ranks


one, two = as_order(first), as_order(other)
valid = ~(np.isnan(one).any(axis=1) | np.isnan(two).any(axis=1))
per_cv = np.nanmean([same_order(a, b) for a, b in zip(one[valid], two[valid])])
per_ad = np.nanmean([same_order(one[valid, j], two[valid, j]) for j in range(5)])
print(f"other reading, {valid.sum()} CVs: agreement per CV {per_cv:.2f}, ad by ad {per_ad:.2f}")

# %% [markdown]
# **Every score goes the wrong way, and a witness that never opens the CV does well.** So look at
# the ads themselves.

# %%
pd.DataFrame({
    "annotator 1, mean rank": first.mean(0), "annotator 2, mean rank": other.mean(0),
    "written rules, mean score": rules.mean(0), "closeness, mean": closeness.mean(0),
    "words in the ad": vacancies.job_description.str.split().str.len().to_numpy(),
}, index=vacancies.job_title.to_numpy()).round(2)

# %% [markdown]
# The annotators put the same ads first and last whatever the CV. Their instructions asked them to
# rank down "vague or generic" job ads: that judges the **ad**, not how well the CV answers it. So
# ordering the five ads of one CV mostly measures their opinion of the ads.
#
# The application's question can still be asked, ad by ad: among the 30 CVs, do those the annotators
# matched better with **this** ad score higher for it?

# %%
wanted = -(first + other) / 2


def within_each_ad(score, cvs=np.arange(30)):
    """The mean, over the five ads, of the correlation across CVs."""
    return np.nanmean([same_order(score[cvs, j], wanted[cvs, j]) for j in range(5)])


def over_cvs(value):
    rng = np.random.default_rng(SEED)
    draws = [value(rng.integers(30, size=30)) for _ in range(2000)]
    return "{:.2f} to {:.2f}".format(*np.nanquantile(draws, [0.025, 0.975]))


def annotators(cvs=np.arange(30)):
    return np.nanmean([same_order(first[cvs, j], other[cvs, j]) for j in range(5)])


required = np.array([[s["required_skills"] for s in row] for row in found], float)
table = {"the two annotators with each other": {"mean Spearman": round(annotators(), 2),
                                                "95 %": over_cvs(annotators)}}
for name, score in {"written rules": rules, "learned model": learned,
                    "closeness of the text alone": closeness,
                    "required skills alone": np.nan_to_num(required)}.items():
    table[name] = {"mean Spearman": round(within_each_ad(score), 2),
                   "95 %": over_cvs(lambda cvs, score=score: within_each_ad(score, cvs))}
pd.DataFrame(table).T

# %% [markdown]
# ## What we keep
#
# - **Against one person's judgment of 150 pairs**, the written rules rank a "fit" pair above a
#   "no fit" pair 74 % of the time (66 to 83 %), as does the learned model trained again without
#   these ads and CVs. Witnesses that read only the CV or only the ad are at chance: the judgment
#   needs both, and the scores capture part of it.
# - **Not established**: that the scores follow this person better than the dataset's own labels
#   (65 %, but the difference could be anything from -3 to +23 points), or that the detailed rules
#   do better than the closeness of the text alone (74 % too).
# - **The limits**: one judge. On 40 pairs a second person barely agrees with the first (kappa
#   0.09), and against the second the rules reach only 59 % (model 74 %, closeness 76 %). That is
#   too few pairs to conclude.
# - **The recruiters' rankings of 30 CVs cannot judge the score**: for a given ad the two
#   annotators agree no more than chance, under either way of reading their arrays, and their order
#   of the five ads depends more on the ad than on the CV.
# - **Across ads, a demanding ad gets a lower score**, since the score is the share of what is asked.
#   The application has to say so when a candidate compares two ads.
# - **The real CVs showed three defects**, now fixed: white text on a coloured shape was reported as
#   cheating; common headings ("Professional Skills", "Experience Summary") were missed;
#   "Developing..." and "Development of..." did not count as actions. The figures of section 4 are
#   measured on the CVs that showed these defects.
