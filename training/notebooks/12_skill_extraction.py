# %% [markdown]
# # 12. Finding skills in job ads: fine-tuning a Transformer
#
# Given a sentence from a job ad, mark the words that name a skill:
# *"You have [strong Python skills] and can [work in a team]."*
#
# We start from a Transformer already trained on billions of words in about a hundred languages,
# and continue its training on a few thousand annotated sentences. That is **fine-tuning**.
#
# On the way: tokenization, Transformers and attention, fine-tuning, the cross-entropy loss per
# word, AdamW, learning-rate warm-up, dropout, early stopping, precision, recall and F1.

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
from huggingface_hub import hf_hub_download
from safetensors import safe_open
from safetensors.torch import load_file, save_file
from torch import nn
from transformers import (
    AutoModelForTokenClassification,
    AutoTokenizer,
    get_linear_schedule_with_warmup,
)

from ml.skills import (
    IGNORED,
    LABELS,
    Sentence,
    SkillDictionary,
    drop_seen,
    piece_labels,
    read_green,
    read_skillspan,
    span_scores,
    span_tags,
    tag_spans,
    word_predictions,
)

transformers.logging.set_verbosity_error()
transformers.logging.disable_progress_bar()
plt.rcParams["figure.dpi"] = 80
logging.getLogger("httpx").setLevel(logging.ERROR)

assert torch.cuda.is_available(), "this notebook needs the graphics card"
DEVICE = "cuda"
gpu = torch.cuda.get_device_properties(0)
print(f"{gpu.name}, {gpu.total_memory / 1024**3:.1f} GB of memory")

# %% [markdown]
# Two multilingual models, each pinned to an exact version:
# - **XLM-RoBERTa base** (2019), the usual choice;
# - **mmBERT base** (2025), built on ModernBERT, announced as faster and more accurate.

# %%
MODELS = {
    "XLM-RoBERTa base": ("FacebookAI/xlm-roberta-base", "e73636d4f797dec63c3081bb6ed5c7b0bb3f2089"),
    "mmBERT base": ("jhu-clsp/mmBERT-base", "8d0096e8bc0b8ea3567ca50e196c5ea553ad8e1b"),
}
SEEDS = [13, 42, 2026]
EPOCHS = 4
BATCH = 16
TRAIN_LENGTH, EVAL_LENGTH = 128, 256  # in pieces of words
LEARNING_RATE = 3e-5
RUNS = ROOT / "models" / "skill-runs"
BEST = ROOT / "models" / "skill-extractor"
RUNS.mkdir(parents=True, exist_ok=True)

# %% [markdown]
# ## 1. The data
#
# Two sets of real job ads annotated by hand: **SkillSpan** (skills and knowledge, mostly tech) and
# **Green** (skills, many sectors). Both in English.
#
# Job ads repeat the same sentences. We remove from training every copy, and every sentence that
# also appears in validation or test: otherwise the model would be graded on answers it has seen.

# %%
RAW = ROOT / "data" / "raw"
skillspan = {p: read_skillspan(RAW / "skillspan" / f"{p}.json") for p in ["train", "dev", "test"]}
green = {p: read_green(RAW / "green-skills" / f"{p}.json") for p in ["train", "validation", "test"]}
validation = skillspan["dev"] + green["validation"]
tests = {"SkillSpan": skillspan["test"], "Green": green["test"]}
everything = skillspan["train"] + green["train"]
train = drop_seen(everything, validation, *tests.values())
print(f"training: {len(train):,} sentences ({len(everything) - len(train):,} removed: copies, or also used to evaluate)")
print(f"validation: {len(validation):,}")
for name, sentences in tests.items():
    print(f"test {name}: {len(sentences):,} sentences, {sum(len(s.spans) for s in sentences):,} skills")


# %%
def show(tokens, spans):
    """The sentence with each skill between brackets."""
    words = list(tokens)
    for start, end in sorted(spans, reverse=True):
        words[end - 1] += "]"
        words[start] = "[" + words[start]
    return " ".join(words)


for example in [s for s in train if len(s.spans) >= 2 and len(s.tokens) < 22][:4]:
    print(show(example.tokens, example.spans))

# %% [markdown]
# ## 2. A baseline: a dictionary
#
# Look in each sentence for the 100,000 skill names and synonyms of ESCO, the European reference.
#
# Three ways to count a right answer:
# - **exact**: the same words as the annotator, no more, no less (this one chooses the model);
# - **word**: each word on its own, inside a skill or not;
# - **overlap**: at least one word in common. Generous: highlighting a whole sentence would score
#   well, so we also compare the length of the skills found with the annotated ones.

