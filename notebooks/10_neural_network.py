# %% [markdown]
# # 10. Inside a neural network
#
# Same question as notebook 08 (which sector is this job offer?), answered by a neural network that
# we first write by hand, then in PyTorch.
#
# On the way: neurons, activation functions, forward pass, cross-entropy loss, backpropagation,
# gradient descent, SGD and Adam, overfitting, dropout, early stopping.

# %%
import gc
import logging
import os
import sys
from pathlib import Path

ROOT = Path.cwd().parent
sys.path.insert(0, str(ROOT))
os.environ["MLFLOW_DISABLE_AGENT_HINT"] = "1"

import matplotlib.pyplot as plt
import mlflow
import numpy as np
import pandas as pd
import torch
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.preprocessing import LabelEncoder, StandardScaler
from torch import nn

from ml.nn import NumpyMLP
from ml.offers import add_texts, drop_duplicate_offers, load_offers, split_by_date

SEED = 42
torch.manual_seed(SEED)
plt.rcParams["figure.dpi"] = 80

for noisy in ("mlflow", "alembic"):
    logging.getLogger(noisy).setLevel(logging.ERROR)
mlflow.set_tracking_uri(f"sqlite:///{(ROOT / 'mlflow.db').as_posix()}")
_ = mlflow.set_experiment("10-neural-network")

# %% [markdown]
# ## 1. From text to numbers
#
# A network only handles numbers. Each offer becomes a TF-IDF vector (which words, how specific),
# then is compressed to 128 numbers (SVD). Three parts, in time order: **fit** (the network learns
# from it), **validation** (we choose settings on it), **test** (touched only at the end).

# %%
RAW = ROOT / "data" / "raw" / "france-travail-offers"
offers = drop_duplicate_offers(load_offers(RAW))
older, newer = split_by_date(offers, test_share=0.2)
learn = older.sample(24_000, random_state=SEED)
fit, validation = split_by_date(learn, test_share=0.17)
test = newer.sample(6_000, random_state=SEED)
print(f"fit {len(fit):,}   validation {len(validation):,}   test {len(test):,}")
encoder = LabelEncoder().fit(offers.sector)
del offers, older, newer, learn  # only the samples are needed from here on
_ = gc.collect()
fit, validation, test = add_texts(RAW, fit, validation, test)


def texts(frame):
    return (frame.title + ". " + frame.description).tolist()


vectorizer = TfidfVectorizer(
    ngram_range=(1, 2), min_df=3, max_features=40_000, sublinear_tf=True, strip_accents="unicode"
)
sparse_fit = vectorizer.fit_transform(texts(fit))
svd = TruncatedSVD(n_components=128, random_state=SEED)
scaler = StandardScaler()
x_fit = scaler.fit_transform(svd.fit_transform(sparse_fit))


def to_vectors(frame):
    return scaler.transform(svd.transform(vectorizer.transform(texts(frame))))


x_val, x_test = to_vectors(validation), to_vectors(test)
y_fit, y_val, y_test = (encoder.transform(f.sector) for f in (fit, validation, test))
N_CLASSES = len(encoder.classes_)
print(f"each offer is now {x_fit.shape[1]} numbers; {N_CLASSES} possible sectors")

# %% [markdown]
# ## 2. One neuron, and the activation function
#
# A neuron computes a weighted sum of its inputs, then passes it through an **activation
# function**. Without it, stacking layers would be pointless: a sum of sums is still a sum.

# %%
z = torch.linspace(-5, 5, 400, requires_grad=True)
activations = {"sigmoid": torch.sigmoid, "tanh": torch.tanh, "ReLU": torch.relu,
               "GELU": nn.functional.gelu}
figure, axes = plt.subplots(1, 2, figsize=(11, 3.6))
for name, function in activations.items():
    output = function(z)
    slope = torch.autograd.grad(output.sum(), z)[0]
    axes[0].plot(z.detach(), output.detach(), label=name)
    axes[1].plot(z.detach(), slope, label=name)
axes[0].set_title("activation")
axes[1].set_title("its slope (what learning flows through)")
axes[0].legend()
plt.tight_layout()
plt.show()

# %% [markdown]
# The slope of the sigmoid is never above 0.25. Through several layers these small numbers are
# multiplied together and the signal fades (**vanishing gradient**). ReLU keeps a slope of 1.

