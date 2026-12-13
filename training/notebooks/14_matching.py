# %% [markdown]
# # 14. Does a CV answer a job ad?
#
# The application compares a CV with an ad through six **signals**, each between 0 and 1
# (`core/matching.py`): required skills found, welcome skills found, closeness of meaning, years of
# experience, degree, languages. This notebook asks how to turn them into **one score**:
#
# - **by hand**, with weights chosen before seeing any answer;
# - **learned** from pairs that people labelled "No Fit", "Potential Fit" or "Good Fit"
#   (resume-job-fit: 8 000 pairs, in English, mostly IT, no licence given).
#
# The rules were written before training: no CV both in training and in the final test, the test
# used once, and two "witness" models that see only half of each pair, to detect a dataset that
# can be guessed without comparing anything.

# %%
import gc
import json
import os
import sys
import warnings
from pathlib import Path

ROOT = Path.cwd().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "training"))
os.environ["USE_HUB_KERNELS"] = "NO"  # never download and run code from the Hub
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"
os.environ["TOKENIZERS_PARALLELISM"] = "false"
os.environ["MLFLOW_DISABLE_AGENT_HINT"] = "1"
warnings.filterwarnings("ignore", message="IProgress not found")

import lightgbm as lgb
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import torch
import transformers
from scipy.stats import spearmanr
from sklearn.base import is_classifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold, GroupShuffleSplit
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier

from core.extraction import SkillIndex, SkillLinker
from core.matching import hand_score, windows
from core.models import LINK_THRESHOLD, MODELS, Embedder, Tagger
from matching_data import load_pairs, profiles, signal_table
from ml.skills import WORD

transformers.logging.set_verbosity_error()
transformers.logging.disable_progress_bar()
plt.rcParams["figure.dpi"] = 80
SEED = 42

# %% [markdown]
# ## 1. When should a skill stay "unrecognised"?
#
# A skill found in a text ("analysing data") is linked to the European skills list (ESCO): by its
# exact name, or else to the skill whose name has the closest meaning. If even the closest is far,
# better to say "unrecognised". We set that limit on Skill-XL, real job-ad sentences annotated with
# their ESCO skills (its development part; it was not used to choose the models).

# %%
annotated = pd.read_csv(ROOT / "data" / "raw" / "skill-xl" / "development.csv")
sentences = annotated.sentence.drop_duplicates().tolist()
expected = (
    annotated[annotated.relevant & annotated.skill.notna()]
    .groupby("sentence").skill.apply(lambda s: {x.strip().lower() for x in s}).to_dict()
)
tagger, embedder = Tagger(), Embedder()
linker = SkillLinker(SkillIndex.load(MODELS / "skill-index"), embedder.queries, threshold=-1)
words = [list(WORD.finditer(s)) for s in sentences]
found = [
    (sentence, sentence[w[start].start() : w[end - 1].end()])
    for sentence, w, spans in zip(sentences, words, tagger([[m[0] for m in w] for w in words]))
    for start, end in spans
]
links = linker.link([mention for _, mention in found])
table = pd.DataFrame({
    "sentence": [s for s, _ in found],
    "skill": [link.title.lower() for link in links],
    "closeness": [link.score for link in links],
})
table["right"] = [skill in expected.get(s, set()) for s, skill in zip(table.sentence, table.skill)]
total = sum(len(v) for v in expected.values())
rows = {}
for limit in [0.0, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90, 0.999]:
    kept = table[table.closeness >= limit]
    rows["exact names only" if limit > 0.99 else f"{limit:.2f}"] = {
        "links kept": len(kept),
        "precision": kept.right.mean(),
        "recall": len(kept[kept.right].drop_duplicates(["sentence", "skill"])) / total,
    }
del tagger, embedder, linker
gc.collect()
torch.cuda.empty_cache()
print(f"{len(sentences)} sentences, {total} annotated skills, {len(table)} skills found")
pd.DataFrame(rows).T.round(3)

