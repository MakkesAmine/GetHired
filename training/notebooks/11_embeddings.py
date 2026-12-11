# %% [markdown]
# # 11. Which embeddings, which index, which reranker?
#
# An **embedding** turns a text into a list of numbers, so that texts with close meanings get close
# lists. GetHired needs this to see that "JS" and "JavaScript" are the same skill, or that a line of
# a CV answers a requirement of a job offer.
#
# On the way: embeddings and cosine similarity, retrieval metrics (recall@k, MRR, AUC), hybrid
# search, reranking with a cross-encoder, chunking, and vector indexes (exact, IVF, HNSW).

# %%
import gc
import json
import logging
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

import faiss
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import torch
import transformers
from sentence_transformers import CrossEncoder, SentenceTransformer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import roc_auc_score

from ml.retrieval import reciprocal_rank_fusion, retrieval_scores

transformers.logging.set_verbosity_error()
transformers.logging.disable_progress_bar()
plt.rcParams["figure.dpi"] = 80
for noisy in ("httpx", "sentence_transformers"):
    logging.getLogger(noisy).setLevel(logging.ERROR)

DEVICE = "cuda"
SEED = 42
RAW = ROOT / "data" / "raw"

# %% [markdown]
# Four multilingual models, pinned to exact versions. The first two are small enough for a free
# server; the last two are the heavy references. Each is used the way its authors say (some want a
# short instruction before the query).

# %%
EMBEDDERS = {
    "Granite 97M": {"id": "ibm-granite/granite-embedding-97m-multilingual-r2",
                    "revision": "d0638e6c9b1f30388df3fd3187951b547c422883",
                    "query": "", "passage": ""},
    "e5 small": {"id": "intfloat/multilingual-e5-small",
                 "revision": "614241f622f53c4eeff9890bdc4f31cfecc418b3",
                 "query": "query: ", "passage": "passage: "},
    "BGE-M3": {"id": "BAAI/bge-m3", "revision": "9a0624b896d81da7492a910ffa53731274b6cf3d",
               "query": "", "passage": ""},
    "Qwen3 0.6B": {"id": "Qwen/Qwen3-Embedding-0.6B",
                   "revision": "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3",
                   "query": "Instruct: Given a job ad sentence or a skill name, retrieve the matching skill\nQuery:",
                   "passage": ""},
}
LIGHT = ["Granite 97M", "e5 small"]
RERANKERS = {
    "hs-rerank-1": ("hindsight-ai/hs-rerank-1", "6bc7caf42bfcd5873ed76309cd0785cb1f550f51"),
    "bge-reranker-v2-m3": ("BAAI/bge-reranker-v2-m3", "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"),
}


def free_gpu():
    gc.collect()
    torch.cuda.empty_cache()


def load_embedder(name, device=DEVICE, dtype=torch.float16):
    spec = EMBEDDERS[name]
    # device_map loads the weights straight where they will run, without a second copy in memory
    return SentenceTransformer(
        spec["id"], revision=spec["revision"], device=device,
        model_kwargs={"dtype": dtype, "use_safetensors": True, "device_map": device},
    )


def embed(model, texts, prefix="", batch_size=64):
    """One normalised vector per text: the cosine similarity is then a simple dot product."""
    vectors = model.encode([prefix + t for t in texts], batch_size=batch_size,
                           normalize_embeddings=True, convert_to_numpy=True,
                           show_progress_bar=False)
    return vectors.astype(np.float32)


# %% [markdown]
# ## 1. Four tasks
#
# | Task | Question | Measure |
# |---|---|---|
# | related skills | are these two skills related? (SkillMatch-1K) | AUC: 0.5 is chance, 1 is perfect |
# | sentence → skill | which of 13,939 ESCO skills does this job ad sentence mention? | recall@10 |
# | French synonym → skill | a French synonym: find the French name of the skill | recall@10 |
# | English → French | an English skill name: find the same skill in French | recall@10 |
#
# **recall@10**: how often the right skill is among the first ten answers.

