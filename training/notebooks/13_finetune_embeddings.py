# %% [markdown]
# # 13. Teaching the embeddings French and English skill names
#
# ESCO gives every skill in French and in English, with synonyms: thousands of pairs of names that
# mean the same thing. We use them to fine-tune the small embedding model chosen in notebook 11,
# with a **contrastive loss**.
#
# **No leakage**: 20 % of the skills are set aside before training. We measure on them only.

# %%
import gc
import json
import logging
import math
import os
import sys
import time
import warnings
from pathlib import Path

ROOT = Path.cwd().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["MLFLOW_DISABLE_AGENT_HINT"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
os.environ["HF_HUB_VERBOSITY"] = "error"
os.environ["USE_HUB_KERNELS"] = "NO"  # never download and run code from the Hub
# the notebook has no progress-bar widget; its warning would print a local path
warnings.filterwarnings("ignore", message="IProgress not found")
os.environ["TOKENIZERS_PARALLELISM"] = "false"

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import torch
import transformers
from sentence_transformers import SentenceTransformer
from torch import nn
from transformers import get_linear_schedule_with_warmup

from ml.retrieval import retrieval_scores

transformers.logging.set_verbosity_error()
transformers.logging.disable_progress_bar()
plt.rcParams["figure.dpi"] = 80
for noisy in ("httpx", "sentence_transformers"):
    logging.getLogger(noisy).setLevel(logging.ERROR)

DEVICE = "cuda"
SEED = 42
CHOICE = json.loads((ROOT / "models" / "embedder-choice.json").read_text(encoding="utf-8"))
MODEL_ID, REVISION = CHOICE["id"], CHOICE["revision"]
QUERY_PREFIX, PASSAGE_PREFIX = CHOICE["query_prefix"], CHOICE["passage_prefix"]
print(f"fine-tuning {CHOICE['name']}, the light model chosen in notebook 11")
OUTPUT = ROOT / "models" / "skill-embedder"
RAW = ROOT / "data" / "raw"
BATCH, EPOCHS, LEARNING_RATE, SCALE = 64, 2, 2e-5, 20.0

# %% [markdown]
# ## 1. The pairs, and the skills set aside

# %%
esco = [json.loads(line) for line in (RAW / "esco" / "skills.jsonl").read_text(encoding="utf-8").splitlines()]
labels_en = [(s.get("labels") or {}).get("en") or "" for s in esco]
labels_fr = [(s.get("labels") or {}).get("fr") or "" for s in esco]
synonyms_en = [(s.get("alt") or {}).get("en") or [] for s in esco]
synonyms_fr = [(s.get("alt") or {}).get("fr") or [] for s in esco]
del esco

rng = np.random.default_rng(SEED)
usable = [i for i in range(len(labels_en)) if labels_en[i] and labels_fr[i]]
held_out = set(rng.choice(usable, size=len(usable) // 5, replace=False).tolist())


def pairs_of(skills):
    """Pairs of names of the same skill: (a name, another name, the skill)."""
    pairs = []
    for i in skills:
        pairs.append((labels_en[i], labels_fr[i], i))
        for name in synonyms_en[i][:2]:
            pairs.append((name, labels_en[i], i))
        for name in synonyms_fr[i][:2]:
            pairs.append((name, labels_fr[i], i))
    return pairs


pairs = pairs_of(i for i in usable if i not in held_out)
print(f"{len(usable):,} skills: {len(usable) - len(held_out):,} to train, {len(held_out):,} set aside")
print(f"{len(pairs):,} training pairs, for example:")
for a, b, _ in [pairs[k] for k in rng.choice(len(pairs), 4, replace=False)]:
    print(f"   {a}  ~  {b}")

# %% [markdown]
# ## 2. How we measure, only on the skills set aside

# %%
test_skills = sorted(held_out)
french_synonym = [(next((n for n in synonyms_fr[i] if n.lower() != labels_fr[i].lower()), None), i)
                  for i in test_skills]
french_synonym = [(n, i) for n, i in french_synonym if n]
skill_of = {}
for i, label in enumerate(labels_en):
    skill_of.setdefault(label.lower(), i)
for i, names in enumerate(synonyms_en):
    for name in names:
        skill_of.setdefault(name.lower(), i)
sentences = pd.read_csv(RAW / "skill-sentences-test" / "test.csv")
sentences["skill"] = sentences.label.str.lower().map(skill_of)
unseen_sentences = sentences[sentences.skill.isin(held_out)].astype({"skill": int})


def embed(model, texts, batch_size=128):
    return model.encode(list(texts), batch_size=batch_size, normalize_embeddings=True,
                        convert_to_tensor=True, show_progress_bar=False).float()


def positions(queries, corpus, targets):
    targets = torch.tensor(targets, device=queries.device)
    found = []
    for first in range(0, len(queries), 256):
        scores = queries[first:first + 256] @ corpus.T
        right = scores.gather(1, targets[first:first + 256, None])
        found += ((scores > right).sum(dim=1) + 1).tolist()
    return found


def evaluate(model):
    model.eval()
    corpus_en = embed(model, [PASSAGE_PREFIX + t for t in labels_en])
    corpus_fr = embed(model, [PASSAGE_PREFIX + t for t in labels_fr])
    tasks = {
        "English → French": (embed(model, [QUERY_PREFIX + labels_en[i] for i in test_skills]),
                             corpus_fr, test_skills),
        "French synonym → skill": (embed(model, [QUERY_PREFIX + n for n, _ in french_synonym]),
                                   corpus_fr, [i for _, i in french_synonym]),
        "job ad sentence → skill": (embed(model, [QUERY_PREFIX + s for s in unseen_sentences.sentence]),
                                    corpus_en, unseen_sentences.skill.tolist()),
    }
    return {name: retrieval_scores(positions(q, c, t)) for name, (q, c, t) in tasks.items()}


def load():
    return SentenceTransformer(MODEL_ID, revision=REVISION, device=DEVICE,
                               model_kwargs={"use_safetensors": True, "dtype": torch.float32,
                                             "device_map": DEVICE})


model = load()
before = evaluate(model)
print(f"unseen skills: {len(test_skills):,}   French synonyms: {len(french_synonym):,}   "
      f"sentences: {len(unseen_sentences)}")
pd.DataFrame(before).T.round(3)

# %% [markdown]
# ## 3. The contrastive loss
#
# Take a batch of 64 pairs. For each name on the left, its partner on the right must score higher
# than the 63 other names. The loss is a cross-entropy over those 64 choices: it pulls the two names
# of a skill together and pushes different skills apart.


# %%
def batches(pairs, order):
    """Batches where no skill appears twice (its other name would count as a wrong answer)."""
    batch, skills = [], set()
    for k in order:
        a, b, skill = pairs[k]
        if skill in skills:
            continue
        batch.append((a, b))
        skills.add(skill)
        if len(batch) == BATCH:
            yield batch
            batch, skills = [], set()


def vectors(model, texts):
    features = model.tokenize(texts)
    features = {k: v.to(DEVICE) if torch.is_tensor(v) else v for k, v in features.items()}
    return nn.functional.normalize(model(features)["sentence_embedding"], dim=1)


def fine_tune(model, pairs):
    """Trains the model on the pairs; returns the loss and the learning rate of every step."""
    torch.manual_seed(SEED)
    optimizer = torch.optim.AdamW(model.parameters(), lr=LEARNING_RATE, weight_decay=0.01)
    # The batches of every epoch are drawn first, so the learning-rate schedule knows the exact
    # number of steps.
    epochs = [list(batches(pairs, rng.permutation(len(pairs)))) for _ in range(EPOCHS)]
    total_steps = sum(len(drawn) for drawn in epochs)
    schedule = get_linear_schedule_with_warmup(optimizer, total_steps // 10, total_steps)
    losses, rates = [], []
    for epoch, drawn in enumerate(epochs):
        model.train()
        for batch in drawn:
            left = [QUERY_PREFIX + a for a, _ in batch]
            right = [PASSAGE_PREFIX + b for _, b in batch]
            with torch.autocast("cuda", dtype=torch.bfloat16):
                a, b = vectors(model, left), vectors(model, right)
                scores = SCALE * a @ b.T
                answers = torch.arange(len(batch), device=DEVICE)
                loss = (nn.functional.cross_entropy(scores, answers)
                        + nn.functional.cross_entropy(scores.T, answers)) / 2
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            rates.append(optimizer.param_groups[0]["lr"])
            optimizer.step()
            schedule.step()
            losses.append(loss.item())
        print(f"epoch {epoch + 1}: {len(drawn)} steps, mean loss {np.mean(losses[-len(drawn):]):.3f}", flush=True)
    assert len(losses) == total_steps, "the schedule and the training must agree"
    return losses, rates


started = time.perf_counter()
losses, rates = fine_tune(model, pairs)
print(f"learning rate: first step {rates[0]:.1e}, middle {rates[len(rates) // 2]:.1e}, last {rates[-1]:.1e}")
print(f"{(time.perf_counter() - started) / 60:.0f} minutes, "
      f"{torch.cuda.max_memory_allocated() / 1024**3:.1f} GB of graphics memory")

plt.figure(figsize=(7, 3.5))
plt.plot(pd.Series(losses).rolling(20, min_periods=1).mean())
plt.xlabel("step")
plt.ylabel("contrastive loss")
plt.tight_layout()
plt.show()

# %% [markdown]
# ## 4. Before and after, on the skills never seen

# %%
after = evaluate(model)
comparison = pd.DataFrame({
    (task, metric): [before[task][metric], after[task][metric]]
    for task in before for metric in ["recall@1", "recall@10"]
}, index=["before", "after"]).T
print(comparison.round(3).to_string())

# %% [markdown]
# ## 5. The model for the application
#
# The scores above are the honest estimate: they were measured on skills the model had never seen.
# The application gets a model trained the same way on **all** the skills, so that none is missing.

# %%
del model
gc.collect()
torch.cuda.empty_cache()
final = load()
_ = fine_tune(final, pairs_of(usable))
trained = evaluate(final)
OUTPUT.mkdir(parents=True, exist_ok=True)
final.save_pretrained(str(OUTPUT))
# the application must put the same words in front of each text
(OUTPUT / "prefixes.json").write_text(
    json.dumps({"query": QUERY_PREFIX, "passage": PASSAGE_PREFIX}), encoding="utf-8"
)
del final
gc.collect()
torch.cuda.empty_cache()

# %% [markdown]
# Reloading it from disk: it must answer exactly like the model that was just trained. It has seen
# the test skills, so these numbers are a check, not a measure.

# %%
reloaded = SentenceTransformer(str(OUTPUT), device=DEVICE)
check = evaluate(reloaded)
print({task: round(scores["recall@10"], 3) for task, scores in check.items()})
assert all(abs(check[t]["recall@10"] - trained[t]["recall@10"]) < 0.005 for t in check), (
    "the saved model does not answer like the trained one"
)
del reloaded
gc.collect()
torch.cuda.empty_cache()
print("saved to models/skill-embedder, with its prefixes")

# %%
import mlflow  # loaded last: it takes memory that training needs

for noisy in ("mlflow", "alembic"):
    logging.getLogger(noisy).setLevel(logging.ERROR)
mlflow.set_tracking_uri(f"sqlite:///{(ROOT / 'training' / 'mlflow.db').as_posix()}")
_ = mlflow.set_experiment("13-finetune-embeddings")
with mlflow.start_run(run_name=f"{CHOICE['name']}-esco"):
    mlflow.log_params({"model": MODEL_ID, "pairs": len(pairs), "epochs": EPOCHS, "batch": BATCH})
    mlflow.log_metrics({f"{when}_{task.split()[0].lower()}_recall10": r[task]["recall@10"]
                        for when, r in [("before", before), ("after", after)] for task in r})
print("recorded in MLflow")

# %% [markdown]
# ## What we keep
#
# - On skills never seen during training, the fine-tuned model is better on all three tasks. The
#   gain also reaches job ad sentences, although it was only trained on skill names.
# - The sentence task has few unseen examples (148), so its gain is less certain than the others.
# - The application uses this fine-tuning applied to all skills (section 5).
