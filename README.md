# GetHired

A tool for the job candidate, built for technical profiles. Upload a CV: it is scored out of 100,
and every lost point comes with a correction. Paste a job offer: it shows how well the CV matches,
skill by skill, and runs a private quiz on the skills the offer and the CV share. A language model
helps with the writing (rewrites of weak lines, a cover letter, a CV adapted to an offer), and
every sentence it writes is checked against the CV: what the CV does not say is flagged or removed.

The scores are not given by a language model. They come from written rules and from two small
models trained for this project (a skill extractor and a skill search), which run on the same
machine as the server. The language model only writes text, and code checks that text.

**Status:** finished, and online as a demo on free plans: **[get-hired-flame.vercel.app](https://get-hired-flame.vercel.app)**
(the interface on Vercel, the API on Render, the database on Neon; [Put it online](#put-it-online) says how).
The free API server goes to sleep after 15 minutes without a visit: the first request waits about two
minutes for it to start, then a CV takes about ten seconds. The language-model features use the free tier of
Groq (about 100 requests a day per model, shared by every visitor), so each person has a small daily
allowance of rewrites, letters, imports and quizzes. It also runs on your own machine ([Run it](#run-it)).

| Your CV, scored | The match with an offer |
|---|---|
| ![The score of a CV: a ring, then the criteria and the corrections](docs/images/score.jpg) | ![The match with a job offer: the score, the model's rank, the skills present and missing](docs/images/match.jpg) |
| **A cover letter, with what to check** | **A CV written and scored as you type** |
| ![A cover letter and the list of what to check in it](docs/images/letter.jpg) | ![The CV editor with its live score and preview](docs/images/editor.jpg) |
| **A private quiz (in French here: the questions follow the language of the offer)** | **Applications on a board** |
| ![A quiz question with its 60-second timer](docs/images/quiz.jpg) | ![The applications in columns, from to apply to offer](docs/images/board.jpg) |

## Contents

- [What it does](#what-it-does)
- [How it works](#how-it-works)
- [Evaluation](#evaluation)
- [Run it](#run-it)
- [Put it online](#put-it-online)
- [Reuse it](#reuse-it)
- [Project layout](#project-layout)
- [Tests](#tests)
- [Data and licenses](#data-and-licenses)

## What it does

**Without an account**
- **Score a CV** (PDF or Word, 5 MB and 10 pages at most): a note out of 100 in five categories
  (readable by software, structure, achievements, skills, writing), each with its points. A sample
  CV, which is fictional, lets you try without a file.

**With a free account** (the e-mail address is verified; a guest who signs up keeps their work)
- **Corrections**: one explained, ordered correction for every point lost.
- **Compare with an offer**: a score out of 100 from six criteria (required skills, wished skills,
  text closeness, experience, degree, languages), the skills of the offer present and missing in
  the CV, and the rank given by the trained model, shown beside the score and never as the score.
- **Private quiz**: 4 skills that the offer asks and the CV shows, 3 questions each (notions,
  practice, advanced), 60 seconds per question, a result that only the candidate sees. The
  questions are written by a language model and not reviewed by a person: the app says so, and a
  question can be reported and is then never asked again.
- **Rewrite weak lines**: lines without a verb of action or a figure are rewritten; each proposal is
  accepted, edited or refused one by one.
- **Cover letter**: three paragraphs in French or English, formal or warm, with a list of what to
  check; PDF and Word.
- **CV editor**: a structured CV with a live score, a preview, layouts for France, Canada and the
  United Kingdom, import from a PDF or Word file, and export to PDF (Typst) and Word.
- **Adapt a CV to an offer**: a new profile and wordings, each accepted separately, a list of the
  skills asked and missing (to add only if you really have them), saved as a new CV.
- **Applications**: a table or a board of columns (to apply, sent, followed up, interview, offer,
  rejected, abandoned), next actions, a history, and a dashboard.
- **Your data**: download everything as JSON, erase the analyses, or delete the account.

The interface is in English and French, in a light and a dark theme.

## How it works

```mermaid
flowchart LR
  B[Browser] --> N["Next.js: pages, sessions, gateway"]
  N -->|"signed token, 2 minutes"| A[FastAPI]
  A --> P[("PostgreSQL")]
  A -.-> R[("Redis, optional")]
  A --> M["Local models: skill tagger, skill search, match model"]
  A --> G["Groq: language models"]
```

The browser only talks to Next.js. For each call to the API, Next.js reads the session and signs a
token that names the owner (a guest or an account); the browser never sees it. The API checks the
signature, the issuer, the audience and the lifetime, and trusts nothing else.

### Reading a CV (`core/reading.py`, `core/privacy.py`, `core/sections.py`)

A PDF is a list of characters at positions: the lines are rebuilt, two columns are read one after
the other, and **hidden text** (white on white, tiny, outside the page, hidden in Word) is left out
and reported. A name, an e-mail, a phone number, links and an address are replaced by `[name]`,
`[email]`… before any text goes to a language model. This is a pattern net, not a guarantee. The
file itself is never kept, only its text.

### Skills (`core/extraction.py`, `core/runtime.py`)

1. The text is cut into lines and sentences.
2. A **fine-tuned mmBERT** marks the words that name a skill (a token classifier, BIO tags).
3. A short list adds the tools that the European skills list (ESCO) does not have (Docker,
   Kubernetes, AWS, Power BI…).
4. Each mention is linked to an ESCO skill: by its exact name, else by meaning with a **fine-tuned
   e5-small** (a similarity of 0.75 or more, measured on 2,172 annotated sentences), else it stays
   "not recognised".

Both models run with ONNX Runtime, not PyTorch. `training/export_onnx.py` turns each one into a graph
whose weights are 8-bit numbers (quantized by blocks of 32; the numbers that flow through the graph
stay in floating point), a table of word vectors that is read from the disk when a word is looked
up, and a tokenizer. Same scores as PyTorch on the same test sets (skill extractor, exact F1 on
SkillSpan 0.590 against 0.586 and on Green 0.419 against 0.424; skill search, a sentence's skill in
the top 10: 0.439 against 0.439, on the 2,787 held-out skills), and the process of the API goes from
2.6 GB of memory to about 300 MB. Quantizing the numbers that flow through the graph too ("dynamic
int8") was tried and lost 7 points of F1 on the extractor, so it is not used.

### The CV score (`core/cv_score.py`)

Nothing says what a good CV is, so there is no model: the score is a grid of written rules (20
readable by software, 20 structure, 25 achievements, 25 skills, 10 writing), and each lost point has
its explanation and its advice, in French and English. Behaviour tests check that changing the
layout changes nothing, that hidden words earn nothing, and that removing a section loses points.

### The match (`core/matching.py`)

Six signals between 0 and 1. A signal the offer does not ask for has no value: it is not counted
in the score and it is not read as "done" by the model. The score shown comes from written points
per criterion (required skills 35, closeness 20, wished skills 10, experience 10, degree 5,
languages 5, scaled to what the offer asks). A gradient-boosting model trained on CV-offer pairs
gives a rank beside it, with a constraint that the model cannot lower the note when a signal rises.
See [Evaluation](#evaluation) for why the model is not the score.

### The quiz (`core/quiz/`)

A LangGraph graph writes each new question and checks it before it is kept:

```
write ─► checks by code ─► second model critiques ─► it answers ─► level 3: third model ─► bank
 ▲            │ refusal        the proposed answer       blind          looks for an error
 └────────────┴────────────────────────┴────────────────────┴──────────────────┘  3 tries at most
```

- The writer (`gpt-oss-20b`) gets only the name and the description of a skill: nothing from the CV
  or the offer.
- Code refuses two identical choices, "all of the above", labelled choices, the answer written in
  the question, Markdown, an explanation that names a choice by its place, and a question that
  repeats one already asked.
- A larger model (`gpt-oss-120b`) critiques the answer and answers blind; at the advanced level a
  model of another family (Qwen) looks for an error. If the critic finds another right choice, both
  are accepted.
- Questions are kept in a **bank** in PostgreSQL by skill, language and level, then reused without
  any request.
- The server sends a question without its answer, shuffles the choices, counts the 60 seconds
  itself, and shows the result only at the end.

### Writing with a check (`core/faithful.py`)

Rewrites, letters and adaptations are written by `gpt-oss-20b`, and each sentence is then checked
against the lines of the CV it claims to rest on. The check looks for a figure, a skill, a name, a
responsibility or a stronger word that the CV does not state, a line that says "in charge of" turned
into "built", a quality the CV never claims ("collaborative"), and a word that agrees with a gender
(the writer's is unknown). A sentence that adds a fact the CV lacks is **refused** and removed or
asked again once; a doubtful one is shown as **to check**. The name and the contact details never
go to the model: they are added to the file afterwards.

### Documents (`core/documents.py`)

PDFs are made with Typst and Word files with python-docx. The data reaches Typst only as JSON, never
as markup, so a CV cannot inject anything into the layout.

### Accounts, privacy and limits

- Accounts use Better Auth, with the tables in an `auth` schema of the same database. The e-mail is
  verified, a forgotten password is reset by e-mail, and the messages are sent through SMTP.
- Analyses are kept 24 hours without an account and 30 days with one. Applications, letters, CVs and
  contact details stay until the person deletes them.
- Usage is limited per person, per address and per day: the daily allowance of the language-model
  features is counted in PostgreSQL, and the hourly request limits in Redis when it is there, else in
  the memory of the API.
- The language model receives text only when the person asks for a feature that needs it, and never
  the name, e-mail, phone or address.

### Safety

The server answers with security headers on every kind of response, never says what it is, listens
on `127.0.0.1` by default, and refuses to load its models when too little memory is free. The tests
include access to another person's data through every address, injection payloads, forged tokens,
trap files (very long text, huge archives) and the content of the logs. These are the project's own
checks, arranged by the OWASP Top 10:2025: **not an independent penetration test**.

## Evaluation

### What is measured

| Part | What is measured | Against |
|---|---|---|
| Skill extractor | exact and word-by-word F1 on English job ads | a dictionary of ESCO names |
| Skill search | share of right answers on skills never seen in training | the same model before fine-tuning |
| Match | how often the better-rated CV of a pair gets the better score | rules alone, a CV-only witness, chance; human judgments |
| CV score | behaviour tests; a run on 65 anonymised real CVs | no labels exist |
| Rewrite check | share of added inventions flagged, and of faithful sentences flagged | 10 fictional CVs |
| Quiz | a first reading of the accepted questions | a first reading, not by a person of each trade |

### Skill extractor (notebook 12)

Trained on two sets of hand-annotated English job ads (SkillSpan and Green): 12,337 sentences after
removing 1,132 duplicates and sentences also found in the test sets (23% of the SkillSpan test
sentences were in its training set). Mean of 3 runs:

| Method | Exact F1, SkillSpan | Exact F1, Green | Word-by-word F1, SkillSpan |
|---|---|---|---|
| ESCO dictionary | 0.180 | 0.113 | 0.166 |
| XLM-RoBERTa | 0.559 ± 0.004 | 0.442 ± 0.017 | 0.781 |
| **mmBERT (kept)** | 0.573 ± 0.011 | 0.434 ± 0.025 | 0.792 |

The two models tie, within the variation between runs: the rule fixed beforehand kept mmBERT. The
gap between exact (0.57) and word-by-word (0.79) shows that most remaining errors are about where a
skill starts and ends.

**In French**, with a model that only saw English: on 40 French sentences from job offers, annotated
by hand, the model scores 0.59 word by word and 0.27 exact, against 0.10 and 0.12 for a French
dictionary. So it finds French skills far better than a dictionary does. Its exact precision in
French is not established: it depends on who annotates, and annotators disagree on where a skill
starts and ends.

### Skill search (notebooks 11 and 13)

Four embedding models were compared on finding the skill that a sentence of a job ad names (top
10): BGE-M3 0.40, Qwen3 0.38, **e5-small 0.37 (kept: the better of the two small models, 118 M parameters)**,
Granite 0.33. The rule, written before the figures, was to choose on this task. Fine-tuning e5-small
on 35,441 pairs of equivalent ESCO names in French and English (a contrastive loss, 3 minutes),
measured on 2,787 skills held out before training:

| On skills never seen | Before | After |
|---|---|---|
| English name → French name, first answer | 76% | **87%** |
| French synonym, first answer | 65% | **72%** |
| Sentence of a job ad → skill, in the top 10 | 36% | **46%** (148 examples: less certain) |

Windows of 60 words beat one sentence per chunk (0.85 against 0.78) and the whole document (0.63).
An exact search over 100,397 vectors takes 0.2 ms, so no approximate index is used.

### Match (notebooks 14 and 16)

The only public set with CV-offer pairs and a fit label has **no licence**, labels that are noisy,
and a split that leaks: 476 of its 477 test CVs are also in training. Everything was pooled and
re-split by CV, and a witness that reads only the offer beats every model on the pooled pairs,
because some offers almost always get the same label.

For two CVs rated differently on **the same offer**, how often does the better-rated one get the
higher score?

| | CVs never seen | Offers never seen |
|---|---|---|
| Trained model | 59.9% | 63.3% |
| Written rules | 59.3% | 59.9% |
| Witness that reads only the CV | 53.3% | 58.9% |
| Chance | 50% | 50% |

These are weak results (about 4 duels in 10 are ranked wrongly), and on unseen CVs the model is not
clearly better than the rules (the interval of the gap contains zero). The held-out 20% was reused
and the signals corrected afterwards: **this is not a clean test**. The labels stop rising once about
a quarter of the asked skills are present, so the model's rank flattens while the rules keep
rising. That is why **the score shown comes from the rules and the model is only a rank beside it**.

Against **human judgment**: 150 pairs relabelled by a person without seeing the original labels
(a published audit). The written rules rank the pair judged "fit" above the pair judged "no fit"
**74.2%** of the time (95% interval 66 to 83; chance is 50%), the trained model 73.9%, the original
labels 65.1%, a witness that reads only the CV 52.4%, only the offer 48.0%. Both documents must be
read to get there. It does **not** show that our scores follow this person better than the original
labels do (the gap of 9 points ranges from -3 to +23), nor that the detailed rules beat plain text
similarity, which also scores 74.2%. A second person on 40 of these pairs barely agrees with the
first (kappa 0.09).

A set of 30 real CVs ranked against 5 ads by two recruiters **cannot judge the score**: for a given
offer, the two recruiters agree no more than chance, and their order depends mostly on the ad.

### CV score and reading

There is no label to measure the score against. Running the 65 anonymised real CVs of the same
public set found three defects, now fixed (white text wrongly accused, headings such as
"Professional Skills" ignored, "Developing…" not counted as an action). After the fixes the skills
section is found in 75% of them (48% before) and the score ranges from 35 to 91; **these figures
come from the CVs used to find the defects, so they are not an independent measure**. Known limit:
dates are read for only 42% of them, because two years separated by a space and no dash are too
ambiguous to count as a period.

### Rewrite check (notebook 17)

The data is **synthetic and declared so**: 10 invented CVs, French and English. The sentences to
judge are the real replies of the writing model for their weak lines, plus inventions added on
purpose (a figure, a tool, a company, a responsibility, a stronger word). The rules were adjusted on
3 CVs and run once on the other 7.

| | Result |
|---|---|
| Inventions flagged | 53 of 54 |
| Faithful sentences flagged by mistake | 3 of 49 |

**Read these figures as optimistic.** The set is smaller than planned (10 CVs, 78 real sentences,
instead of 30 and about 150). Most inventions were added by code, of the very kinds the rules look
for, and the rules and the labels have the same source. The fairer figure is the model's own
inventions: 6 of 7 flagged on all CVs, too few to give a rate. A false alarm found on a test CV was
fixed afterwards in the application. What no rule sees: "monitoring dashboards" (dashboards that
monitor) becoming "monitored dashboards".

### Quiz

In a first reading of 36 accepted questions (not by a person of each trade), 7 were wrong or
ambiguous; later versions did not lower the share: the review catches repeated questions and
disagreements, not factual errors. Hence the warning in the app, before and after the quiz: a quiz is
a self-test, not a proof.

### Limits

- The CV score is a set of written rules; no data says what a good CV is.
- The match labels are noisy and unlicensed, the model does not beat the rules on unseen CVs, and a
  more demanding offer gives a lower score: it measures the gap with that offer, not the worth of
  a CV. Comparing two offers with these scores is not valid.
- The French measure rests on 40 sentences and one annotator.
- Checking sentences is done by rules: it looks at figures, tools, names and strong words, not at
  meaning. Read every letter before sending it.
- Quiz questions can be wrong, and a first reading found about one in five.
- The API takes about 350 MB of memory (2.6 GB with PyTorch). In a container limited to 512 MB and to a
  tenth of a processor, as on a free host, reading a CV took 11 seconds, an offer 7 and a match 9, and
  starting the server took about two minutes (measured, with the example CV). The free language-model
  tier is small: this is a tool for a few people a day, not for a public.
- Nothing here is legal advice: recruitment tools are classed as high risk by the European AI Act.
  GetHired is a self-assessment tool for the candidate and does not rank candidates for anyone else.

## Run it

### What you need

- Docker, [uv](https://docs.astral.sh/uv/) and Python 3.12
- Node.js 20 or later
- A free [Groq](https://console.groq.com/keys) key
- To train the models: an NVIDIA graphics card (6 GB was enough), about 8 GB of disk for the base
  models and about 1 GB for the data

The commands below are those of Windows (the author's machine). On Linux or macOS, `.venv/Scripts/python.exe`
becomes `.venv/bin/python` (not tested).

### 1. Settings

```bash
cp .env.example .env
cp web/.env.example web/.env.local
```

Fill `GROQ_API_KEY`, `GETHIRED_DB_PASSWORD` (before the database is first created), and the secrets
described in both files. Make a secret with:

```bash
uv run python -c "import secrets; print(secrets.token_urlsafe(48))"
```

`AUTH_SECRET` must be the same value in `.env` and in `web/.env.local`. Neither file is ever committed.

### 2. The data and the models

The application runs two ONNX models, an index and a match model, all from `models/`, which is not in
this repository. You build them once (the PyTorch models of the first steps are only for training and
for making the ONNX files):

```bash
uv sync
cd exploration
uv sync --python 3.12
.venv/Scripts/python.exe -I download.py      # about 790 MB: ESCO, the skill sets, the job offers...
cd ../training
uv sync
cd ..
training/.venv/Scripts/python.exe training/download_models.py   # about 8 GB, once, safetensors only
training/.venv/Scripts/python.exe training/run.py 12            # skill extractor  -> models/skill-extractor
training/.venv/Scripts/python.exe training/run.py 13            # skill search     -> models/skill-embedder
training/.venv/Scripts/python.exe training/build_index.py       # ESCO vectors     -> models/skill-index
uv run python training/build_catalog.py                         # what the quiz reads of ESCO -> models/skill-index
training/.venv/Scripts/python.exe training/matching_data.py     # reads the CV-offer pairs once
training/.venv/Scripts/python.exe training/run.py 14            # match model      -> models/matching
uv run python training/export_onnx.py                           # what the API runs -> models/onnx (5 GB of memory)
```

`training/run.py` runs a notebook of `training/notebooks/` gently (low priority, stopped if free
memory runs low). `USE_HUB_KERNELS=NO` is set everywhere: without it, `transformers` could download
code and run it.

### 3. The database

```bash
docker compose up -d --wait                          # PostgreSQL 17 on 127.0.0.1:5434
uv run alembic -c api/alembic.ini upgrade head
```

Add `--profile cache` to the first command for Redis (it needs `GETHIRED_REDIS_PASSWORD`); without
it the API keeps its counters in its own memory.

### 4. The API

```bash
uv run python -m api                                 # http://127.0.0.1:8000
```

It listens on this computer only, and refuses to load the models when less than 0.4 GB of memory is
free (`--min-free-gb 0` to start anyway). The PyTorch models can still be used, on a graphics card
(they take about 1.5 GB of memory there):

```bash
training/.venv/Scripts/python.exe scripts/run_api_gpu.py
```

### 5. The interface

```bash
cd web
npm ci
npm run build
npm start                                            # http://localhost:3000
```

The e-mails (verification, forgotten password) go through any SMTP service: set `SMTP_URL` and
`MAIL_FROM` in `web/.env.local`. With [Resend](https://resend.com), the address is
`smtps://resend:<api-key>@smtp.resend.com:465`, and without a verified domain only the address of
your own Resend account receives. With [Brevo](https://www.brevo.com) (300 messages a day for free) it is
`smtp://<login>:<smtp key>@smtp-relay.brevo.com:587`, and `MAIL_FROM` must be an address verified in Brevo.
On Windows, `scripts/set_email.ps1 -Resend` writes both lines and
asks for the key without showing it. Without any SMTP service, run `node scripts/mail-catcher.mjs 1025`
(from `web/`) and start the interface with `SMTP_URL=smtp://127.0.0.1:1025`: every message is printed, with its
link. `node scripts/send-test-email.mjs you@example.com` sends a test.

### 6. Try it from the command line

```bash
uv run python -m core.cli my_cv.pdf offer.txt        # both scores, explained
uv run python -m core.cli my_cv.pdf offer.txt --llm groq   # with the optional language model
uv run python -m core.quiz my_cv.pdf offer.txt       # the quiz, in the terminal
```

## Put it online

The free setup this was made for: the interface on [Vercel](https://vercel.com), the API on
[Render](https://render.com) (a Docker image), the database on [Neon](https://neon.com), and any SMTP
service for the e-mails. The files are in the repository: `Dockerfile`, `render.yaml`,
`docker/start.sh` and `scripts/models_hub.py`.

1. **The models**, once, to a private repository of the [Hugging Face Hub](https://huggingface.co)
   (they are not in git, and one of them is trained on a data set without a license, so the
   repository stays private). After `hf auth login`:
   ```bash
   uv run python scripts/models_hub.py upload --repo your-name/gethired-models --private
   ```
2. **The database** on Neon. Its address, with `?sslmode=require`, is `DATABASE_URL` for the API
   (`postgresql+psycopg://...`) and `AUTH_DATABASE_URL` for the interface (`postgresql://...`). The API
   makes its tables when it starts; the interface makes its own `auth` schema when it is first used.
3. **The API** on Render: a new Blueprint from this repository (`render.yaml`). Give `MODELS_REPO`,
   `DATABASE_URL`, `AUTH_SECRET` and `GROQ_API_KEY`, and add a secret file named `hf_token` holding a
   read token of the Hub: the build fetches the models with it, and checks their sizes and SHA-256
   against the manifest. A token is never given as a variable, which would stay readable in the image.
4. **The interface** on Vercel: import the `web/` folder and set the variables of `web/.env.example`
   (`API_URL` is the Render address, `AUTH_SECRET` the same value as the API's, `TRUST_PROXY_HEADERS=true`).
   Set `GATEWAY_TIMEOUT_SECONDS=150`: a request that wakes a sleeping API waits for it to start;
   Vercel stops a function after 300 seconds.

What the free plans mean: Render's free service has 512 MB of memory (the API peaks at 452 MB in the
container test, with a tenth of a processor) and sleeps after 15 minutes without a request: the first
one waits about two minutes for the server to start, then a CV takes about ten seconds. That is
enough to try the tool, not to serve many people. To try the image on this computer:

```bash
docker build --build-arg MODELS_SOURCE=local --build-context localmodels=./models -t gethired-api .
```

## Reuse it

- **Another set of tools or skills.** `core/tools.py` lists tools that ESCO does not have, with the
  names people write; add yours there.
- **Another score.** The CV grid is `core/cv_score.py` and its advice `core/messages.py`, in French
  and English. The weights of the match are `HAND_WEIGHTS` in `core/matching.py`.
- **Another language.** The interface texts are `web/messages/fr.ts` and `en.ts`; the texts of the
  API (advice, criteria) are in `core/messages.py`.
- **Another language model.** The API writes with Groq: set `GROQ_MODEL` in `.env`. The two command-line
  tools also accept `--llm ollama` with `OLLAMA_MODEL`, which keeps everything on your machine.
- **Your own front end.** The contract is `web/openapi.json` (`API_DOCS=true` also serves it as a
  page). Every call carries `Authorization: Bearer <token>`: a JWT signed with HS256 and `AUTH_SECRET`,
  with `iss` = `gethired-web`, `aud` = `gethired-api`, `sub` (the owner), `kind` (`guest` or `user`),
  `iat` and `exp` (15 minutes at most). `api/auth.py` is the reference.
- **Another database.** Set `DATABASE_URL`; the migrations are in `api/migrations/`.
- **Your own models.** The training notebooks (`training/notebooks/`) say what each model learns;
  the application only needs `models/onnx` (made by `training/export_onnx.py`), `models/skill-index`
  and `models/matching`.

## Project layout

```
api/            the FastAPI server: routes, database, limits, the tokens, writing quota
core/           the reading of CVs, skills, scores, the writing with its check, documents, the quiz
core/runtime.py     the two models run with ONNX Runtime (core/models.py: the same with PyTorch, for training)
core/quiz/      question writing and checks (LangGraph), the bank, the session rules
ml/             what the notebooks share: skill spans, retrieval metrics, small networks
training/       the GPU environment, the notebooks 11 to 14, and the scripts that build and export the models
notebooks/      notebooks 08 to 10, 15 to 17: sector, salary, a network by hand, quiz, checks
exploration/    the download of the public data sets, with their licenses
web/            the Next.js interface, its gateway, the accounts, and its tests
tests/          the Python tests
scripts/        the commit check, the OpenAPI export, the sample CV, the GPU launcher, the e-mail setting,
                the models' upload and download
docker-compose.yml   PostgreSQL (and Redis, optional) on this computer
Dockerfile, render.yaml, docker/   the image of the API and its description for Render
```

The notebooks are `.py` files in the "percent" format with their executed `.ipynb` next to them;
`run_notebooks.py` builds and runs them with the same memory guard.

## Tests

```bash
uv run pytest                  # needs PostgreSQL (docker compose up -d --wait)
cd web
npm test                       # the interface
npm run typecheck
```

- **1,227 Python tests** against a real PostgreSQL, with a scripted fake in place of the language
  model: every path of the quiz graph, the rewrite check and the letters runs without a model. They
  include attempts to read another person's data, forged tokens, trap files and the content of the
  logs.
- **463 interface tests** (Vitest), 19 of which need a PostgreSQL (`TEST_AUTH_DATABASE_URL`), for the
  accounts, the gateway, the components and the pages.
- A pre-commit hook refuses private notes, secrets, `.env` files, data files and personal details.

## Data and licenses

Nothing below is included in this repository (`data/` and `models/` are not published), and the
models are not published (the deployed server fetches them from a private repository): one of them is
trained on a data set that has no license.

- **ESCO v1.2.1** (skills and occupations): free reuse with the statement *"This service uses the
  ESCO classification of the European Commission."* A modified version must be marked as such.
- **SkillSpan** (MIT), **Kompetencer** (MIT), **Skill Extraction Green** (CC BY 4.0), **TechWolf
  skill sets** (CC BY 4.0) and **SkillMatch-1K** (MIT): skill extraction and linking.
- **resume-job-description-fit** (Hugging Face): no license stated, noisy labels; used for the
  experiments only.
- **A published audit of its labels** (MIT; the paper is CC BY 4.0): 150 pairs relabelled by a person.
- **Vacancy-resume matching** (GPL-3.0): 65 anonymised real CVs, used privately to check the reading
  of CVs, never republished and never sent to an online model.
- **Other sources** that `exploration/download.py` also fetches for analysis only (a mirror of LinkedIn
  postings, the Arbeitnow job board, Resume Atlas...): their terms are written in `exploration/sources.py`,
  and none of their content is republished.
- **France Travail job offers**, January to June 2026 (Hugging Face, Apache-2.0 in the header of
  the card): the origin is not verified, so the offers are only analysed, never republished.
- **The sample CVs and the CVs of notebook 17 are invented.** The applications, letters and CVs in
  the screenshots are invented too.
- **Fonts:** Big Shoulders and Hanken Grotesk, through Fontsource (SIL Open Font License).
- **The code:** MIT license (`LICENSE`).
