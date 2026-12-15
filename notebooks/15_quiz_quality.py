# %% [markdown]
# # 15. Are the quiz questions any good?
#
# A question is written by one language model (`gpt-oss-20b`), checked by code, then answered by a
# second one (`gpt-oss-120b`) that does not know the solution, which finally reviews the proposed
# answer (`core/quiz/generate.py`).
#
# Sections 1 to 10 measured versions 1 and 3 of the rules, with code since changed: their questions
# are read from the runs saved then (`data/quiz/`, not published). Section 11 is version 4.
#
# The measures were fixed before generating anything (docs/plan.md): 36 skills (12 kinds of
# knowledge, 12 abilities, 12 tools; half in French, half in English), taken from the most demanded
# in the job ads of resume-job-fit. Only the skills' names and descriptions are sent to the model.
#
# **What these figures can and cannot say.** The two models come from the same family: that they
# agree does not prove a question is right. The real measure is a person reading the questions: the
# last cell writes them into a file for that.

# %%
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path.cwd().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "training"))

import pandas as pd

from core.quiz.skills import SkillCatalog
from matching_data import load_pairs, profiles

QUIZ = ROOT / "data" / "quiz"
RUN = QUIZ / "quality-v3.json"  # what was generated, so a rerun costs nothing

# %% [markdown]
# ## 1. The 36 skills

# %%
pairs, _ = load_pairs()
_, ads = profiles(pairs)
catalog = SkillCatalog.load()
demand = Counter(skill.key for ad in ads for skill in {s.key: s for s in ad.skills if s.key}.values())
sample = []
for category in ("knowledge", "skill", "tool"):
    ranked = [catalog.details(key) for key, _ in demand.most_common() if catalog.details(key)]
    sample += [details for details in ranked if details.category == category][:12]
languages = ["fr" if number % 2 == 0 else "en" for number in range(len(sample))]
pd.DataFrame({"category": [s.category for s in sample], "language": languages,
              "skill": [s.title for s in sample]}).groupby(["category", "language"]).skill.apply(
    ", ".join).to_frame()

# %% [markdown]
# ## 2. The first version, and what reading it showed
#
# The first version had no review, allowed the right answer to be half as long again as the others,
# and asked about abilities as about knowledge. Its figures:

# %%
def longest(question, by_ratio=1.0, by_characters=0):
    lengths = [len(choice) for choice in question["choices"]]
    right = lengths.pop(question["answer"])
    return right > by_ratio * max(lengths) and right - max(lengths) > by_characters


def summary(run):
    kept = [r["question"] for r in run["results"] if r["question"]]
    return {
        "accepted": f"{len(kept)} of {len(run['results'])}",
        "at the first attempt": sum(r["question"] is not None and r["attempts"] == 1
                                    for r in run["results"]),
        "right answer the longest (chance: 25 %)": f"{sum(map(longest, kept)) / len(kept):.0%}",
        "noticeably longest (over 10 %)": f"{sum(longest(q, 1.1, 8) for q in kept) / len(kept):.0%}",
        "tokens per accepted question": round(
            (run["write"]["tokens"] + run["solve"]["tokens"]) / len(kept)),
    }


first = json.loads((QUIZ / "quality-v2.json").read_text(encoding="utf-8"))
pd.Series(summary(first), name="first version").to_frame()

# %% [markdown]
# All 36 skills got a question the second model agreed with. **Reading them told another story.** A
# first reading, by an AI model and not by a person of each trade, judged 7 of the 36 false or
# ambiguous: the double-entry rule stated wrongly, an operating cash flow computed from the cash
# balances, a fixed asset reduced by depreciation, a delivery network offered to scale an
# application, a React method that is deprecated, two questions with two right answers. Agreement
# between two models had not caught them. Questions on abilities ("cooperate with colleagues") could
# be answered by common sense.

# %% [markdown]
# Each judgement is tied to the question it was made on (its skill and first words). Rerunning with
# newly written questions stops here rather than attach a judgement to another question.


