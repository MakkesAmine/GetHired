# %% [markdown]
# # 08. Which sector does a job offer belong to?
#
# A first supervised learning problem on real data: from the title and the text of a French job
# offer, predict its sector (14 classes, the first letter of its ROME job code).
#
# On the way: train/test split, data leakage, logistic regression and its loss function,
# regularisation, cross-validation, decision trees, overfitting, the bias-variance trade-off,
# gradient boosting, precision and recall.
#
# No offer text and no company name is printed.

# %%
import gc
import logging
import os
import sys
import time
import warnings
from pathlib import Path

ROOT = Path.cwd().parent
sys.path.insert(0, str(ROOT))
os.environ["MLFLOW_DISABLE_AGENT_HINT"] = "1"

import lightgbm as lgb
import matplotlib.pyplot as plt
import mlflow
import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    ConfusionMatrixDisplay,
    accuracy_score,
    classification_report,
    f1_score,
    log_loss,
    recall_score,
)
from sklearn.model_selection import cross_validate, learning_curve, train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.tree import DecisionTreeClassifier

from ml.offers import SECTORS, add_texts, drop_duplicate_offers, load_offers, split_by_date

SEED = 42
TRAIN_SIZE, TEST_SIZE = 30_000, 7_500
plt.rcParams["figure.dpi"] = 80

for noisy in ("mlflow", "alembic"):
    logging.getLogger(noisy).setLevel(logging.ERROR)
mlflow.set_tracking_uri(f"sqlite:///{(ROOT / 'mlflow.db').as_posix()}")
_ = mlflow.set_experiment("08-offer-sector")

# %% [markdown]
# ## 1. The data

# %%
RAW = ROOT / "data" / "raw" / "france-travail-offers"
offers = load_offers(RAW)  # a light card per offer; the text is read later, for samples only
print(f"{len(offers):,} offers, from {offers.created_at.min()[:10]} to {offers.created_at.max()[:10]}")

share = offers.sector.map(SECTORS).value_counts(normalize=True).sort_values()
print(f"the largest sector has {share.iloc[-1] / share.iloc[0]:.0f} times more offers than the smallest")
share.plot.barh(figsize=(8, 4.5), title="Share of offers per sector")
plt.tight_layout()
plt.show()

# %% [markdown]
# The classes are very unbalanced. So accuracy alone is not enough: we also look at the
# **macro F1**, which gives every sector the same weight.

# %% [markdown]
# ## 2. Data leakage: the same offer in train and in test
#
# Agencies publish the same offer many times, changing only a reference number or a date.

# %%
unique = drop_duplicate_offers(offers)
copies = len(offers) - len(unique)
print(f"{copies:,} offers are copies of another one ({copies / len(offers):.1%})")


# %% [markdown]
# We train the same model three times, changing only **how the data is split**:
#
# 1. all offers, copies included, split at random;
# 2. copies removed, split at random;
# 3. copies removed, split **by date**: learn on older offers, test on newer ones. This is the
#    honest one, because in real life the model meets offers that did not exist when it learned.

# %%
def texts(frame):
    return (frame.title + ". " + frame.description).tolist()


def tfidf(max_features=40_000):
    """Words and pairs of words, weighted by how specific they are to a document."""
    return TfidfVectorizer(
        ngram_range=(1, 2), min_df=3, max_features=max_features,
        sublinear_tf=True, strip_accents="unicode", dtype=np.float32,  # half the memory
    )


def logistic(alpha=0.25, **options):
    """`alpha` is the strength of the regularisation (see section 5)."""
    return make_pipeline(tfidf(), LogisticRegression(alpha=alpha, max_iter=300, **options))


def random_split(frame):
    sample = frame.sample(TRAIN_SIZE + TEST_SIZE, random_state=SEED)
    return train_test_split(
        sample, test_size=TEST_SIZE, random_state=SEED, stratify=sample.sector
    )


def date_split(frame):
    older, newer = split_by_date(frame, test_share=0.2)
    return older.sample(TRAIN_SIZE, random_state=SEED), newer.sample(TEST_SIZE, random_state=SEED)


splits = {
    "copies kept, random split": random_split(offers),
    "copies removed, random split": random_split(unique),
    "copies removed, split by date": date_split(unique),
}
del offers, unique  # only the samples are needed from here on
_ = gc.collect()
parts = add_texts(RAW, *[part for pair in splits.values() for part in pair])
splits = {name: (parts[2 * i], parts[2 * i + 1]) for i, name in enumerate(splits)}