# %%
esco = (RAW / "esco" / "skills.jsonl").read_text(encoding="utf-8").splitlines()
names = []
for line in esco:
    skill = json.loads(line)
    names.append((skill.get("labels") or {}).get("en") or "")
    names += (skill.get("alt") or {}).get("en") or []
dictionary = SkillDictionary(names)
baseline = {
    name: span_scores([s.spans for s in sentences], [dictionary.find(s.tokens) for s in sentences])
    for name, sentences in tests.items()
}
del esco, names
pd.DataFrame(baseline).T[
    ["exact_precision", "exact_recall", "exact_f1", "word_f1", "overlap_f1",
     "mean_found_length", "mean_gold_length"]
].round(3)

# %% [markdown]
# **Precision**: of what it marks, how much is right. **Recall**: of the real skills, how many it
# finds. **F1** combines the two. The dictionary misses most skills: people do not write them the
# way a catalogue does.


# %% [markdown]
# ## 3. Cutting words into pieces
#
# A Transformer reads **pieces** of words, so that any word, even a new one, can be spelled with
# known pieces. Only the first piece of each word carries its label; the loss ignores the others.
#
# Labels are written BIO: **B** begins a skill, **I** continues it, **O** is outside.

# %%
def load_tokenizer(name):
    model_id, revision = MODELS[name]
    return AutoTokenizer.from_pretrained(model_id, revision=revision)


tokenizer = load_tokenizer("XLM-RoBERTa base")
sample = next(s for s in train if 8 < len(s.tokens) < 14 and s.spans)
encoded = tokenizer(sample.tokens, is_split_into_words=True)
labels = piece_labels(encoded.word_ids(), span_tags(sample.spans, len(sample.tokens)))
print(show(sample.tokens, sample.spans))
pd.DataFrame({
    "piece": tokenizer.convert_ids_to_tokens(encoded["input_ids"]),
    "from word": encoded.word_ids(),
    "label": [LABELS[label] if label != IGNORED else "(ignored)" for label in labels],
}).T


# %%
def encode(sentences, tokenizer, max_length):
    """Sentences as padded tensors, with the labels and the word each piece comes from."""
    batch = tokenizer(
        [s.tokens for s in sentences], is_split_into_words=True, truncation=True,
        max_length=max_length, padding=True, return_tensors="pt",
    )
    word_ids = [batch.word_ids(i) for i in range(len(sentences))]
    labels = torch.tensor(
        [piece_labels(ids, span_tags(s.spans, len(s.tokens))) for ids, s in zip(word_ids, sentences)]
    )
    return batch.to(DEVICE), labels.to(DEVICE), word_ids


@torch.no_grad()
def predict(model, tokenizer, sentences, batch_size=32):
    """The skills the model finds in each sentence."""
    model.eval()  # switches dropout off
    order = sorted(range(len(sentences)), key=lambda i: len(sentences[i].tokens))  # less padding
    found = [None] * len(sentences)
    for first in range(0, len(order), batch_size):
        index = order[first:first + batch_size]
        chosen = [sentences[i] for i in index]
        batch, _, word_ids = encode(chosen, tokenizer, EVAL_LENGTH)
        with torch.autocast("cuda", dtype=torch.bfloat16):
            best = model(**batch).logits.argmax(-1).cpu().tolist()
        for i, ids, predicted, sentence in zip(index, word_ids, best, chosen):
            found[i] = tag_spans(word_predictions(ids, predicted, len(sentence.tokens)))
    return found


def scores_on(model, tokenizer, sentences):
    return span_scores([s.spans for s in sentences], predict(model, tokenizer, sentences))


# %% [markdown]
# ## 4. The model
#
# A **Transformer** turns each piece into a vector, then passes it through 12 layers (22 for
# mmBERT). In each layer, **attention** lets every piece look at all the others and take from them
# what it needs: in "*lead* a team" and "*lead* pipes", the word *lead* ends up with different
# vectors.
#
# On top we put one small new layer that turns each vector into three scores: B, I or O. We
# **freeze** the table of word vectors (most of the parameters): the model keeps what it knows
# about words, and training fits in 6 GB.

# %%
WORD_TABLE = "model.embeddings.tok_embeddings.weight"
NEW_LAYER = {"classifier.weight", "classifier.bias"}  # our three scores: not in the original model