# %% [markdown]
# Precision and recall look low because Skill-XL's annotators also write skills that the sentence
# only implies; exact name matches, which cannot be wrong about the name, only reach 44 % here. So
# the numbers are read **against that line**. Down to 0.75, the links made by meaning are almost as
# often "right" as exact names, and they find several times more skills. Below 0.75 precision
# falls quickly. The application uses **0.75** (`LINK_THRESHOLD`).

# %%
print("threshold used by the application:", LINK_THRESHOLD)

# %% [markdown]
# ## 2. The data, and why its own split cannot be used
#
# The dataset comes already cut into a training file and a test file. But:

# %%
pairs, shared = load_pairs()
pd.Series(shared).to_frame("count")

# %% [markdown]
# Almost every CV of the test file was already in training: a model could simply **remember the CV**.
# This is **data leakage**. We put both files together and make our own split.

# %%
print(f"{len(pairs)} pairs, {pairs.cv.nunique()} different CVs, {pairs.ad.nunique()} different ads")
pairs.label.value_counts()

# %% [markdown]
# ## 3. Reading each document once
#
# Each CV and each ad goes through the application's own code: skills, years, degree, languages,
# and one vector per window of 60 words. Then each pair gets its six signals.
#
# A signal the ad does not ask about has **no value**. A first version gave it 1: "nothing asked"
# then looked like "everything shown" (89 % of the pairs at 100 % of the required skills were ads
# asking none), and the model learned that showing every skill was worth nothing.

# %%
cvs, ads = profiles(pairs)
X = signal_table(pairs, cvs, ads)
y = pairs.y.to_numpy()  # No Fit 0, Potential Fit 0.5, Good Fit 1
FEATURES = list(X.columns)
table = X.describe().loc[["mean", "50%", "min", "max"]]
table.loc["share of pairs where the ad asks"] = X.notna().mean()
table.round(2)

# %% [markdown]
# ## 4. Setting aside 20 % of the CVs
#
# These CVs, with all their pairs, are not looked at until section 9.

# %%
dev, held = next(GroupShuffleSplit(1, test_size=0.2, random_state=SEED).split(X, y, pairs.cv))
assert not set(pairs.cv[dev]) & set(pairs.cv[held])
print(f"development: {len(dev)} pairs, {pairs.cv[dev].nunique()} CVs")
print(f"held out:    {len(held)} pairs, {pairs.cv[held].nunique()} CVs")
X.iloc[dev].groupby(pairs.label.iloc[dev]).mean().reindex(["No Fit", "Potential Fit", "Good Fit"]).round(3)

# %% [markdown]
# Each line is the average of a signal for one label. The signals go the right way, but the gaps are
# small: these six numbers carry **some** information about the labels, not much.

# %% [markdown]
# ## 5. Which model? Cross-validation grouped by CV
#
# The development pairs are cut into 5 parts, no CV in two parts. Each model learns on 4 parts and
# is measured on the fifth, 5 times.
#
# - **Spearman**: do higher scores go with better labels? 0 is chance, 1 is a perfect order.
# - **AUC**: take one pair of each label at random; how often is the better one scored higher?
#   0.5 is chance.
# - **Same ad**: take one ad and two of its CVs with different labels; how often does the
#   better-labelled CV get the higher score? 50 % is chance. This is the application's question.
#   (This measure was added after section 6 showed what the two others can hide.)

# %%
class ByHand:
    """The fixed weights of core/matching.py. Nothing is learned."""

    def fit(self, features, target):
        return self

    def predict(self, features):
        return np.array([hand_score(row) for row in features.to_dict("records")]) / 100


SETTINGS = dict(n_estimators=300, learning_rate=0.02, num_leaves=7, min_child_samples=100,
                monotone_constraints=[1] * len(FEATURES), random_state=SEED, verbose=-1, n_jobs=4)