rows = []
for name, (train, test) in splits.items():
    model = logistic().fit(texts(train), train.sector)
    predicted = model.predict(texts(test))
    twins = test.fingerprint.isin(train.fingerprint).mean()  # same text, numbers aside
    rows.append({
        "split": name,
        "test offers already seen": twins,
        "accuracy": accuracy_score(test.sector, predicted),
        "macro F1": f1_score(test.sector, predicted, average="macro"),
    })
    del model
    _ = gc.collect()

leakage = pd.DataFrame(rows).set_index("split")
leakage.style.format({"test offers already seen": "{:.1%}", "accuracy": "{:.3f}", "macro F1": "{:.3f}"})

# %% [markdown]
# From here on we use only the third split. Its test set is never used to choose a setting.

# %%
train, test = splits["copies removed, split by date"]
del splits, parts  # frees the offers of the two other splits
_ = gc.collect()
y_train, y_test = train.sector, test.sector
x_train, x_test = texts(train), texts(test)
print(f"train: {len(train):,} offers up to {train.created_at.max()[:10]}")
print(f"test:  {len(test):,} offers from {test.created_at.min()[:10]}")

results = {}


def record(name, predicted, seconds, params):
    scores = {
        "accuracy": accuracy_score(y_test, predicted),
        "macro_f1": f1_score(y_test, predicted, average="macro"),
        "fit_seconds": seconds,
    }
    results[name] = scores
    with mlflow.start_run(run_name=name):
        mlflow.log_params(params)
        mlflow.log_metrics(scores)
    print(f"{name}: accuracy {scores['accuracy']:.3f}, macro F1 {scores['macro_f1']:.3f}")


# %% [markdown]
# ## 3. A baseline to beat
#
# Always answer the most frequent sector. A model that does not beat this has learned nothing.

# %%
dummy = DummyClassifier(strategy="most_frequent").fit(x_train, y_train)
record("always the biggest sector", dummy.predict(x_test), 0.0, {"model": "dummy"})

# %% [markdown]
# ## 4. Logistic regression
#
# For each sector the model gives every word a weight, adds up the weights of the words in the
# offer, and turns the 14 totals into probabilities (the *softmax*). Training looks for the weights
# that minimise the **cross-entropy loss**: minus the logarithm of the probability given to the
# right answer. A confident wrong answer costs a lot.

# %%
start = time.perf_counter()
logreg = logistic().fit(x_train, y_train)
seconds = time.perf_counter() - start
record("logistic regression", logreg.predict(x_test), seconds, {"model": "logreg", "alpha": 0.25})
print(f"cross-entropy loss, train: {log_loss(y_train, logreg.predict_proba(x_train)):.3f}")
print(f"cross-entropy loss, test:  {log_loss(y_test, logreg.predict_proba(x_test)):.3f}")

# %% [markdown]
# The words that weigh most for three sectors, to see what the model learned:

# %%
words = logreg[0].get_feature_names_out()
classes = list(logreg[1].classes_)
for letter in ["J", "F", "G"]:
    top = np.argsort(logreg[1].coef_[classes.index(letter)])[::-1][:10]
    print(f"{SECTORS[letter]}: {', '.join(words[top])}")

# %% [markdown]
# ## 5. Regularisation, chosen by cross-validation
#
# Regularisation penalises large weights, so that the model cannot rely too much on a few rare
# words. `alpha` sets how strong the penalty is.
#
# To choose it without touching the test set we use **5-fold cross-validation**: cut the training
# data in 5, train on 4 parts, measure on the 5th, five times. The vocabulary is rebuilt inside
# each fold, so nothing from the measured part leaks into training.

# %%
subset = train.sample(8_000, random_state=SEED)
alphas = [30, 3, 0.3, 0.03, 0.003]
curve = []
for alpha in alphas:
    scores = cross_validate(
        logistic(alpha), texts(subset), subset.sector, cv=5, scoring="accuracy",
        return_train_score=True, n_jobs=1,
    )
    curve.append((scores["train_score"].mean(), scores["test_score"].mean()))
curve = np.array(curve)
best_alpha = alphas[int(np.argmax(curve[:, 1]))]

plt.figure(figsize=(7, 4))
plt.semilogx(alphas, curve[:, 0], "o-", label="on the data it learned")
plt.semilogx(alphas, curve[:, 1], "o-", label="on the held-out fold")
plt.gca().invert_xaxis()
plt.xlabel("alpha (left: strong regularisation, right: weak)")
plt.ylabel("accuracy")
plt.title("Regularisation, 5-fold cross-validation")
plt.legend()
plt.tight_layout()
plt.show()

print(f"best on the held-out folds: alpha = {best_alpha}")
pd.DataFrame(curve, index=pd.Index(alphas, name="alpha"), columns=["train", "validation"]).round(3)