def load_model(name):
    model_id, revision = MODELS[name]
    model, report = AutoModelForTokenClassification.from_pretrained(
        model_id, revision=revision, use_safetensors=True, num_labels=len(LABELS),
        id2label=dict(enumerate(LABELS)), label2id={label: i for i, label in enumerate(LABELS)},
        dtype=torch.float32,
        device_map=DEVICE,  # straight to the graphics card, without a copy in the computer's memory
        output_loading_info=True,
    )
    missing = set(report["missing_keys"]) - NEW_LAYER
    if WORD_TABLE in missing:
        # mmBERT's safetensors file stores the word table once, under the name of the output layer
        # that shares it ("decoder.weight"). Without this, the table would be random.
        file = hf_hub_download(model_id, "model.safetensors", revision=revision)
        with safe_open(file, framework="pt") as weights:
            model.get_input_embeddings().weight.data.copy_(weights.get_tensor("decoder.weight"))
        missing.remove(WORD_TABLE)
    assert not missing, f"weights not loaded, the model would be partly random: {missing}"
    model.get_input_embeddings().weight.requires_grad_(False)
    return model


def trained_weights(model):
    """Only what training changes (the frozen word table is re-read from the original model)."""
    return {name: p.detach().cpu() for name, p in model.named_parameters() if p.requires_grad}


def free_gpu():
    gc.collect()
    torch.cuda.empty_cache()


model = load_model("XLM-RoBERTa base")
total = sum(p.numel() for p in model.parameters())
trained = sum(p.numel() for p in model.parameters() if p.requires_grad)
print(f"{total / 1e6:.0f} million parameters, of which {trained / 1e6:.0f} million are trained")

# %% [markdown]
# ## 5. Two checks before spending an hour of training
#
# 1. Before training, the model guesses: with 3 labels its loss should be near ln(3) ≈ 1.10.
# 2. On a single batch of 16 sentences, it must be able to learn them by heart (loss near 0).
#    If it cannot, there is a bug.

# %%
torch.manual_seed(0)
few = [s for s in train if s.spans][:16]
batch, labels, _ = encode(few, tokenizer, TRAIN_LENGTH)
model.eval()
with torch.no_grad(), torch.autocast("cuda", dtype=torch.bfloat16):
    print(f"loss before any training: {model(**batch, labels=labels).loss.item():.3f}  (ln 3 = {math.log(3):.3f})")
optimizer = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=5e-5)
model.train()
for _ in range(40):
    with torch.autocast("cuda", dtype=torch.bfloat16):
        loss = model(**batch, labels=labels).loss
    optimizer.zero_grad()
    loss.backward()
    optimizer.step()
print(f"after 40 steps on these 16 sentences: {loss.item():.4f}")
del model, optimizer, batch, labels
free_gpu()


# %% [markdown]
# ## 6. Training
#
# - **Loss**: cross-entropy on each word (B, I or O).
# - **AdamW**: Adam, with weight decay done properly (it pulls the weights towards zero).
# - **Warm-up**: the learning rate starts near zero and rises over the first tenth of training, so
#   the first random steps do not damage what the model already knows.
# - **Dropout**: random neurons are switched off during training.
# - **Early stopping**: after each pass over the data (*epoch*) we score the validation sentences;
#   if the score stops improving, we stop and keep the best epoch.
#
# Each model is trained **three times** with different random seeds. A difference smaller than the
# spread between seeds is luck, not progress. The test sets are only used at the very end of each
# run.