def monotone_lightgbm():
    return lgb.LGBMRegressor(**SETTINGS)


def filled(model):
    """For models that cannot read a missing value: the middle value, and a flag saying so."""
    return make_pipeline(SimpleImputer(strategy="median", add_indicator=True), StandardScaler(), model)


CANDIDATES = {
    "by hand": ByHand,
    "logistic regression": lambda: filled(LogisticRegression(max_iter=1000)),
    "decision tree, no limit": lambda: DecisionTreeClassifier(random_state=SEED),
    "decision tree, depth 4": lambda: DecisionTreeClassifier(max_depth=4, min_samples_leaf=50, random_state=SEED),
    "gradient boosting": lambda: lgb.LGBMClassifier(
        n_estimators=300, learning_rate=0.02, num_leaves=7, min_child_samples=100,
        random_state=SEED, verbose=-1, n_jobs=4),
    "gradient boosting, monotone": monotone_lightgbm,
    "neural network, 16 neurons": lambda: filled(
        MLPClassifier((16,), alpha=0.01, max_iter=500, random_state=SEED)),
}


def take(features, rows):
    return features.iloc[rows] if hasattr(features, "iloc") else features[rows]


def train(factory, features, rows):
    model = factory()
    classifier = not isinstance(model, ByHand) and is_classifier(model)
    target = (y[rows] * 2).astype(int) if classifier else y[rows]  # a classifier needs 0, 1, 2
    return model.fit(take(features, rows), target)


def predict(model, features, rows):
    """A score from 0 to 1. A classifier gives three probabilities: they are averaged."""
    if hasattr(model, "predict_proba"):
        return model.predict_proba(take(features, rows)) @ (model.classes_ / 2)
    return model.predict(take(features, rows))


def measure(rows, score):
    labels = y[rows]
    good_or_no, good_or_potential = labels != 0.5, labels != 0.0
    return {
        "Spearman": spearmanr(labels, score).statistic,
        "AUC Good vs No": roc_auc_score(labels[good_or_no] == 1, score[good_or_no]),
        "AUC Good vs Potential": roc_auc_score(labels[good_or_potential] == 1, score[good_or_potential]),
    }


def ordered_couples(rows, score):
    """For each ad: couples of CVs with different labels in the right order, and their number."""
    right, total = [], []
    ad_of, labels = pairs.ad.to_numpy()[rows], y[rows]
    for number in np.unique(ad_of):
        mine = ad_of == number
        better = labels[mine][:, None] > labels[mine][None, :]
        if better.any():
            gap = score[mine][:, None] - score[mine][None, :]
            right.append((better & (gap > 0)).sum() + 0.5 * (better & (gap == 0)).sum())
            total.append(better.sum())
    return np.array(right), np.array(total)


def same_ad(rows, score):
    right, total = ordered_couples(rows, score)
    return right.sum() / total.sum()


FOLDS = [(dev[a], dev[b]) for a, b in GroupKFold(5).split(dev, groups=pairs.cv.to_numpy()[dev])]


def cross_validate(factory, features):
    results = []
    for train_rows, valid_rows in FOLDS:
        model = train(factory, features, train_rows)
        score = predict(model, features, valid_rows)
        result = {**measure(valid_rows, score), "Same ad": same_ad(valid_rows, score)}
        result["Spearman on its training pairs"] = spearmanr(
            y[train_rows], predict(model, features, train_rows)).statistic
        results.append(result)
    return pd.DataFrame(results).mean()


comparison = pd.DataFrame({name: cross_validate(factory, X) for name, factory in CANDIDATES.items()}).T
comparison.round(3)

# %% [markdown]
# Look at the last column. The tree **without limit** is far better on the pairs it learned from than
# on new ones: it memorised them. That is **overfitting**. Limiting its depth closes the gap.

# %% [markdown]
# ## 6. Witnesses: can the answer be guessed from half of the pair?
#
# One model sees only the CV (its average vector), another only the ad. Neither can compare. If they
# do nearly as well as ours, the labels do not really measure the match.