# %% [markdown]
# Read the table from top to bottom. With strong regularisation the model is too simple and is
# mediocre even on what it learned: **underfitting** (high bias). With weak regularisation it gets
# the training data almost perfectly, and the gap with the held-out fold grows: **overfitting**
# (high variance). We now train on all the training data with the chosen value.

# %%
start = time.perf_counter()
tuned = logistic(best_alpha).fit(x_train, y_train)
record("logistic regression, tuned", tuned.predict(x_test), time.perf_counter() - start,
       {"model": "logreg", "alpha": best_alpha})

# %% [markdown]
# ## 6. A decision tree, and overfitting in plain sight
#
# A tree asks yes/no questions ("does the offer contain *infirmier*?"). The deeper it goes, the
# more it can memorise.

# %%
tree_part = train.sample(8_000, random_state=SEED)
fit_part, check_part = train_test_split(tree_part, test_size=2_000, random_state=SEED)
vectorizer = tfidf(max_features=5_000).fit(texts(fit_part))
x_fit, x_check = vectorizer.transform(texts(fit_part)), vectorizer.transform(texts(check_part))

depths = [2, 4, 8, 16, 32, 64, 128]
tree_curve = []
for depth in depths:
    tree = DecisionTreeClassifier(max_depth=depth, random_state=SEED).fit(x_fit, fit_part.sector)
    tree_curve.append((tree.score(x_fit, fit_part.sector), tree.score(x_check, check_part.sector)))
tree_curve = np.array(tree_curve)

plt.figure(figsize=(7, 4))
plt.plot(depths, tree_curve[:, 0], "o-", label="on the data it learned")
plt.plot(depths, tree_curve[:, 1], "o-", label="on new data")
plt.xscale("log", base=2)
plt.xlabel("maximum depth of the tree")
plt.ylabel("accuracy")
plt.title("A deeper tree memorises, it does not understand better")
plt.legend()
plt.tight_layout()
plt.show()

pd.DataFrame(tree_curve, index=pd.Index(depths, name="max depth"), columns=["train", "new data"]).round(3)

# %% [markdown]
# ## 7. Bias and variance: would more data help?
#
# Learning curves: the same model trained on more and more offers.

# %%
pool = train.sample(10_000, random_state=SEED)
sizes = [500, 1_000, 2_000, 4_000, 6_600]
contenders = {
    "logistic regression": logistic(),
    "deep decision tree": make_pipeline(tfidf(5_000), DecisionTreeClassifier(random_state=SEED)),
}
figure, axes = plt.subplots(1, 2, figsize=(11, 3.8), sharey=True)
for axis, (name, model) in zip(axes, contenders.items()):
    n, train_scores, valid_scores = learning_curve(
        model, texts(pool), pool.sector, train_sizes=sizes, cv=3, shuffle=True,
        random_state=SEED, n_jobs=1,
    )
    axis.plot(n, train_scores.mean(axis=1), "o-", label="train")
    axis.plot(n, valid_scores.mean(axis=1), "o-", label="validation")
    axis.set_title(name)
    axis.set_xlabel("training offers")
axes[0].set_ylabel("accuracy")
axes[0].legend()
plt.tight_layout()
plt.show()

# %% [markdown]
# A large gap between the two lines is **variance** (the model depends too much on the examples it
# saw; more data helps). Two low lines close together would be **bias** (the model is too simple;
# more data would not help).

# %% [markdown]
# ## 8. Gradient boosting
#
# Many small trees built one after the other, each one correcting the errors of those before it.
# We watch the loss on a validation set and stop when it stops going down (**early stopping**):
# past that point, new trees only memorise.

# %%
older, validation = split_by_date(train, test_share=0.15)
boost_vectorizer = tfidf(max_features=8_000).fit(texts(older))
x_older = boost_vectorizer.transform(texts(older)).astype(np.float32)
x_valid = boost_vectorizer.transform(texts(validation)).astype(np.float32)
x_new = boost_vectorizer.transform(x_test).astype(np.float32)

# LightGBM 4.7 calls `eval_set` deprecated, but its replacement (`eval_X`, `eval_y`) does not
# accept text labels, so we keep `eval_set` and silence that one warning.
warnings.filterwarnings("ignore", message="The argument 'eval_set' is deprecated")