# %%
def pick(run, judged):
    kept = [r for r in run["results"] if r["question"]]
    found = []
    for skill, start in judged:
        match = [r for r in kept if r["skill"] == skill and r["question"]["stem"].startswith(start)]
        assert len(match) == 1, f"no question starts with {start!r}: judge the new questions"
        found.append(match[0])
    return found


FLAWED = [
    ('comptabilit\xe9', 'Quel est le principe fondamental de la c'),
    ('Python (programmation informatique)', 'Dans un programme Python, quelle est la '),
    ('syst\xe8mes de gestion de base de donn\xe9es', 'Quel type de contrainte doit \xeatre utilis'),
    ('pr\xe9parer des \xe9tats financiers', 'Lors de la pr\xe9paration d\u2019un \xe9tat des flu'),
    ('manage the general ledger', 'Which of the following actions is essent'),
    ('AWS', 'When deploying a stateless web applicati'),
    ('React', 'When a React component receives new prop'),
]
SOUND = [
    ('SQL', 'Which SQL clause is used to remove dupli'),
    ('statistics', 'When planning a survey to estimate a pop'),
    ('ICT project management methodologies', 'Which of the following best describes a '),
    ('technologie informatique', "Lors de la configuration d'un r\xe9seau loc"),
    ('troubleshoot', 'A server in a data center has been runni'),
    ('Microsoft Excel', "Quel est l'outil d'Excel qui permet d'ag"),
    ('Git', "Quel est l'objectif principal de la comm"),
    ('Google Cloud', 'Dans Google Cloud, quel service est le p'),
    ('Jira', 'Dans Jira, quel est le r\xf4le principal d\u2019'),
    ('PowerPoint', 'When you want to animate a shape so it f'),
]
flawed, sound = pick(first, FLAWED), pick(first, SOUND)

# %% [markdown]
# ## 3. Would a review that sees the answer catch them?
#
# The second model is asked again, this time with the proposed answer marked, as a strict reviewer.
# It is tried on those 7 and on 10 questions judged sound.

# %%
# saved when version 3 was built: the review's reasons to refuse each question
verdicts = json.loads((QUIZ / "review-test.json").read_text(encoding="utf-8"))


def refused_count(items):
    return sum(bool(verdicts[r["question"]["stem"][:40]]) for r in items)


print(f"flawed questions refused by the review: {refused_count(flawed)} of {len(flawed)}")
print(f"sound questions refused by mistake:     {refused_count(sound)} of {len(sound)}")

# %% [markdown]
# The review catches some of the flawed questions, not all, and refuses none of the sound ones. It
# joins the graph. With it: a stricter limit on the length of the right answer, choices forced to be
# four, and, for abilities, a question on a fact or a rule rather than on behaviour.

# %% [markdown]
# ## 4. Generating, version 3
#
# The free plan of Groq allows 8 000 tokens a minute for each model: the code waits when told to.

# %%
run = json.loads(RUN.read_text(encoding="utf-8"))
results = run["results"]
print(f"{len(results)} skills; calls that got no answer: {len(run['errors'])}")

# %% [markdown]
# ## 5. What was accepted and refused

# %%
table = pd.DataFrame([{
    "category": r["category"], "language": r["language"],
    "accepted": r["question"] is not None,
    "at the first attempt": r["question"] is not None and r["attempts"] == 1,
    "attempts": r["attempts"],
} for r in results])
print(f"accepted: {table.accepted.sum()} of {len(table)} "
      f"({table['at the first attempt'].sum()} at the first attempt)")
table.groupby(["category", "language"]).agg(
    accepted=("accepted", "sum"), of=("accepted", "size"), attempts=("attempts", "mean")).round(1)

# %%
reasons = Counter(reason for r in results for _, found in r["refused"] for reason in found)
pd.Series(reasons, name="refused questions").sort_values(ascending=False).to_frame()

# %% [markdown]
# ## 6. The two versions side by side

# %%
pd.DataFrame({"first version": summary(first), "version 3": summary(run)})

# %% [markdown]
# "Noticeably longest" is 0 % in version 3 **by construction**: the new check refuses
# exactly those questions. The figure that means something is the strictly longest, still above the
# 25 % of chance. The review is in version 3 too, and it nearly doubled the cost.

