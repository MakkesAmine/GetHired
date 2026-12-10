# %% [markdown]
# # 09. Can we estimate the salary of a job offer?
#
# A **regression** problem: the answer is a number. Many French offers announce a salary, many do
# not; a model could give the candidate an order of magnitude.
#
# On the way: linear regression, loss functions (squared, absolute, Huber), regularisation
# (Ridge, Lasso), gradient boosting, and how to read a regression error.
#
# All amounts are gross, per year, in thousands of euros (k€).

# %%
import gc
import logging
import os
import sys
import time
from pathlib import Path

ROOT = Path.cwd().parent
sys.path.insert(0, str(ROOT))
os.environ["MLFLOW_DISABLE_AGENT_HINT"] = "1"

import lightgbm as lgb
import matplotlib.pyplot as plt
import mlflow
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import Lasso, LinearRegression, Ridge
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sklearn.preprocessing import OneHotEncoder

from ml.offers import (
    add_texts,
    drop_duplicate_offers,
    experience_years,
    load_offers,
    split_by_date,
)
from ml.salary import parse_salary

SEED = 42
plt.rcParams["figure.dpi"] = 80

for noisy in ("mlflow", "alembic"):
    logging.getLogger(noisy).setLevel(logging.ERROR)
mlflow.set_tracking_uri(f"sqlite:///{(ROOT / 'mlflow.db').as_posix()}")
_ = mlflow.set_experiment("09-salary")

# %% [markdown]
# ## 1. From a sentence to a number
#
# The salary is written as text ("Mensuel de 2000.0 Euros sur 12.0 mois"). `ml/salary.py` turns it
# into a yearly amount, and gives **nothing** rather than a doubtful value.

# %%
extra = [
    "salaire.libelle", "dureeTravailLibelleConverti", "typeContrat",
    "experienceLibelle", "lieuTravail.codePostal",
]
RAW = ROOT / "data" / "raw" / "france-travail-offers"
offers = drop_duplicate_offers(load_offers(RAW, extra_columns=extra))
offers["salary"] = offers["salaire.libelle"].map(parse_salary).astype(float) / 1000

announced = offers["salaire.libelle"].notna()
print(f"unique offers: {len(offers):,}")
print(f"with a salary label: {announced.sum():,} ({announced.mean():.1%})")
print(f"of which readable and plausible: {offers.salary.notna().sum():,} "
      f"({offers.salary.notna().sum() / announced.sum():.1%})")

# %% [markdown]
# We keep full-time offers only, so that the amounts can be compared.

# %%
data = offers[offers.salary.notna() & (offers.dureeTravailLibelleConverti == "Temps plein")].copy()
print(f"full-time offers with a salary: {len(data):,}")
del offers, announced  # frees the memory held by the other offers
_ = gc.collect()
print(data.salary.describe().round(1).to_string())

data.salary.clip(upper=80).plot.hist(bins=65, figsize=(8, 3.5), title="Yearly gross salary (k€, cut at 80)")
plt.tight_layout()
plt.show()

# %% [markdown]
# Most salaries are close to the legal minimum, with a long tail to the right. That tail matters
# for the choice of the loss function.

# %% [markdown]
# ## 2. What the model is allowed to see

# %%
data["job_group"] = data.rome_code.str[:3]
data["department"] = data["lieuTravail.codePostal"].fillna("").str[:2]
data["contract"] = data.typeContrat.fillna("")
years = data.experienceLibelle.map(experience_years).astype(float)
data["years_unknown"] = years.isna().astype(int)
data["years"] = years.fillna(0).clip(upper=10)

CATEGORIES = ["sector", "job_group", "department", "contract"]
NUMBERS = ["years", "years_unknown"]

older, newer = split_by_date(data, test_share=0.2)
train = older.sample(min(60_000, len(older)), random_state=SEED)
test = newer.sample(min(15_000, len(newer)), random_state=SEED)
train, test = add_texts(RAW, train, test)  # the titles, for these offers only
y_train, y_test = train.salary.to_numpy(), test.salary.to_numpy()
print(f"train: {len(train):,}   test (newer offers): {len(test):,}")