# %% [markdown]
# ## 3. A network written by hand
#
# `ml/nn.py`, about sixty lines of NumPy: 128 inputs → 64 hidden neurons (ReLU) → 14 outputs.
#
# Each training step:
# 1. **forward**: compute the 14 probabilities;
# 2. **loss**: cross-entropy, large when the right sector gets a low probability;
# 3. **backpropagation**: apply the chain rule from the output back to the input to get, for every
#    weight, the direction that lowers the loss;
# 4. **gradient descent**: move every weight a little in that direction.

# %%
model = NumpyMLP(128, 64, N_CLASSES, seed=SEED)
rng = np.random.default_rng(SEED)
history = []
for epoch in range(12):
    order = rng.permutation(len(x_fit))
    for start in range(0, len(order), 128):
        batch = order[start:start + 128]
        model.step(model.gradients(x_fit[batch], y_fit[batch]), learning_rate=0.1)
    history.append((model.loss(x_fit, y_fit), model.loss(x_val, y_val)))

history = np.array(history)
plt.figure(figsize=(7, 3.6))
plt.plot(history[:, 0], label="fit")
plt.plot(history[:, 1], label="validation")
plt.xlabel("epoch (one pass over the data)")
plt.ylabel("cross-entropy loss")
plt.legend()
plt.tight_layout()
plt.show()
by_hand = accuracy_score(y_val, model.predict_proba(x_val).argmax(axis=1))
print(f"validation accuracy of the hand-written network: {by_hand:.3f}")

# %% [markdown]
# ## 4. Is our backpropagation right?
#
# PyTorch computes gradients automatically. On the same weights and the same offers, the two must
# agree.

# %%
sample_x, sample_y = x_fit[:256], y_fit[:256]
weights = {k: torch.tensor(v, requires_grad=True) for k, v in model.weights.items()}
hidden = torch.relu(torch.tensor(sample_x) @ weights["W1"] + weights["b1"])
loss = nn.functional.cross_entropy(hidden @ weights["W2"] + weights["b2"], torch.tensor(sample_y))
loss.backward()
ours = model.gradients(sample_x, sample_y)
for name in weights:
    print(f"{name}: largest difference with PyTorch = {np.abs(ours[name] - weights[name].grad.numpy()).max():.1e}")

# %% [markdown]
# ## 5. The same in PyTorch, with the choices that matter

# %%
def tensors(x, y):
    return torch.tensor(x, dtype=torch.float32), torch.tensor(y)


data_fit, data_val, data_test = tensors(x_fit, y_fit), tensors(x_val, y_val), tensors(x_test, y_test)


def network(hidden=(256,), activation=nn.ReLU, dropout=0.0):
    layers, width = [], 128
    for size in hidden:
        layers += [nn.Linear(width, size), activation(), nn.Dropout(dropout)]
        width = size
    return nn.Sequential(*layers, nn.Linear(width, N_CLASSES))


def evaluate(net, data):
    net.eval()  # switches dropout off
    with torch.no_grad():
        logits = net(data[0])
    return nn.functional.cross_entropy(logits, data[1]).item(), logits.argmax(1).numpy()


def train(net, optimizer, data, epochs, batch=128):
    inputs, labels = data
    curves = {"train": [], "validation": [], "weights": []}
    for _ in range(epochs):
        net.train()  # switches dropout on
        for index in torch.randperm(len(inputs)).split(batch):
            optimizer.zero_grad()
            nn.functional.cross_entropy(net(inputs[index]), labels[index]).backward()
            optimizer.step()
        curves["train"].append(evaluate(net, data)[0])
        curves["validation"].append(evaluate(net, data_val)[0])
        curves["weights"].append({k: v.clone() for k, v in net.state_dict().items()})
    return curves


# %% [markdown]
# ## 6. SGD, momentum, Adam
#
# - **SGD**: step in the direction of the gradient.
# - **Momentum**: keep some of the previous direction, like a ball rolling downhill.
# - **Adam**: momentum, plus a step size adapted to each weight.

# %%
optimizers = {
    "SGD": lambda p: torch.optim.SGD(p, lr=0.01),
    "SGD with momentum": lambda p: torch.optim.SGD(p, lr=0.01, momentum=0.9),
    "Adam": lambda p: torch.optim.Adam(p, lr=0.001),
}
plt.figure(figsize=(7, 3.8))
for name, make in optimizers.items():
    torch.manual_seed(SEED)
    net = network()
    curves = train(net, make(net.parameters()), data_fit, epochs=15)
    plt.plot(curves["validation"], label=name)