# %% [markdown]
# Does the writing model put the right answer always in the same place? The quiz shuffles the
# choices, so this is about the model, not about what the candidate sees.

# %%
drafts = [r["question"] for r in results if r["question"]] + [
    draft for r in results for draft, _ in r["refused"] if draft]
print("position of the right answer as written:",
      dict(sorted(Counter(d["answer"] for d in drafts).items())))

# %% [markdown]
# ## 7. Cost

# %%
kept = [r["question"] for r in results if r["question"]]
accepted = max(1, len(kept))
for role, spent in (("write", run["write"]), ("solve and review", run["solve"])):
    per_question = spent["tokens"] / accepted
    print(f"{role}: {spent['requests']} calls, {spent['tokens']} tokens, "
          f"{per_question:.0f} per accepted question; 200 000 tokens a day allow about "
          f"{int(200_000 / per_question / 8)} new quizzes of 8 questions")
print("token limit only: this account also allows 100 requests a day per model, which comes "
      "first (section 11)")
print(f"seconds per skill: middle {pd.Series([r['seconds'] for r in results]).median():.1f}, "
      f"longest {max(r['seconds'] for r in results):.0f}")

# %% [markdown]
# ## 8. The file to read
#
# `data/quiz/review.md` holds the accepted questions and some refused ones, to be judged by a
# person. It is not published.


# %%
def shown(question, title):
    lines = [f"### {title}", "", question["stem"], ""]
    lines += [f"- [{'x' if i == question['answer'] else ' '}] {choice}"
              for i, choice in enumerate(question["choices"])]
    return lines + ["", f"Explication : {question['explanation']}", "",
                    "Ton avis (juste / ambiguë / fausse / mal écrite) : ", ""]


review = ["# Questions de quiz à relire", "",
          "La réponse cochée est celle que le modèle donne comme juste.", "",
          "## Acceptées", ""]
for number, r in enumerate((r for r in results if r["question"]), 1):
    review += shown(r["question"], f"{number}. {r['skill']}")
review += ["## Refusées (pourquoi entre parenthèses)", ""]
refused = [(r["skill"], draft, found) for r in results for draft, found in r["refused"] if draft]
for number, (skill, draft, found) in enumerate(refused[:10], 1):
    review += shown(draft, f"R{number}. {skill} ({', '.join(found)})")
path = ROOT / "data" / "quiz" / "review.md"
if path.exists():  # never write over a reading already started
    print("data/quiz/review.md is already there, left as it is")
else:
    path.write_text("\n".join(review), encoding="utf-8")
print(f"{sum(r['question'] is not None for r in results)} accepted and "
      f"{min(10, len(refused))} refused questions to read")

# %% [markdown]
# ## 9. Reading version 3
#
# Again a first reading by an AI model, not by a person of each trade.

# %%
MY_READING = {
    ('statistics', 'When conducting a two\u2011sample t\u2011test, whi'): 'two-sample t-test: not every version assumes equal variances',
    ('communication', 'Which of the following best describes ac'): 'two choices describe active listening',
    ('troubleshoot', 'Which of the following is the first step'): 'the first step of a network diagnosis is debatable',
    ('use microsoft office', 'Which feature in Microsoft Word allows y'): "Word's table of contents does not update by itself",
    ('AWS', 'Which Amazon Web Services product is des'): 'containers without servers: that is AWS Fargate, not ECS as marked',
    ('Git', 'Quel est l\'effet de la commande "git mer'): 'git merge --squash creates no commit, the marked answer says it does',
    ('Google Cloud', 'Vous avez besoin de mettre en place un p'): 'two of the four pipelines are the same',
}
judged_wrong = pick(run, MY_READING)
kept = [r["question"] for r in results if r["question"]]
pd.DataFrame({"skill": [r["skill"] for r in judged_wrong],
              "question": [r["question"]["stem"] for r in judged_wrong],
              "what is wrong": MY_READING.values()})