features = ColumnTransformer([
    ("categories", OneHotEncoder(handle_unknown="ignore", min_frequency=20), CATEGORIES),
    ("title", TfidfVectorizer(max_features=3_000, min_df=5, strip_accents="unicode"), "title"),
    ("numbers", "passthrough", NUMBERS),
])
x_train = features.fit_transform(train).astype(np.float32).tocsr()
x_test = features.transform(test).astype(np.float32).tocsr()
names = features.get_feature_names_out()
print(f"{x_train.shape[1]:,} features: job, place, contract, experience, words of the title")

# %%
results = {}


def record(name, predicted, seconds, params):
    scores = {
        "mean_error_ke": mean_absolute_error(y_test, predicted),
        "rmse_ke": root_mean_squared_error(y_test, predicted),
        "r2": r2_score(y_test, predicted),
        "within_10_percent": float(np.mean(np.abs(predicted - y_test) <= 0.1 * y_test)),
        "fit_seconds": seconds,
    }
    results[name] = scores
    with mlflow.start_run(run_name=name):
        mlflow.log_params(params)
        mlflow.log_metrics(scores)
    print(f"{name}: mean error {scores['mean_error_ke']:.2f} k€, R² {scores['r2']:.3f}")


# %% [markdown]
# ## 3. A baseline: always answer the median salary

# %%
record("always the median", np.full(len(y_test), np.median(y_train)), 0.0, {"model": "median"})

# %% [markdown]
# ## 4. Loss functions: what does a mistake cost?
#
# Training means finding the settings that make the **loss** as small as possible. Three common ones:

# %%
error = np.linspace(-6, 6, 300)
delta = 2.0
huber = np.where(np.abs(error) <= delta, 0.5 * error**2, delta * (np.abs(error) - 0.5 * delta))
plt.figure(figsize=(7, 3.8))
plt.plot(error, 0.5 * error**2, label="squared (MSE): a big error costs enormously")
plt.plot(error, np.abs(error), label="absolute (MAE): cost grows in a straight line")
plt.plot(error, huber, label="Huber: squared when small, straight when big")
plt.xlabel("error (k€)")
plt.ylabel("cost")
plt.legend(fontsize=8)
plt.tight_layout()
plt.show()

# %% [markdown]
# ## 5. Linear regression
#
# The predicted salary is a sum: a starting value, plus one weight for each thing true about the
# offer (this job, this place, this word in the title). It minimises the squared error.

# %%
start = time.perf_counter()
linear = LinearRegression().fit(x_train, y_train)
record("linear regression", linear.predict(x_test), time.perf_counter() - start, {"model": "linear"})

# %% [markdown]
# ## 6. Regularisation: Ridge and Lasso
#
# With thousands of features, some weights become large to explain a handful of offers.
# **Ridge** penalises the square of the weights (it shrinks them all). **Lasso** penalises their
# absolute value (it sets many of them to exactly zero).
#
# The strength is chosen on a validation set cut from the training data, never on the test set.

# %%
fit_part, check_part = split_by_date(train, test_share=0.2)
x_fit = features.transform(fit_part).astype(np.float32).tocsr()
x_check = features.transform(check_part).astype(np.float32).tocsr()

alphas = [0.01, 0.1, 1, 10, 100]
errors = [
    mean_absolute_error(check_part.salary, Ridge(alpha=a).fit(x_fit, fit_part.salary).predict(x_check))
    for a in alphas
]
best_alpha = alphas[int(np.argmin(errors))]
print(pd.Series(errors, index=pd.Index(alphas, name="alpha"), name="validation error (k€)").round(3).to_string())
print("chosen:", best_alpha)

start = time.perf_counter()
ridge = Ridge(alpha=best_alpha).fit(x_train, y_train)
record("ridge", ridge.predict(x_test), time.perf_counter() - start, {"model": "ridge", "alpha": best_alpha})