# %%
cv_only = np.stack([cvs[c].vectors.mean(0) for c in pairs.cv])
ad_only = np.stack([ads[a].vectors.mean(0) for a in pairs.ad])
witness = lambda: LogisticRegression(max_iter=3000)
witnesses = pd.DataFrame({
    "witness: reads only the CV": cross_validate(witness, cv_only),
    "witness: reads only the ad": cross_validate(witness, ad_only),
}).T
pd.concat([comparison, witnesses]).round(3)

# %% [markdown]
# ## 7. Does a reranker add something?
#
# A cross-encoder reads the ad and the CV **together** and says how well one answers the other.
# It is slower, so it is kept only if it clearly helps.

# %%
from sentence_transformers import CrossEncoder

reranker = CrossEncoder(
    "hindsight-ai/hs-rerank-1", revision="6bc7caf42bfcd5873ed76309cd0785cb1f550f51",
    model_kwargs={"dtype": torch.float16, "use_safetensors": True, "device_map": "cuda"},
)


def reranker_input(c, a):
    """The ad's first 200 words, and the three windows of the CV closest to the ad."""
    cv, ad = cvs[c], ads[a]
    closest = np.argsort(-(ad.vectors @ cv.vectors.T).max(axis=0))[:3]
    parts = windows(cv.text)
    return " ".join(ad.text.split()[:200]), " ".join(parts[i] for i in sorted(closest))


raw = np.asarray(reranker.predict(
    [reranker_input(c, a) for c, a in zip(pairs.cv, pairs.ad)], batch_size=32, show_progress_bar=False))
if raw.min() < 0 or raw.max() > 1:
    raw = 1 / (1 + np.exp(-raw))
del reranker
gc.collect()
torch.cuda.empty_cache()
with_reranker = X.assign(reranker=raw)


def monotone_with_reranker():
    return monotone_lightgbm().set_params(monotone_constraints=[1] * with_reranker.shape[1])


reranked = pd.DataFrame({
    "without the reranker": cross_validate(monotone_lightgbm, X),
    "with the reranker": cross_validate(monotone_with_reranker, with_reranker),
}).T
reranked.round(3)

# %% [markdown]
# ## 8. A score that must never go down when the CV shows more
#
# If a candidate adds a required skill, the score must not drop. We raise one signal at a time on
# 1 000 pairs and count how often each model's score goes **down**.

# %%
sample = X.iloc[dev].sample(1000, random_state=SEED)


def drops(model):
    base = predict(model, sample, np.arange(len(sample)))
    count = total = 0
    for feature in FEATURES:
        asked = sample[feature].notna().to_numpy()  # a signal that is not asked cannot rise
        raised = sample.copy()
        raised[feature] = np.minimum(1.0, raised[feature] + (0.05 if feature == "meaning" else 0.25))
        count += int(((predict(model, raised, np.arange(len(sample))) < base - 0.005) & asked).sum())
        total += int(asked.sum())
    return count / total


comparison["share of cases where the score drops"] = [
    drops(train(factory, X, dev)) for factory in CANDIDATES.values()]
comparison[["Spearman", "Same ad", "share of cases where the score drops"]].round(3)

# %% [markdown]
# ## 8b. More required skills, higher score? And would training to rank do better?
#
# The labels say a lot about the habits of each ad. Two ways of removing them before learning, both
# with the monotone constraints:
# - **ranking**: the model only learns to order the CVs of one ad (*lambdarank*);
# - **centred**: it learns how much better than the ad's usual label a CV is.
#
# For each, we also take the development pairs whose ad asks at least 3 skills, set the share shown
# to 0, 25, 50, 75 and 100 %, and average the score: its rank among all pairs, out of 100 (for the
# weights set by hand, the score itself).