# %%
esco = [json.loads(line) for line in (RAW / "esco" / "skills.jsonl").read_text(encoding="utf-8").splitlines()]
labels_en = [(s.get("labels") or {}).get("en") or "" for s in esco]
labels_fr = [(s.get("labels") or {}).get("fr") or "" for s in esco]
synonyms_en = [(s.get("alt") or {}).get("en") or [] for s in esco]
synonyms_fr = [(s.get("alt") or {}).get("fr") or [] for s in esco]
del esco

skill_of = {}
for i, label in enumerate(labels_en):
    skill_of.setdefault(label.lower(), i)
for i, names in enumerate(synonyms_en):
    for name in names:
        skill_of.setdefault(name.lower(), i)

pairs = pd.read_csv(RAW / "skillmatch-1k" / "test.csv")
related = pairs.related.astype(str).str.lower().eq("true").to_numpy()

sentences = pd.read_csv(RAW / "skill-sentences-test" / "test.csv")
sentences["skill"] = sentences.label.str.lower().map(skill_of)
sentences = sentences.dropna(subset=["skill"]).astype({"skill": int})

rng = np.random.default_rng(SEED)
french = [(next((n for n in synonyms_fr[i] if n.lower() != labels_fr[i].lower()), None), i)
          for i in range(len(labels_fr)) if labels_fr[i]]
french = [(name, i) for name, i in french if name]
french = [french[k] for k in rng.choice(len(french), size=min(1_000, len(french)), replace=False)]
both = [i for i in range(len(labels_en)) if labels_en[i] and labels_fr[i]]
crossing = rng.choice(both, size=1_000, replace=False).tolist()

print(f"{len(labels_en):,} ESCO skills")
print(f"related pairs: {len(pairs):,}   job ad sentences: {len(sentences):,}   "
      f"French synonyms: {len(french):,}   English-French: {len(crossing):,}")


# %%
def positions(queries, corpus, targets):
    """The position of the right answer in the ranking of the whole corpus (1 = first)."""
    queries = torch.from_numpy(queries).to(DEVICE)
    corpus = torch.from_numpy(corpus).to(DEVICE)
    targets = torch.tensor(targets, device=DEVICE)
    found = []
    for first in range(0, len(queries), 256):
        scores = queries[first:first + 256] @ corpus.T
        right = scores.gather(1, targets[first:first + 256, None])
        found += ((scores > right).sum(dim=1) + 1).tolist()
    return found


# %% [markdown]
# ## 2. Comparing the four models

# %%
results, saved = {}, {}
for name, spec in EMBEDDERS.items():
    model = load_embedder(name)
    started = time.perf_counter()
    corpus_en = embed(model, labels_en, spec["passage"])
    speed = len(labels_en) / (time.perf_counter() - started)
    corpus_fr = embed(model, labels_fr, spec["passage"])
    first = embed(model, pairs.skill_a, spec["query"] if name == "e5 small" else "")
    second = embed(model, pairs.skill_b, spec["query"] if name == "e5 small" else "")
    sentence_vectors = embed(model, sentences.sentence, spec["query"])
    scores = {
        "related skills (AUC)": roc_auc_score(related, (first * second).sum(axis=1)),
        "sentence → skill": retrieval_scores(
            positions(sentence_vectors, corpus_en, sentences.skill.tolist()))["recall@10"],
        "French synonym → skill": retrieval_scores(positions(
            embed(model, [n for n, _ in french], spec["query"]), corpus_fr, [i for _, i in french]
        ))["recall@10"],
        "English → French": retrieval_scores(positions(
            embed(model, [labels_en[i] for i in crossing], spec["query"]), corpus_fr, crossing
        ))["recall@10"],
        "parameters (millions)": sum(p.numel() for p in model.parameters()) / 1e6,
        "dimensions": corpus_en.shape[1],
        "texts per second (GPU)": speed,
    }
    results[name] = scores
    saved[name] = {"corpus_en": corpus_en, "corpus_fr": corpus_fr, "sentences": sentence_vectors}
    print(f"{name}: done", flush=True)
    del model
    free_gpu()

TASKS = ["related skills (AUC)", "sentence → skill", "French synonym → skill", "English → French"]
table = pd.DataFrame(results).T
table.round(3)