# %%
print(f"{len(judged_wrong)} of {len(kept)} accepted questions ({len(judged_wrong) / len(kept):.0%}); "
      f"the first version had {len(flawed)} of 36 ({len(flawed) / 36:.0%})")

# %% [markdown]
# ## 10. Would a model of another family catch them?
#
# The writer and the checker are of the same family and may share mistakes. A model of another
# family (`qwen3.8-27b`) is asked to answer each of these questions blind, then to review it.

# %%
# saved when version 3 was built
other = json.loads((QUIZ / "other-checker.json").read_text(encoding="utf-8"))
print(dict(Counter(other[r["question"]["stem"][:40]] for r in judged_wrong)), f"of {len(judged_wrong)}")

# %% [markdown]
# ## 11. Version 4: new rules
#
# After reading the above: a clear and correct question matters more than the
# length of its choices, two correct answers may both be accepted (three may not), and each skill
# gets three questions, one a level. The quiz now covers the four most important skills that the ad
# asks for **and** the CV shows. Tried once, on a made-up CV and ad.

# %%
trial = json.loads((QUIZ / "trial-v4.json").read_text(encoding="utf-8"))
made = trial["results"]
kept = [r["question"] for r in made if r["question"]]
as_before = [{**q, "answer": q["answers"][0]} for q in kept]
refusals = Counter(reason for r in made for _, found in r["refused"] for reason in found)
print(f"accepted: {len(kept)} of {len(made)}, "
      f"{sum(r['attempts'] == 1 and r['question'] is not None for r in made)} at the first attempt")
print(f"with two accepted answers: {sum(len(q['answers']) == 2 for q in kept)}")
print(f"the writer's answer is the longest: {sum(map(longest, as_before)) / len(kept):.0%} "
      f"(noticeably: {sum(longest(q, 1.1, 8) for q in as_before) / len(kept):.0%}; chance: 25 %)")
print(f"tokens per accepted question: "
      f"{(trial['write']['tokens'] + trial['check']['tokens']) / len(kept):.0f}")
print(f"refused: {dict(refusals)}")
# Groq's free plan allows 100 requests a day for each model (read in the response headers)
checks = trial["check"]["requests"] / len(made) * 12
print(f"requests of the checking model for a quiz of 12 questions: {checks:.0f}; "
      f"new quizzes a day: about {int(100 // checks)}")

# %% [markdown]
# A first reading, again by an AI model and not by a person of each trade:

# %%
V4_READING = {
    ('Power BI', 2, 'Dans Power\u202fBI, quel type de visualisatio'): 'two stacked charts are offered and both fit; only one is accepted',
    ('Power BI', 3, 'Dans Power\u202fBI, quel composant est le plu'): 'the answer is almost written in the question',
    ('Python (programmation informatique)', 3, 'Lors de la conception d\u2019une biblioth\xe8qu'): 'two accepted answers, but the explanation denied the second one',
    ('SQL', 3, 'Quel op\xe9rateur SQL permet de filtrer les'): 'badly worded: HAVING is a clause, not an operator',
}
found = {}
for (skill, level, start), problem in V4_READING.items():
    match = [r for r in made if (r["skill"], r["level"]) == (skill, level)
             and r["question"]["stem"].startswith(start)]
    assert len(match) == 1, f"no question starts with {start!r}: judge the new questions"
    found[f"{skill}, level {level}"] = problem
pd.Series(found, name="what is wrong").to_frame()

# %% [markdown]
# The third one was a defect of the new rule, fixed since: when the review finds a second correct
# answer it now writes the explanation, and a question without one is refused. The same question,
# reviewed again:

# %%
print(trial["recheck"]["verdict"])

# %% [markdown]
# Two further runs of the command showed four other defects, each now refused or fixed with a test:
# the same answer asked twice about a skill, an explanation pointing at a choice by its number or
# by the mark, an explanation in another language than the question, and a choice on several lines.
# Errors of substance remain, mostly at the advanced level.