history = {}
booster = lgb.LGBMClassifier(
    n_estimators=300, learning_rate=0.1, num_leaves=31, colsample_bytree=0.3,
    max_bin=63, histogram_pool_size=256,  # keeps memory low with thousands of features
    random_state=SEED, n_jobs=6, verbose=-1,
)
start = time.perf_counter()
booster.fit(
    x_older, older.sector,
    eval_set=[(x_older, older.sector), (x_valid, validation.sector)],
    eval_names=["train", "validation"],
    callbacks=[lgb.early_stopping(20, verbose=False), lgb.record_evaluation(history)],
)
seconds = time.perf_counter() - start
record("gradient boosting", booster.predict(x_new), seconds,
       {"model": "lightgbm", "trees": booster.best_iteration_})

plt.figure(figsize=(7, 4))
for part in ["train", "validation"]:
    plt.plot(history[part]["multi_logloss"], label=part)
plt.axvline(booster.best_iteration_, color="grey", linestyle="--", label="stop here")
plt.xlabel("number of boosting rounds")
plt.ylabel("cross-entropy loss")
plt.legend()
plt.tight_layout()
plt.show()

# %% [markdown]
# ## 9. Precision and recall, sector by sector
#
# - **Precision**: when the model says "Health", how often is it right?
# - **Recall**: of all the Health offers, how many did it find?
# - **F1**: a single number that is high only if both are.

# %%
letters = sorted(SECTORS)
names = [SECTORS[letter] for letter in letters]
predicted = tuned.predict(x_test)
report = pd.DataFrame(
    classification_report(y_test, predicted, labels=letters, output_dict=True, zero_division=0)
).T.loc[letters]
report.index = names
report[["precision", "recall", "f1-score", "support"]].sort_values("f1-score").round(2)

# %%
figure, axis = plt.subplots(figsize=(11, 10))
ConfusionMatrixDisplay.from_predictions(
    y_test, predicted, labels=letters, display_labels=names, normalize="true",
    values_format=".0%", ax=axis, colorbar=False, cmap="Blues", text_kw={"fontsize": 7},
    xticks_rotation=90,
)
axis.set_title("Rows: real sector. Columns: predicted sector.")
plt.tight_layout()
plt.show()

# %% [markdown]
# ## 10. Fixing a weakness: the rare sectors
#
# The smallest sectors are rarely found: with so few examples, the model learns that guessing them
# is seldom worth it. One remedy is to make a mistake on a rare sector **cost more** in the loss
# (`class_weight="balanced"`). We decide on a validation set, not on the test set.

# %%
fit_set, validation_set = split_by_date(train, test_share=0.2)
choice = {}
for label, weight in [("every offer counts the same", None), ("rare sectors count more", "balanced")]:
    model = logistic(best_alpha, class_weight=weight).fit(texts(fit_set), fit_set.sector)
    guess = model.predict(texts(validation_set))
    choice[label] = {
        "accuracy": accuracy_score(validation_set.sector, guess),
        "macro F1": f1_score(validation_set.sector, guess, average="macro"),
    }
pd.DataFrame(choice).T.round(3)

# %%
start = time.perf_counter()
balanced = logistic(best_alpha, class_weight="balanced").fit(x_train, y_train)
record("logistic regression, rare sectors count more", balanced.predict(x_test),
       time.perf_counter() - start, {"model": "logreg", "alpha": best_alpha, "class_weight": "balanced"})

recall = pd.DataFrame(
    {
        "offers in the test set": y_test.value_counts().reindex(letters, fill_value=0).to_numpy(),
        "recall before": recall_score(y_test, predicted, labels=letters, average=None, zero_division=0),
        "recall after": recall_score(
            y_test, balanced.predict(x_test), labels=letters, average=None, zero_division=0
        ),
    },
    index=names,
)
recall.sort_values("offers in the test set").head(6).round(2)

# %% [markdown]
# ## 11. Comparison

# %%
table = pd.DataFrame(results).T
table.style.format({"accuracy": "{:.3f}", "macro_f1": "{:.3f}", "fit_seconds": "{:.0f}"})

# %%
for name, row in table.iterrows():
    print(f"{name:46s} accuracy {row.accuracy:.1%}  macro F1 {row.macro_f1:.3f}")

# %% [markdown]
# ## What we keep
#
# - Copies must be removed, and the test offers must be newer than the training ones. Otherwise
#   the score is flattering.
# - Logistic regression does best. Gradient boosting is slightly behind: on long texts, a simple
#   linear model is hard to beat. The regularisation strength chosen by cross-validation changes
#   the test score very little.
# - Giving more weight to rare sectors helps the mid-sized ones (banking, communication) and raises
#   the macro F1 a little. **The rarest sectors stay mostly unfound**: they have too few examples.
# - It could later help tell whether a CV and an offer belong to the same field. It has only been
#   tested on offers, so how well it does on CVs remains to be measured.