# %%
ad_of = pairs.ad.to_numpy()
asked = np.array([sum(1 for skill in ads[a].skills if skill.key) for a in ad_of])
rich = dev[asked[dev] >= 3]


def train_ranker(rows):
    ordered = rows[np.argsort(ad_of[rows], kind="stable")]  # the CVs of one ad side by side
    sizes = np.unique(ad_of[ordered], return_counts=True)[1]
    model = lgb.LGBMRanker(objective="lambdarank", **SETTINGS)
    return model.fit(X.iloc[ordered], (2 * y[ordered]).astype(int), group=sizes)


def train_centred(rows):
    usual = pd.Series(y[rows]).groupby(ad_of[rows]).transform("mean").to_numpy()
    return monotone_lightgbm().fit(X.iloc[rows], y[rows] - usual)


def curve(model, by_hand):
    reference = np.sort(predict(model, X, dev))
    points = {}
    for share in [0, 0.25, 0.5, 0.75, 1]:
        out = predict(model, X.iloc[rich].assign(required_skills=share), np.arange(len(rich)))
        rank = out if by_hand else np.searchsorted(reference, out) / len(reference)
        points[f"score at {share:.0%}"] = 100 * rank.mean()
    return points


ways = {
    "the labels as they are": lambda rows: train(monotone_lightgbm, X, rows),
    "ranking within an ad": train_ranker,
    "centred on the ad": train_centred,
    "by hand (nothing learned)": lambda rows: train(ByHand, X, rows),
}
table = {}
for name, make in ways.items():
    values = [same_ad(valid, predict(make(learn), X, valid)) for learn, valid in FOLDS]
    table[name] = {"same ad": np.mean(values), "lowest fold": min(values), "highest fold": max(values),
                   **curve(make(dev), by_hand=name.startswith("by hand"))}
pd.DataFrame(table).T.round(3)

# %% [markdown]
# Why does no training method make the score keep rising? Look at what the labels say on the same
# pairs:

# %%
shown = pd.cut(X.required_skills.iloc[rich], [-0.01, 0, 0.25, 0.5, 1],
               labels=["none", "1 to 25 %", "26 to 50 %", "over 50 %"])
pd.DataFrame({"pairs": shown.value_counts(sort=False),
              "labelled Good Fit": pd.Series(y[rich] == 1, index=shown.index).groupby(shown, observed=False).mean(),
              "labelled No Fit": pd.Series(y[rich] == 0, index=shown.index).groupby(shown, observed=False).mean(),
              }).round(2)

# %% [markdown]
# Above a quarter of the required skills, the labels stop improving: the people (or programs) who
# labelled these pairs did not reward a CV for showing more of what the ad asks. A model can only
# learn what the labels say. Neither ranking nor centring changes that, and their small gains are
# inside the spread between folds, so we keep the simplest way.

# %% [markdown]
# **The choice**: among the learned models that never lower the score when a signal rises (a model
# that does would tell a candidate that learning a required skill hurts), the one that best orders
# the CVs of one ad. (The first version of this rule used Spearman over all pairs; section 6 shows
# why that figure misleads.)

# %%
safe = comparison[(comparison["share of cases where the score drops"] == 0) & (comparison.index != "by hand")]
CHOSEN = safe["Same ad"].idxmax()
best_of_all = comparison.drop(index="by hand")["Same ad"].idxmax()
print("chosen:", CHOSEN)
print(f"best without the condition: {best_of_all}, "
      f"{100 * (comparison['Same ad'][best_of_all] - comparison['Same ad'][CHOSEN]):+.1f} points on same ad")

# %% [markdown]
# ## 9. The test, once
#
# The chosen model learns on all the development pairs and is measured on the CVs set aside.
# The interval says where the figure would fall with other CVs like these (**bootstrap**: draw the
# CVs again at random, 1 000 times).

