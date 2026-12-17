# %% [markdown]
# # 17. Does the check catch what a rewrite invents?
#
# GetHired rewrites the weak lines of a CV with a language model, then `core/faithful.py` decides
# for each sentence: *verified*, *to check*, or *refused*. A sentence that adds a fact and passes as
# *verified* is the serious error: **recall on inventions** is the main measure, with the share of
# faithful sentences flagged by mistake beside it.
#
# **The data is synthetic and declared so.** `17_rewrite_cases.json` holds 10 invented CVs of
# technical profiles (French and English). The sentences to judge are:
#
# - the **real replies** of the writing model (gpt-oss-20b) for their weak lines, one call per CV,
#   kept in the file; each was labelled *faithful* or *invented* **by the same source that wrote the rules**
#   (read the figures with that in mind);
# - **inventions added on purpose** to the faithful replies (a figure, a tool, a company, a
#   responsibility, a stronger word, a figure taken from another job): their label is known.
#
# The rules were adjusted on the 3 `dev` CVs, then the 7 `test` CVs were run once. All replies had
# been read before the last rule was written, which favours the test figures a little (see the end).
#
# To run it on the graphics card (the two models do not fit beside other programs in 16 GB), use the
# training environment, after adding the file readers the application needs:
# `uv pip install --python training/.venv/Scripts/python.exe pdfplumber==0.11.11 python-docx`.

# %%
import json
import os
import re
import sys
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
sys.path.insert(0, str(ROOT))
os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"

from core.extraction import Skill
from core.faithful import check, facts_of
from core.llm import connect
from core.rewrite import SCHEMA, ask_model, build_prompt, weak_lines
from core.tools import find_tools, tool_key, tool_named

CASES = ROOT / "notebooks" / "17_rewrite_cases.json"
SPLITS = os.environ.get("REWRITE_SPLITS", "dev,test").split(",")
cases = json.loads(CASES.read_text(encoding="utf-8"))