# %%
def train_model(name, seed):
    key = f"{name.split()[0].lower()}-seed{seed}"
    report, checkpoint = RUNS / f"{key}.json", RUNS / f"{key}.safetensors"
    if report.exists():  # a finished run is not redone: the computer may restart
        outcome = json.loads(report.read_text(encoding="utf-8"))
        print(f"{key}: already trained, validation F1 {outcome['validation_f1']:.3f}")
        return outcome
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    tokenizer = load_tokenizer(name)
    model = load_model(name)
    weights = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(weights, lr=LEARNING_RATE, weight_decay=0.01)
    steps = math.ceil(len(train) / BATCH) * EPOCHS
    schedule = get_linear_schedule_with_warmup(optimizer, int(0.1 * steps), steps)
    history, best_f1, best_epoch = [], -1.0, 0
    torch.cuda.reset_peak_memory_stats()
    started = time.perf_counter()
    for epoch in range(1, EPOCHS + 1):
        model.train()
        order = rng.permutation(len(train))
        losses = []
        for first in range(0, len(order), BATCH):
            chosen = [train[i] for i in order[first:first + BATCH]]
            batch, labels, _ = encode(chosen, tokenizer, TRAIN_LENGTH)
            with torch.autocast("cuda", dtype=torch.bfloat16):
                loss = model(**batch, labels=labels).loss
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            nn.utils.clip_grad_norm_(weights, 1.0)
            optimizer.step()
            schedule.step()
            losses.append(loss.item())
        scores = scores_on(model, tokenizer, validation)
        history.append({
            "epoch": epoch,
            "train_loss": float(np.mean(losses)),
            "validation_f1": scores["exact_f1"],
            "validation_word_f1": scores["word_f1"],
        })
        print(f"{key}, epoch {epoch}: loss {np.mean(losses):.3f}, validation F1 {scores['exact_f1']:.3f} "
              f"(word by word {scores['word_f1']:.3f})", flush=True)
        if scores["exact_f1"] > best_f1:
            best_f1, best_epoch = scores["exact_f1"], epoch
            save_file(trained_weights(model), checkpoint)  # keeps the best epoch so far
        else:
            break  # early stopping
    peak = torch.cuda.max_memory_allocated() / 1024**3
    model.load_state_dict(load_file(checkpoint), strict=False)  # back to the best epoch
    outcome = {
        "model": name, "seed": seed, "key": key, "best_epoch": best_epoch,
        "validation_f1": best_f1, "history": history,
        "test": {t: scores_on(model, tokenizer, s) for t, s in tests.items()},
        "minutes": (time.perf_counter() - started) / 60, "gpu_peak_gb": peak,
    }
    del model, optimizer
    free_gpu()
    report.write_text(json.dumps(outcome, indent=1), encoding="utf-8")
    return outcome


# %%
runs = [train_model(name, seed) for name in MODELS for seed in SEEDS]
for run in runs:
    print(f"{run['key']}: best epoch {run['best_epoch']}, {run['minutes']:.0f} min, "
          f"{run['gpu_peak_gb']:.1f} GB of graphics memory")

# %% [markdown]
# ## 7. Learning curves

# %%
figure, axes = plt.subplots(1, 2, figsize=(11, 3.8))
colours = dict(zip(MODELS, ["tab:blue", "tab:orange"]))
for run in runs:
    epochs = [h["epoch"] for h in run["history"]]
    style = {"color": colours[run["model"]], "marker": "o", "alpha": 0.7}
    label = run["model"] if run["seed"] == SEEDS[0] else None
    axes[0].plot(epochs, [h["train_loss"] for h in run["history"]], label=label, **style)
    axes[1].plot(epochs, [h["validation_f1"] for h in run["history"]], label=label, **style)
axes[0].set(title="training loss", xlabel="epoch")
axes[1].set(title="F1 on validation (exact)", xlabel="epoch")
axes[0].legend()
plt.tight_layout()
plt.show()

# %% [markdown]
# ## 8. Results on the test sets
#
# Mean of the three seeds, ± the standard deviation between them.

# %%
COLUMNS = [("exact F1", "exact_f1"), ("precision", "exact_precision"), ("recall", "exact_recall"),
           ("word F1", "word_f1"), ("overlap F1", "overlap_f1"), ("words per skill", "mean_found_length")]
rows = []
for test_name in tests:
    row = {"test": test_name, "method": "ESCO dictionary"}
    row.update({column: f"{baseline[test_name][key]:.3f}" for column, key in COLUMNS})
    rows.append(row)
    for name in MODELS:
        values = [r["test"][test_name] for r in runs if r["model"] == name]
        row = {"test": test_name, "method": name}
        for column, key in COLUMNS:
            numbers = [v[key] for v in values]
            row[column] = f"{np.mean(numbers):.3f} ± {np.std(numbers):.3f}"
        rows.append(row)
results = pd.DataFrame(rows).set_index(["test", "method"])
for test_name in tests:
    print(f"{test_name}: annotated skills are {baseline[test_name]['mean_gold_length']:.1f} words long on average")
print(results.to_string())

# %% [markdown]
# ## 9. Choosing the model
#
# On the **validation** scores, never on the test.

# %%
by_model = {name: [r["validation_f1"] for r in runs if r["model"] == name] for name in MODELS}
for name, values in by_model.items():
    print(f"{name}: validation F1 {np.mean(values):.3f} ± {np.std(values):.3f}")