# %% [markdown]
# And the speed on a processor only, which is what the free server has:

# %%
short_texts = sentences.sentence.head(128).tolist()
for name in LIGHT:
    model = load_embedder(name, device="cpu", dtype=torch.float32)
    embed(model, short_texts[:8])  # warm-up
    started = time.perf_counter()
    embed(model, short_texts, batch_size=16)
    table.loc[name, "texts per second (CPU)"] = len(short_texts) / (time.perf_counter() - started)
    print(f"{name}: {table.loc[name, 'texts per second (CPU)']:.0f} sentences per second on the processor")
    del model
    gc.collect()

# %%
# The rule, written before seeing any result: the product mostly turns a sentence into a skill, so
# the model is chosen on "sentence → skill"; the other tasks are context. These are also the only
# test sets we have, so the winner's scores are a little optimistic.
RULE = "sentence → skill"
ranking = table[RULE].astype(float).sort_values(ascending=False)
best = ranking.index[0]
light = ranking[ranking.index.isin(LIGHT)].index[0]
print(ranking.round(3).to_string())
print(f"\nbest overall: {best}\nbest light model: {light} ({ranking[best] - ranking[light]:.3f} behind)")
choice = EMBEDDERS[light]
(ROOT / "models" / "embedder-choice.json").write_text(json.dumps(
    {"name": light, "id": choice["id"], "revision": choice["revision"],
     "query_prefix": choice["query"], "passage_prefix": choice["passage"]}, indent=1), encoding="utf-8")
print("choice written to models/embedder-choice.json, read by notebook 13")

# %% [markdown]
# ## 3. Hybrid search: words **and** meaning
#
# Meaning-based search can confuse close words ("Java" and "JavaScript"). Word-based search (here on
# groups of 3 letters, like PostgreSQL's trigram search) cannot understand synonyms. **Reciprocal
# rank fusion** merges the two rankings.


# %%
def top(queries, corpus, k=50):
    """For each query, the k best items of the corpus, best first."""
    scores = torch.from_numpy(queries).to(DEVICE) @ torch.from_numpy(corpus).to(DEVICE).T
    return scores.topk(k, dim=1).indices.cpu().tolist()


def word_top(queries, corpus_texts, k=50):
    vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 3))
    corpus = vectorizer.fit_transform(corpus_texts)
    scores = (vectorizer.transform(queries) @ corpus.T).toarray()
    best_k = np.argpartition(-scores, k, axis=1)[:, :k]
    return [row[np.argsort(-scores[i, row])].tolist() for i, row in enumerate(best_k)]


def rank_in(lists, targets, missing=1_000):
    return [lst.index(t) + 1 if t in lst else missing for lst, t in zip(lists, targets)]


light_spec = EMBEDDERS[light]
model = load_embedder(light)
french_queries = embed(model, [n for n, _ in french], light_spec["query"])
hybrid_rows = {}
for task, texts, vectors, corpus_texts, corpus_vectors, targets in [
    ("sentence → skill", sentences.sentence.tolist(), saved[light]["sentences"], labels_en,
     saved[light]["corpus_en"], sentences.skill.tolist()),
    ("French synonym → skill", [n for n, _ in french], french_queries, labels_fr,
     saved[light]["corpus_fr"], [i for _, i in french]),
]:
    by_meaning = top(vectors, corpus_vectors)
    by_words = word_top(texts, corpus_texts)
    fused = [reciprocal_rank_fusion([m, w]) for m, w in zip(by_meaning, by_words)]
    for method, lists in [("meaning", by_meaning), ("words", by_words), ("both (fusion)", fused)]:
        hybrid_rows[(task, method)] = retrieval_scores(rank_in(lists, targets))
pd.DataFrame(hybrid_rows).T.round(3)

# %% [markdown]
# ## 4. Reranking with a cross-encoder
#
# The embedding reads the query and each skill **separately**: fast, since the skill vectors are
# computed once. A **cross-encoder** reads the query and a skill **together**, with attention between
# them: more precise, but slow. So the embedding picks 20 candidates and the cross-encoder reorders
# them.