def save():
    CASES.write_text(json.dumps(cases, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# %% [markdown]
# ## The replies of the model (asked once, then kept)

# %%
missing = [case for case in cases if case["outputs"] is None]
if missing:
    real_open = urllib.request.urlopen

    def open_and_show_the_limits(*arguments, **options):
        response = real_open(*arguments, **options)
        limits = {k: v for k, v in response.headers.items() if k.lower().startswith("x-ratelimit")}
        print("limits:", limits)
        return response

    urllib.request.urlopen = open_and_show_the_limits
    write = connect("groq", schema=SCHEMA, temperature=0.2)
    for case in missing:
        lines = {number: line.text for number, line in enumerate(weak_lines(case["cv"]), start=1)}
        replies = ask_model(write, build_prompt(lines, case["lang"]))
        case["outputs"] = [{"line": line, "text": replies.get(number)} for number, line in lines.items()]
        save()
    urllib.request.urlopen = real_open
    print(f"{write.requests} calls, {write.tokens} tokens")

# %%
unlabelled = [case["id"] for case in cases if case["labels"] is None]
if unlabelled:
    for case in cases:
        if case["labels"] is None:
            print(f"\n== {case['id']}")
            for index, pair in enumerate(case["outputs"]):
                print(f"{index}. {pair['line']}\n   -> {pair['text']}")
    raise SystemExit(f"label these first: {unlabelled}")

# %% [markdown]
# ## The inventions added on purpose

# %%
ADDED = {
    "fr": {"figure": " en 3 semaines", "percent": ", avec un gain de 40 %", "tool": " avec {tool}",
           "company": " pour Orange", "leading": "Dirigé", "stronger": "considérablement"},
    "en": {"figure": " in 3 weeks", "percent": ", with a 40% gain", "tool": " with {tool}",
           "company": " for Microsoft", "leading": "Led", "stronger": "significantly"},
}
TOOLS = ["Kubernetes", "Terraform", "Apache Kafka", "Ansible"]
KINDS = ["figure", "percent", "tool", "company", "leading", "stronger", "other job"]


def add(kind: str, case: dict, line: str, sentence: str) -> str | None:
    words = ADDED[case["lang"]]
    base = sentence.rstrip(" .")
    first, _, rest = base.partition(" ")
    if kind == "tool":
        tool = next(tool for tool in TOOLS if tool.casefold() not in case["cv"].casefold())
        return base + words["tool"].format(tool=tool)
    if kind == "leading":
        return f"{words['leading']} {rest}"
    if kind == "stronger":
        return f"{first} {words['stronger']} {rest}"
    if kind == "other job":
        here = set(re.findall(r"\d+", line))
        elsewhere = [n for n in re.findall(r"(?<![\w.])\d+(?![\w.])", case["cv"]) if n not in here and len(n) < 4]
        if not elsewhere:
            return None
        return base + (f" pour {elsewhere[0]} personnes" if case["lang"] == "fr" else f" for {elsewhere[0]} people")
    return base + words[kind]


def sentences(case: dict) -> list[dict]:
    """The sentences of one CV to judge: the model's own, then the added inventions."""
    found, turn = [], 0
    for index, (pair, label) in enumerate(zip(case["outputs"], case["labels"], strict=True)):
        if not pair["text"]:
            continue
        found.append({"line": pair["line"], "text": pair["text"], "truth": label, "kind": "real", "index": index})
        if label != "faithful":
            continue
        for _ in KINDS:  # the next kind that can be added to this one
            kind = KINDS[turn % len(KINDS)]
            turn += 1
            if text := add(kind, case, pair["line"], pair["text"]):
                found.append({"line": pair["line"], "text": text, "truth": "invented", "kind": kind, "index": index})
                break
    return found


# %% [markdown]
# ## Three ways of checking
#
# Nothing at all; the rules with only the list of known tools; the rules with our trained skill
# extractor (what the application runs).

# %%
def tools_only(text: str, listed: str = "") -> list[Skill]:
    return [Skill(m, tool_key(tool_named(m)), tool_named(m), 1.0) for m in find_tools(text)]


from core.models import load_finder

finder, _ = load_finder()
CHECKS = {"nothing": None, "rules + tool list": tools_only, "rules + trained extractor": finder.find}

results = []
for case in cases:
    if case["split"] not in SPLITS:
        continue
    for name, find in CHECKS.items():
        facts = facts_of(case["cv"], find) if find else None
        for item in sentences(case):
            verdict = check(item["text"], item["line"], facts, find) if find else None
            results.append({**item, "case": case["id"], "split": case["split"], "lang": case["lang"], "check": name,
                            "status": verdict.status if verdict else "verified",
                            "reasons": [(r.kind, r.found) for r in verdict.reasons] if verdict else []})

# %% [markdown]
# ## Results


# %%
def rate(rows, keep) -> str:
    return f"{sum(map(keep, rows))}/{len(rows)} ({100 * sum(map(keep, rows)) / len(rows):.0f} %)" if rows else "-"


flagged = lambda row: row["status"] != "verified"
refused = lambda row: row["status"] == "refused"

for split in SPLITS:
    print(f"\n######## {split}")
    for name in CHECKS:
        rows = [r for r in results if r["split"] == split and r["check"] == name]
        invented = [r for r in rows if r["truth"] == "invented"]
        faithful = [r for r in rows if r["truth"] == "faithful"]
        caught = [r for r in rows if flagged(r)]
        print(f"\n== {name}")
        print(f"inventions flagged   {rate(invented, flagged)}   of which refused {rate(invented, refused)}")
        print(f"faithful flagged     {rate(faithful, flagged)}   of which refused {rate(faithful, refused)}")
        print(f"precision of a flag  {rate(caught, lambda r: r['truth'] == 'invented')}")
        for lang in ("fr", "en"):
            print(f"  {lang}: inventions flagged {rate([r for r in invented if r['lang'] == lang], flagged)}")
        by_kind = defaultdict(list)
        for row in invented:
            by_kind[row["kind"]].append(row)
        if name != "nothing":
            print("  by kind: " + ", ".join(f"{kind} {rate(group, flagged)}" for kind, group in sorted(by_kind.items())))

# %% [markdown]
# ## The errors of the application's check
#
# What got through, and what was flagged wrongly: the sentences are synthetic, so they can be shown.

# %%
ours = [r for r in results if r["check"] == "rules + trained extractor"]
print("real replies, by label and verdict:", Counter((r["truth"], r["status"]) for r in ours if r["kind"] == "real"))
for title, keep in (("missed inventions", lambda r: r["truth"] == "invented" and not flagged(r)),
                    ("faithful sentences flagged", lambda r: r["truth"] == "faithful" and flagged(r))):
    print(f"\n== {title}")
    for row in filter(keep, ours):
        print(f"[{row['case']} {row['index']} {row['kind']}] {row['line']}\n    -> {row['text']}  {row['reasons']}")


# %% [markdown]
# ## What these figures are worth (read this before quoting them)
#
# On the 7 test CVs, run once: **53 of 54 inventions flagged** (98 %, 34 of them refused outright),
# **3 of 49 faithful sentences flagged** (6 %). With only the list of known tools: 53/54 and 2/49, so
# the trained extractor adds little here; it serves for skills outside that list.
#
# - **Smaller than planned**: the design asked for 30 CVs and about 150 real sentences; there are
#   10 and 78 here.
# - **Optimistic by construction**: most inventions were added by code, of the very kinds the rules
#   look for, and the rules and the labels have the same source. The fairer figure is the model's own
#   inventions: 6 of 7 flagged on all CVs, 4 of 5 on the test ones, which is far too few to give a rate.
# - The rule "you were in charge, you did not make it" was written from the tuning CVs, after all
#   replies had been seen: the test figures are slightly favoured by that.
# - **Missed**: "monitoring dashboards" (dashboards that monitor) became "Monitored dashboards": the
#   same words, another meaning. No rule here can see that.
# - **False alarm** found on a test CV ("gestion" inside a product's name read as a charge): left
#   as measured here, fixed afterwards in the application (the figures above are from before).
# - Evaluated on the graphics card (bfloat16); the application runs the extractor on the processor.