# %%
final = train(CANDIDATES[CHOSEN], X, dev)
hand = ByHand()
scores = {
    "our learned model": predict(final, X, held),
    "by hand": predict(hand, X, held),
    "witness: reads only the CV": predict(train(witness, cv_only, dev), cv_only, held),
    "witness: reads only the ad": predict(train(witness, ad_only, dev), ad_only, held),
}


def interval(score, repeats=1000):
    rng = np.random.default_rng(SEED)
    groups = pd.Series(np.arange(len(held))).groupby(pairs.cv.to_numpy()[held]).apply(np.array).tolist()
    values = []
    for _ in range(repeats):
        rows = np.concatenate([groups[i] for i in rng.integers(len(groups), size=len(groups))])
        values.append(spearmanr(y[held][rows], score[rows]).statistic)
    return "{:.2f} to {:.2f}".format(*np.quantile(values, [0.025, 0.975]))


test = pd.DataFrame({name: measure(held, score) for name, score in scores.items()}).T.round(3)
test["95 % interval of Spearman"] = [interval(score) for score in scores.values()]
test

# %%
fig, axis = plt.subplots(figsize=(7, 3.5))
by_label = [100 * scores["our learned model"][pairs.label.to_numpy()[held] == name]
            for name in ["No Fit", "Potential Fit", "Good Fit"]]
axis.boxplot(by_label, tick_labels=["No Fit", "Potential Fit", "Good Fit"], showfliers=False)
axis.set_ylabel("score given, out of 100")
axis.set_title("Held-out CVs: the scores of the three labels overlap a lot")
plt.tight_layout()
plt.show()

# %% [markdown]
# **The witness that reads only the ad beats everything over all pairs**, including our model. In
# this dataset, some ads got almost only "Good Fit" and others almost only "No Fit", whatever the
# CV. So a figure computed over all pairs mostly rewards guessing the habits of each ad. For **one
# given ad**, that witness gives every CV the same score, so it is at 50 % by construction.

# %%
def draws_of(count, repeats=2000):
    rng = np.random.default_rng(SEED)
    return [rng.integers(count, size=count) for _ in range(repeats)]


def same_ad_table(rows, scores):
    """Each model's share of well-ordered couples of CVs, with its 95 % interval over ads."""
    table = {}
    for name, score in scores.items():
        right, total = ordered_couples(rows, score)
        values = [right[d].sum() / total[d].sum() for d in draws_of(len(total))]
        table[name] = {"better CV ranked higher": f"{right.sum() / total.sum():.1%}",
                       "95 % interval": "{:.1%} to {:.1%}".format(*np.quantile(values, [0.025, 0.975])),
                       "ads compared": len(total)}
    return pd.DataFrame(table).T


same_ad_table(held, scores)

# %% [markdown]
# ## 10. Ads never seen
#
# The same questions with 20 % of the **ads** set aside instead of the CVs.

# %%
seen, unseen = next(GroupShuffleSplit(1, test_size=0.2, random_state=SEED).split(X, y, pairs.ad))
on_unseen = {
    "our learned model": predict(train(CANDIDATES[CHOSEN], X, seen), X, unseen),
    "by hand": predict(hand, X, unseen),
    "witness: reads only the CV": predict(train(witness, cv_only, seen), cv_only, unseen),
}
pd.DataFrame({name: measure(unseen, score) for name, score in on_unseen.items()}).T.round(3)

# %%
same_ad_table(unseen, on_unseen)

# %% [markdown]
# **Is the learned model really better than the weights set by hand?** The two intervals above
# overlap, but both models are judged on the same ads. So we draw the ads again at random, many
# times, and look at the **difference** between the two on each draw. If its interval contains
# zero, we cannot say one is better.

# %%
def learned_minus_hand(rows, learned, by_hand):
    right_learned, total = ordered_couples(rows, learned)
    right_hand, _ = ordered_couples(rows, by_hand)
    gap = right_learned - right_hand
    values = [gap[d].sum() / total[d].sum() for d in draws_of(len(total))]
    low, high = np.quantile(values, [0.025, 0.975])
    return {"learned minus hand": f"{100 * gap.sum() / total.sum():+.1f} points",
            "95 % interval": f"{100 * low:+.1f} to {100 * high:+.1f}",
            "contains zero": bool(low <= 0 <= high)}