# %%
targets = sentences.skill.tolist()
candidates = top(saved[light]["sentences"], saved[light]["corpus_en"], k=20)
rerank_rows = {"embedding alone": retrieval_scores(rank_in(candidates, targets))}
del model
free_gpu()
for name, (model_id, revision) in RERANKERS.items():
    reranker = CrossEncoder(model_id, revision=revision, device=DEVICE,
                            model_kwargs={"dtype": torch.float16, "use_safetensors": True,
                                          "device_map": DEVICE})
    pairs_to_score = [(s, labels_en[i]) for s, row in zip(sentences.sentence, candidates) for i in row]
    started = time.perf_counter()
    scores = np.asarray(reranker.predict(pairs_to_score, batch_size=64, show_progress_bar=False))
    seconds = time.perf_counter() - started
    reordered = [[row[k] for k in np.argsort(-scores[j * 20:(j + 1) * 20])]
                 for j, row in enumerate(candidates)]
    rerank_rows[f"+ {name}"] = {**retrieval_scores(rank_in(reordered, targets)),
                                "ms per query (GPU)": 1000 * seconds / len(candidates)}
    del reranker
    free_gpu()
pd.DataFrame(rerank_rows).T.round(3)

# %% [markdown]
# ## 5. Chunking: how to cut a document
#
# A whole job posting squeezed into one vector blurs everything it asks for. We measure three ways
# of cutting postings (Skill-XL, annotated sentence by sentence): search a skill, and check that a
# posting that really asks for it comes first.

# %%
xl = pd.concat([pd.read_csv(RAW / "skill-xl" / f"{part}.csv") for part in ["development", "test"]])
xl["relevant"] = xl.relevant.astype(str).str.lower().eq("true")
xl["sentence"] = xl.sentence.fillna("")
postings = xl.groupby("ID", sort=False)
documents = [group.sentence.tolist() for _, group in postings]
document_ids = [key for key, _ in postings]
position_of = {key: i for i, key in enumerate(document_ids)}
wanted = xl[xl.relevant].groupby("skill").ID.apply(lambda ids: {position_of[i] for i in ids})
queries = wanted.sample(min(300, len(wanted)), random_state=SEED)
print(f"{len(documents)} postings, {len(queries)} skills to search")


def whole(sentences_of_doc):
    return [" ".join(sentences_of_doc)]


def fixed_size(sentences_of_doc, size=60, overlap=15):
    words = " ".join(sentences_of_doc).split()
    step = size - overlap
    return [" ".join(words[i:i + size]) for i in range(0, max(1, len(words) - overlap), step)]


def by_sentence(sentences_of_doc):
    return [s for s in sentences_of_doc if s.strip()]


model = load_embedder(light)
query_vectors = torch.from_numpy(embed(model, queries.index.tolist(), light_spec["query"])).to(DEVICE)
chunk_rows = {}
for name, cut in [("whole posting", whole), ("fixed size, 60 words", fixed_size), ("one sentence each", by_sentence)]:
    chunks, owner = [], []
    for i, doc in enumerate(documents):
        for chunk in cut(doc):
            chunks.append(chunk)
            owner.append(i)
    chunk_vectors = torch.from_numpy(embed(model, chunks, light_spec["passage"])).to(DEVICE)
    similarity = query_vectors @ chunk_vectors.T
    owner = torch.tensor(owner, device=DEVICE).expand(len(queries), -1)
    # a posting scores as its best chunk
    per_posting = torch.full((len(queries), len(documents)), -2.0, device=DEVICE)
    per_posting.scatter_reduce_(1, owner, similarity, reduce="amax")
    order = per_posting.argsort(dim=1, descending=True).cpu().tolist()
    ranks = [next(r for r, doc in enumerate(row, 1) if doc in relevant) for row, relevant in zip(order, queries)]
    chunk_rows[name] = {"chunks": len(chunks), **retrieval_scores(ranks)}
pd.DataFrame(chunk_rows).T.round(3)