start = time.perf_counter()
lasso = Lasso(alpha=0.002, max_iter=3_000).fit(x_train, y_train)
record("lasso", lasso.predict(x_test), time.perf_counter() - start, {"model": "lasso", "alpha": 0.002})

# %%
weights = pd.DataFrame({
    "linear": np.abs(linear.coef_),
    "ridge": np.abs(ridge.coef_),
    "lasso": np.abs(lasso.coef_),
})
pd.DataFrame({
    "largest weight (k€)": weights.max(),
    "features actually used": (weights > 1e-8).sum(),
}).round(1)

# %% [markdown]
# Without regularisation, some weights are huge. Ridge pulls them down. Lasso gets almost the same
# error while using only about one feature in ten: it selects.

# %% [markdown]
# A linear model can be read. The words and categories that raise or lower the estimate the most:

# %%
order = np.argsort(ridge.coef_)
clean = [n.split("__", 1)[1] for n in names]
print("lower the salary:", ", ".join(f"{clean[i]} ({ridge.coef_[i]:+.1f})" for i in order[:8]))
print("raise the salary:", ", ".join(f"{clean[i]} ({ridge.coef_[i]:+.1f})" for i in order[::-1][:8]))

# %% [markdown]
# ## 7. Gradient boosting, with the three loss functions

# %%
for label, params in {
    "boosting, squared loss": {"objective": "regression"},
    "boosting, absolute loss": {"objective": "mae"},
    "boosting, Huber loss": {"objective": "huber", "alpha": delta},
}.items():
    model = lgb.LGBMRegressor(
        n_estimators=600, learning_rate=0.05, num_leaves=63, colsample_bytree=0.5,
        random_state=SEED, n_jobs=6, verbose=-1, **params,
    )
    start = time.perf_counter()
    model.fit(x_train, y_train)
    record(label, model.predict(x_test), time.perf_counter() - start, params)
    if params["objective"] == "huber":
        best_boosting = model

# %% [markdown]
# ## 8. Comparison

# %%
table = pd.DataFrame(results).T
table.style.format({
    "mean_error_ke": "{:.2f}", "rmse_ke": "{:.2f}", "r2": "{:.3f}",
    "within_10_percent": "{:.0%}", "fit_seconds": "{:.0f}",
})

# %% [markdown]
# Each loss gets what it asks for: the squared loss gives the smallest RMSE (the measure that
# punishes big errors), the absolute loss gives the smallest mean error.

# %% [markdown]
# ## 9. Where it goes wrong

# %%
predicted = best_boosting.predict(x_test)
shown = np.random.default_rng(SEED).choice(len(y_test), size=min(3_000, len(y_test)), replace=False)
figure, axes = plt.subplots(1, 2, figsize=(11, 4))
axes[0].scatter(y_test[shown], predicted[shown], s=5, alpha=0.25)
axes[0].plot([15, 90], [15, 90], color="grey", linewidth=1)
axes[0].set(xlim=(15, 90), ylim=(15, 90), xlabel="announced (k€)", ylabel="predicted (k€)")

bands = pd.cut(y_test, [0, 23, 26, 30, 40, 60, 200])
by_band = pd.Series(np.abs(predicted - y_test)).groupby(bands, observed=True).mean()
by_band.plot.bar(ax=axes[1], rot=0, title="mean error (k€) by real salary band")
axes[1].set_xlabel("real salary (k€)")
plt.tight_layout()
plt.show()

# %%
for name, row in table.iterrows():
    print(f"{name:26s} mean error {row.mean_error_ke:.2f} k€   within 10%: {row.within_10_percent:.0%}")

# %% [markdown]
# ## 10. Decision: the salary estimate does not go into the product
#
# The error is small for salaries close to the legal minimum, which are most of the offers. It
# grows very fast above that: the model pulls every well-paid job towards the average. A single
# average error hides this, and a candidate looking at a senior position would be misled.

# %%
print(by_band.round(1).rename_axis("real salary (k€)").rename("mean error (k€)").to_string())