pd.DataFrame({
    "CVs never seen": learned_minus_hand(held, scores["our learned model"], scores["by hand"]),
    "ads never seen": learned_minus_hand(unseen, on_unseen["our learned model"], on_unseen["by hand"]),
}).T

# %% [markdown]
# A note on honesty: the held-out CVs were meant to be used once. They were computed several times
# while this notebook was being written, and the signals were then corrected (section 3). The
# figures of sections 9 and 10 are therefore **not a clean test**. The model, the reranker and the
# thresholds were all decided on the development pairs or without labels.

# %% [markdown]
# ## 11. What the score is made of
#
# How much each signal moves the score, on average, over the held-out pairs. The application shows
# the same thing for one CV: what is raising the score and what is holding it back.

# %%
if hasattr(final, "booster_"):
    parts = final.predict(X.iloc[held], pred_contrib=True)[:, :-1]
else:
    scaler, logistic = final[0], final[-1]
    weight = logistic.coef_[-1] - logistic.coef_[0]
    parts = scaler.transform(X.iloc[held]) * weight
importance = pd.Series(np.abs(parts).mean(0), index=FEATURES).sort_values()
fig, axis = plt.subplots(figsize=(7, 3))
axis.barh(importance.index, importance.values)
axis.set_title("Average effect of each signal on the score")
plt.tight_layout()
plt.show()

# %% [markdown]
# ## 12. Saving the model
#
# The model is retrained on every pair and saved for the application, with the cut-offs that turn a
# score into words.

# %%
everything = np.arange(len(pairs))
product = train(CANDIDATES[CHOSEN], X, everything)
folder = MODELS / "matching"
folder.mkdir(exist_ok=True)
all_scores = predict(product, X, everything)
meta = {"model": CHOSEN, "features": FEATURES,
        "percentiles": np.quantile(all_scores, np.linspace(0, 1, 101)).round(5).tolist()}
product.booster_.save_model(str(folder / "model.txt"))
(folder / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
reloaded = lgb.Booster(model_file=str(folder / "model.txt"))
assert np.allclose(reloaded.predict(X), all_scores)
print("saved to models/matching, and the saved model gives the same scores")

# %% [markdown]
# ## What we keep
#
# - **The dataset's own split leaks**: 476 of its 477 test CVs were already in training. We split
#   again, by CV.
# - **Its labels can be guessed from the ad alone**: a model that never sees the CV scores higher
#   than any of ours over all pairs. Figures computed that way flatter whoever learns the ads.
# - **For one given ad**, our model ranks the better CV higher **60 %** of the time on CVs never
#   seen and **63 %** on ads never seen; the weights set by hand, 59 % and 60 %; chance, 50 %.
#   The gain is clear only on ads never seen. On CVs never seen it is +0.6 point, and its interval
#   contains zero.
# - **Showing more of the required skills stops raising the model's score** above half of them,
#   because the labels themselves do not rise above a quarter. No way of training changes that.
#   The weights set by hand keep rising with each skill shown.
# - **Kept: gradient boosting with monotone constraints.** Its score never drops when a signal
#   rises. Models without that condition were up to 4 points better in cross-validation, but lowered
#   the score in up to 27 % of cases where the CV showed more.
# - **The reranker is dropped**: it adds nothing on the same-ad measure.
# - **Limits**: English, mostly IT, noisy labels, no licence stated. The score says how well a CV
#   answers the text of an ad, never the chances of being hired.
# - **In the application** (decided after this notebook): the score shown is the one by the written
#   rules, with the points of each item, and the learned model appears beside it as a rank. A
#   candidate who adds a required skill must see the score move.