# %% [markdown]
# ## 6. Vector indexes with FAISS
#
# To find the closest vectors, the **exact** way compares the query with every vector. An **IVF**
# index groups the vectors and searches only the closest groups; an **HNSW** index walks a graph of
# neighbours. Both are faster but can miss some results. We put every ESCO name and synonym in
# the index.

# %%
all_names = [n for n in labels_en if n] + [n for names in synonyms_en for n in names]
vectors = embed(model, all_names, light_spec["passage"], batch_size=128)
search = saved[light]["sentences"]
del model
free_gpu()
dimension = vectors.shape[1]
exact = faiss.IndexFlatIP(dimension)
exact.add(vectors)


def measure(index):
    started = time.perf_counter()
    found = index.search(search, 10)[1]
    return found, 1000 * (time.perf_counter() - started) / len(search)


truth, exact_ms = measure(exact)
rows = [{"index": "exact", "setting": "", "recall of the true top 10": 1.0, "ms per query": exact_ms}]
ivf = faiss.IndexIVFFlat(faiss.IndexFlatIP(dimension), dimension, 300, faiss.METRIC_INNER_PRODUCT)
ivf.train(vectors)
ivf.add(vectors)
hnsw = faiss.IndexHNSWFlat(dimension, 32, faiss.METRIC_INNER_PRODUCT)
hnsw.add(vectors)
for kind, index, setting, values in [("IVF", ivf, "nprobe", [1, 4, 16, 64]), ("HNSW", hnsw, "efSearch", [16, 64, 256])]:
    for value in values:
        if kind == "IVF":
            index.nprobe = value
        else:
            index.hnsw.efSearch = value
        found, ms = measure(index)
        recall = np.mean([len(set(a) & set(b)) / 10 for a, b in zip(found, truth)])
        rows.append({"index": kind, "setting": f"{setting}={value}", "recall of the true top 10": recall, "ms per query": ms})
indexes = pd.DataFrame(rows)
print(f"{len(all_names):,} vectors of {dimension} numbers")
indexes.round(3)

# %%
plt.figure(figsize=(7, 4))
for kind, marker in [("exact", "s"), ("IVF", "o"), ("HNSW", "^")]:
    part = indexes[indexes["index"] == kind]
    plt.plot(part["ms per query"], part["recall of the true top 10"], marker, label=kind, linestyle="-")
plt.xscale("log")
plt.xlabel("milliseconds per query (log scale)")
plt.ylabel("share of the true top 10 found")
plt.legend()
plt.tight_layout()
plt.show()

# %% [markdown]
# ## 7. Summary

# %%
print(f"best light model: {light}")
print(table.loc[[light, best], TASKS].astype(float).round(3).to_string())
print(f"exact search over {len(all_names):,} vectors: {exact_ms:.1f} ms per query")

# %%
import mlflow  # loaded last: it takes memory that the models need

for noisy in ("mlflow", "alembic"):
    logging.getLogger(noisy).setLevel(logging.ERROR)
mlflow.set_tracking_uri(f"sqlite:///{(ROOT / 'training' / 'mlflow.db').as_posix()}")
_ = mlflow.set_experiment("11-embeddings")
for name, scores in results.items():
    with mlflow.start_run(run_name=name):
        mlflow.log_metrics({k.replace("→", "to").replace("(", "").replace(")", ""): v for k, v in scores.items()})
print(f"{len(results)} models recorded in MLflow")

# %% [markdown]
# ## What we keep
#
# - **e5 small** for the app: the best of the two light models on the task that matters (sentence to
#   skill), and close to BGE-M3, which is five times bigger. These sets also served to choose, so
#   the scores are a little optimistic.
# - Searching by words **and** by meaning helps to link a sentence to a skill, but hurts for short
#   French synonyms: fuse the two for sentences only.
# - A reranker improves the answers. hs-rerank-1 gets most of the gain of the big one in a seventh
#   of the time.
# - Cut long documents into windows of about 60 words. It beats the whole document, and also beats
#   one chunk per sentence: a sentence alone loses its context.
# - At our size, comparing with every vector takes a fraction of a millisecond: an approximate index
#   (HNSW) is only needed if the data grows a lot.
