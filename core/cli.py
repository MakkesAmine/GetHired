"""Scores a CV, and compares it with a job ad.

    .venv/Scripts/python.exe -m core.cli my_cv.pdf
    .venv/Scripts/python.exe -m core.cli my_cv.pdf ad.txt --lang en
    .venv/Scripts/python.exe -m core.cli my_cv.pdf --llm groq

Everything runs on this computer, unless you ask for `--llm groq`: the lines of your experience,
with personal data masked, are then sent to Groq. `--llm ollama` asks a model on this computer.
"""

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

from core.cleaning import clean_text
from core.cv_score import score_cv
from core.judge import ConcreteResultJudge
from core.llm import PROVIDERS, LlmNotReady
from core.llm import connect as connect_llm
from core.match_report import match_details
from core.matching import read_cv
from core.messages import CATEGORIES, LANGUAGE_MODEL, NOT_FOUND, REPORT, UNREADABLE
from core.offer import read_offer
from core.reading import UnreadableDocument, read_document

JUDGE_CACHE = Path(__file__).resolve().parents[1] / "data" / "cache" / "judge.json"


def load_models():
    """The skill finder, the embedder and the matching model, from the models/ folder."""
    from core.match_model import MatchModel
    from core.runtime import MODELS, load_finder

    finder, embedder = load_finder()
    return finder, embedder, MatchModel(MODELS / "matching")


def cv_report(document, finder, language: str, judge=None) -> list[str]:
    report = score_cv(document, finder.find, judge)
    lines = [REPORT[language]["cv_score"].format(score=report.total), ""]
    for category, (points, most) in report.category_scores().items():
        lines.append(f"  {CATEGORIES[category][language]:<26}{points:>3}/{most}")
    if advice := report.advice(language):
        lines += ["", REPORT[language]["to_fix"]]
        lines += [f"  {number}. {sentence}" for number, sentence in enumerate(advice, 1)]
    if judge:
        state = "failed" if judge.error else "used"
        note = LANGUAGE_MODEL[state][language].format(model=judge.model, error=judge.error)
        lines += ["", note]
    return lines


def match_report(cv, offer, model, language: str) -> list[str]:
    """The score comes from the written rules; the trained model is only shown beside it."""
    text = REPORT[language]
    details = match_details(cv, offer, model, language)
    lines = [text["match"].format(score=details.score)]
    if details.model_rank is not None:
        lines.append(text["model_rank"].format(score=details.model_rank))
    lines += [details.note, ""]
    for each in details.lines:
        earned = f"{each.earned}/{each.worth}" if each.earned is not None else "—"
        lines.append(f"  {each.label:<26}{earned:>6}   {each.detail}")
        if each.missing:
            lines.append(f"      {text['missing'].format(names=', '.join(each.missing))}")
    return lines


def main(
    argv: list[str] | None = None,
    load: Callable = load_models,
    connect: Callable = connect_llm,
    cache: Path = JUDGE_CACHE,
) -> int:
    parser = argparse.ArgumentParser(prog="core.cli", description=__doc__.split("\n")[0])
    parser.add_argument("cv", help="a PDF or Word file")
    parser.add_argument("ad", nargs="?", help="the text of a job ad, in a .txt file")
    parser.add_argument("--lang", choices=["fr", "en"], default="fr")
    parser.add_argument(
        "--llm", choices=list(PROVIDERS), help="let a language model judge the experience lines"
    )
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    for path in (args.cv, args.ad):
        if path and not Path(path).is_file():
            print(NOT_FOUND[args.lang].format(path=path))
            return 1
    try:
        document = read_document(args.cv)
    except UnreadableDocument as error:
        print(UNREADABLE[error.reason][args.lang])
        return 1
    judge = None
    if args.llm:
        try:
            judge = ConcreteResultJudge(connect(args.llm), cache)
        except LlmNotReady as missing:
            print(LANGUAGE_MODEL["no_key"][args.lang].format(name=missing))
            return 1
    finder, embedder, model = load()
    lines = cv_report(document, finder, args.lang, judge)
    if args.ad:
        ad = clean_text(Path(args.ad).read_text(encoding="utf-8"))
        cv = read_cv(document.text, finder, embedder.passages)
        offer = read_offer(ad, finder, embedder.queries)
        lines += ["", *match_report(cv, offer, model, args.lang)]
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