winner = max(by_model, key=lambda name: np.mean(by_model[name]))
best_run = max((r for r in runs if r["model"] == winner), key=lambda r: r["validation_f1"])
best_weights = RUNS / f"{best_run['key']}.safetensors"
if best_weights.exists():
    model = load_model(winner)
    model.load_state_dict(load_file(best_weights), strict=False)
    model.to(torch.bfloat16).save_pretrained(BEST)  # half the size, same predictions
    load_tokenizer(winner).save_pretrained(BEST)
    del model
    free_gpu()
    for run in runs:  # the other checkpoints are no longer needed; their scores stay
        (RUNS / f"{run['key']}.safetensors").unlink(missing_ok=True)
print(f"kept: {winner}, seed {best_run['seed']} -> models/skill-extractor")

# %% [markdown]
# ## 10. What the model looks at: attention
#
# For each word (rows), how much attention it pays to every other word (columns) in the last layer,
# averaged over the attention heads.

# %%
tokenizer = AutoTokenizer.from_pretrained(BEST)
model = AutoModelForTokenClassification.from_pretrained(
    BEST, attn_implementation="eager", device_map=DEVICE
).eval()
words = "We need someone who can write clean Python code and lead a small team .".split()
encoded = tokenizer(words, is_split_into_words=True, return_tensors="pt").to(DEVICE)
with torch.no_grad():
    output = model(**encoded, output_attentions=True)
attention = output.attentions[-1][0].mean(dim=0).float().cpu().numpy()
pieces = [p.replace("▁", "") for p in tokenizer.convert_ids_to_tokens(encoded["input_ids"][0])]
plt.figure(figsize=(7, 6))
plt.imshow(attention, cmap="Blues")
plt.xticks(range(len(pieces)), pieces, rotation=90)
plt.yticks(range(len(pieces)), pieces)
plt.title("attention in the last layer")
plt.tight_layout()
plt.show()
tags = word_predictions(encoded.word_ids(), output.logits[0].argmax(-1).cpu().tolist(), len(words))
print(show(words, tag_spans(tags)))

# %% [markdown]
# ## 11. In French, without a single French example
#
# The model learned on English only. Three sentences written for this test:

# %%
french = [
    "Vous maîtrisez la soudure TIG et savez lire un plan technique .",
    "Une bonne connaissance d' Excel et le sens du relationnel sont indispensables .",
    "Vous assurez la préparation des commandes et la conduite d' un chariot élévateur .",
]
examples = [Sentence(text.split(), [], "demo") for text in french]
for example, found in zip(examples, predict(model, tokenizer, examples)):
    print(show(example.tokens, found))

# %% [markdown]
# ## 12. Keeping a record of the runs (MLflow)

# %%
import mlflow  # loaded last: it takes memory that training needs

for noisy in ("mlflow", "alembic"):
    logging.getLogger(noisy).setLevel(logging.ERROR)
mlflow.set_tracking_uri(f"sqlite:///{(ROOT / 'training' / 'mlflow.db').as_posix()}")
_ = mlflow.set_experiment("12-skill-extraction")
for run in runs:
    with mlflow.start_run(run_name=run["key"]):
        mlflow.log_params({"model": run["model"], "seed": run["seed"], "batch": BATCH,
                           "learning_rate": LEARNING_RATE})
        mlflow.log_metrics({"validation_f1": run["validation_f1"], "gpu_peak_gb": run["gpu_peak_gb"],
                            **{f"test_{t.lower()}_f1": v["exact_f1"] for t, v in run["test"].items()}})
print(f"{len(runs)} runs recorded")

# %% [markdown]
# ## What we keep
#
# - The fine-tuned models find skills far better than the ESCO dictionary: exact F1 about 0.57
#   against 0.18 on SkillSpan, and 0.43 against 0.11 on Green.
# - **mmBERT and XLM-RoBERTa are tied**: 0.490 ± 0.004 against 0.487 ± 0.004 on validation. The rule
#   kept mmBERT, by less than the spread between seeds. All runs had at most 4 epochs: XLM-RoBERTa
#   was still improving at the 4th, while mmBERT peaked at the 2nd (in two runs of three) or the
#   3rd, then overfitted.
# - Most remaining errors are about where a skill starts and ends: word by word the score is about
#   0.79. On Green the models mark longer skills (about 4 words) than the annotators (3.1).
# - The French sentences above were written for this notebook: an illustration, not a measure.
#   French will be measured on annotated French sentences.
# - These scores cannot be compared with published SkillSpan results: we merged its two annotation
#   layers and added Green.
# - The saved model weighs about 590 MB, more than the 512 MB of the free server planned for the
#   demo: it will have to be compressed or hosted elsewhere.