# %% [markdown]
# ## 12. Can the advanced level be made more reliable?
#
# Three changes were tried against the settings above, on the same eight skills, at level 3: a
# narrower definition of "advanced"; the same with a checker that reasons longer; the same with the
# large model also writing. The questions were then mixed and read **without knowing which setting
# wrote them** (an AI model's reading again). Wrong: the marked answer, the premise or an accepted
# second answer is false, or the question cannot be understood. Doubt: an expert would object.

# %%
level3 = json.loads((QUIZ / "level3.json").read_text(encoding="utf-8"))
reading = json.loads((QUIZ / "level3-reading.json").read_text(encoding="utf-8"))
starts = {(name, m["question"]["stem"][:50]) for name, done in level3.items()
          for m in done["made"] if m["question"]}
assert starts == {(r["setting"], r["start"]) for r in reading}, "read the new questions"
for row in reading:
    row["verdict"] = row.get("after_qwen", row["first_reading"])
table = pd.crosstab([r["setting"] for r in reading], [r["verdict"] for r in reading])
table["tokens per question"] = [
    round(sum(level3[name]["spent"].values()) / table.loc[name].sum()) for name in table.index]
table

# %%
pd.DataFrame([(r["setting"], r["skill"], r["verdict"], r["note"]) for r in reading if r["note"]],
             columns=["setting", "skill", "verdict", "why"]).sort_values("verdict", ascending=False)

# %% [markdown]
# Three of these were checked against the documentation: travel expenses are not account 623
# (advertising), DAX `SUM` takes a column and not a product of two, and `ALLSELECTED` keeps page
# filters (seen in an earlier run).
#
# **None of the three changes lowered the error rate.** Eight questions a setting are too few to
# rank them, but none shows a gain worth its cost.
#
# A second reader of another model family (`qwen3.8-27b`), told to hunt for errors, saw the same 31
# questions:

# %%
seen = json.loads((QUIZ / "level3-critics.json").read_text(encoding="utf-8"))["critics"]["qwen"]
assert len(seen["verdicts"]) == len(reading)
for column, label in (("first_reading", "my first reading"), ("verdict", "after its remarks")):
    counts = {v: (sum(seen["verdicts"][i]["error_found"] for i, r in enumerate(reading)
                      if r.get(column, r["first_reading"]) == v),
                  sum(r.get(column, r["first_reading"]) == v for r in reading))
              for v in ("wrong", "doubt", "sound")}
    print(f"{label:18}", ", ".join(f"{v}: flagged {a} of {b}" for v, (a, b) in counts.items()))
print(f"tokens: {seen['tokens']}")

# %% [markdown]
# It catches half of the wrong ones and, after two of its remarks were accepted, flags no sound
# question. It is limited to 1 000 tokens of answer a minute on this plan, so its calls are spaced
# out. It now reads every new advanced question before it is kept. The error rate of the quiz with
# it has not been measured.
#
# %% [markdown]
# ## What we keep
#
# - Each skill can get a question. Code checks and the two passes of the second model refuse part
#   of what is written: repeated questions or answers, disagreements, choices that say the same
#   thing.
# - **The share of flawed questions did not go down with the review.** By a first reading (an AI
#   model's, not a person's), 7 of 36 accepted questions were wrong or ambiguous in version 1 and
#   7 of 32 in version 3. In the small trial of version 4, 4 of 12 had a defect, one of them since
#   fixed; twelve questions are too few to compare rates.
# - Many of these mistakes are shared by the models, including one of another family.
# - Without the length rule the writer's answer was not the longest more often in this small trial
#   (17 %), and fewer tokens were spent on refused questions. Twelve questions are too few to
#   conclude about length.
# - At the advanced level, about one question in five was wrong in the trial of section 12, and
#   three changes of settings did not improve it.
# - Three questions of a skill can overlap (two on Docker asked about namespaces), even when the
#   writer is told what was already asked.
# - **The free plan allows 100 requests a day for each model.** The checker makes about 25 for a
#   quiz of 12 questions: about four new quizzes a day. The bank is essential.
# - **So the quiz is a self-test, not a proof.** Candidates are told that about one question in five
#   may be wrong, and can report it. No person validates the questions before they are served.