plt.xlabel("epoch")
plt.ylabel("validation loss")
plt.legend()
plt.tight_layout()
plt.show()

# %% [markdown]
# ## 7. Activation functions, on a deeper network

# %%
rows = {}
for name, activation in {"sigmoid": nn.Sigmoid, "tanh": nn.Tanh, "ReLU": nn.ReLU, "GELU": nn.GELU}.items():
    torch.manual_seed(SEED)
    net = network(hidden=(128, 128, 128, 128), activation=activation)
    curves = train(net, torch.optim.Adam(net.parameters(), lr=0.001), data_fit, epochs=8)
    rows[name] = {
        "validation loss after 1 epoch": curves["validation"][0],
        "best validation loss": min(curves["validation"]),
    }
pd.DataFrame(rows).T.round(3)

# %% [markdown]
# ## 8. Overfitting, dropout and early stopping
#
# A large network on only 1,500 offers: it has more than enough weights to learn them by heart.
# **Dropout** switches off a random share of the neurons at each step, so the network cannot rely on
# any single one.

# %%
small = tensors(x_fit[:1_500], y_fit[:1_500])
figure, axes = plt.subplots(1, 3, figsize=(12, 3.5), sharey=True)
overfit = {}
for axis, rate in zip(axes, [0.0, 0.3, 0.6]):
    torch.manual_seed(SEED)
    net = network(hidden=(512, 512), dropout=rate)
    curves = train(net, torch.optim.Adam(net.parameters(), lr=0.001), small, epochs=40, batch=64)
    best = int(np.argmin(curves["validation"]))
    overfit[f"dropout {rate}"] = {
        "best epoch": best + 1,
        "validation loss there": curves["validation"][best],
        "validation loss at the end": curves["validation"][-1],
        "training loss at the end": curves["train"][-1],
    }
    axis.plot(curves["train"], label="train")
    axis.plot(curves["validation"], label="validation")
    axis.axvline(best, color="grey", linestyle="--")
    axis.set_title(f"dropout {rate}")
    axis.set_xlabel("epoch")
axes[0].set_ylabel("loss")
axes[0].legend()
plt.tight_layout()
plt.show()
pd.DataFrame(overfit).T.round(3)

# %% [markdown]
# In all three, the training loss goes to zero while the validation loss goes back **up**: the
# network is memorising. Strong dropout delays this a little, but does not cure it. With so few
# examples, what saves us is **early stopping** (keep the weights of the dashed line, the best
# epoch on validation), or more data.

# %% [markdown]
# ## 9. Final score on the test set

# %%
torch.manual_seed(SEED)
net = network(hidden=(256,), dropout=0.3)
curves = train(net, torch.optim.Adam(net.parameters(), lr=0.001), data_fit, epochs=20)
net.load_state_dict(curves["weights"][int(np.argmin(curves["validation"]))])  # early stopping

predictions = {"neural network, 128 numbers": evaluate(net, data_test)[1]}
logreg_small = LogisticRegression(max_iter=1_000).fit(x_fit, y_fit)
predictions["logistic regression, 128 numbers"] = logreg_small.predict(x_test)
logreg_words = LogisticRegression(alpha=0.25, max_iter=300).fit(sparse_fit, y_fit)
predictions["logistic regression, 40,000 words"] = logreg_words.predict(vectorizer.transform(texts(test)))

final = pd.DataFrame({
    name: {"accuracy": accuracy_score(y_test, p), "macro F1": f1_score(y_test, p, average="macro")}
    for name, p in predictions.items()
}).T
for name, row in final.iterrows():
    with mlflow.start_run(run_name=name):
        mlflow.log_metrics({"accuracy": row["accuracy"], "macro_f1": row["macro F1"]})
    print(f"{name:36s} accuracy {row['accuracy']:.1%}   macro F1 {row['macro F1']:.3f}")

# %% [markdown]
# ## What we keep
#
# - On the same 128 numbers, the network does better than logistic regression: it can combine them
#   in ways a straight line cannot.
# - Logistic regression on the 40,000 words does better than both. Squeezing each offer into 128
#   numbers threw information away.
#
# So **how the text is turned into numbers matters more than the model on top**. That is the
# subject of the next notebooks: embeddings and Transformers.
