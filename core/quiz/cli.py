"""Writes a quiz on the skills a job ad asks for and your CV shows, to take in the terminal.

    .venv/Scripts/python.exe -m core.quiz cv.pdf offre.txt
    .venv/Scripts/python.exe -m core.quiz cv.pdf ad.txt --lang en --llm ollama

Three questions a skill, one a level. The models only receive the names and descriptions of
skills and questions they wrote: nothing of the CV or of the ad. Questions are kept in
data/quiz/bank.json: new ones are written until a skill has --per-level of them at each level,
then they are drawn from the bank.
"""

import argparse
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from core.cleaning import clean_text
from core.llm import ENV_FILE, PROVIDERS, LlmNotReady, LlmQuota, setting
from core.llm import connect as connect_llm
from core.matching import read_cv
from core.messages import LANGUAGE_MODEL, NOT_FOUND, QUIZ, UNREADABLE
from core.offer import read_offer
from core.quiz.bank import QuestionBank
from core.quiz.generate import Generator
from core.quiz.questions import CRITIC_SCHEMA, QUESTION_SCHEMA, REVIEW_SCHEMA, SOLUTION_SCHEMA
from core.quiz.session import QuizSession, by_skill
from core.quiz.skills import SkillCatalog, choose_skills
from core.reading import UnreadableDocument, read_document

BANK_FILE = Path(__file__).resolve().parents[2] / "data" / "quiz" / "bank.json"
LEVELS = (1, 2, 3)  # basic notions, practical use, advanced: one question each
WRITING_TEMPERATURE = 0.7  # questions should differ from one another
PER_LEVEL = 3  # questions collected for a skill at a level, unless the settings say otherwise


def questions_per_level(env_file: Path = ENV_FILE) -> int:
    """How many questions to collect before the bank is enough: QUIZ_QUESTIONS_PER_LEVEL."""
    try:
        return max(1, int(setting("QUIZ_QUESTIONS_PER_LEVEL", env_file) or PER_LEVEL))
    except ValueError:
        return PER_LEVEL


def load_models():
    from core.runtime import load_finder

    return load_finder()


def take(session: QuizSession, text: dict, count: int, ask: Callable):
    asked = session.next()
    print()
    heading = {"number": asked.number, "count": count, "skill": asked.skill, "level": asked.level}
    print(text["question"].format(**heading))
    print(asked.stem)
    for position, choice in enumerate(asked.choices, 1):
        print(f"  {position}. {choice}")
    reply = ask(text["prompt"]).strip()
    choice = int(reply) - 1 if reply in ("1", "2", "3", "4") else None
    session.answer(asked.number, choice)
    if session.items[asked.number - 1].late:
        print(text["too_late"])


def show_results(session: QuizSession, text: dict) -> None:
    outcomes = session.results()
    print()
    right = sum(outcome.right for outcome in outcomes)
    print(text["result"].format(right=right, total=len(outcomes)))
    for line in by_skill(outcomes):
        judged = {"skill": line.skill, "right": line.right, "asked": line.asked}
        print(text["skill_line"].format(**judged, verdict=text[line.verdict]))
    for outcome in outcomes:
        verdict = text["good" if outcome.right else "review"]
        level = text["level"].format(level=outcome.level)
        print(f"\n{outcome.number}. {outcome.skill} ({level}) : {verdict}")
        print(f"   {outcome.stem}")
        print(f"   {text['your'].format(choice=outcome.your_choice or text['none'])}")
        label = "rights" if len(outcome.right_choices) > 1 else "right"
        print(f"   {text[label].format(choice=' ; '.join(outcome.right_choices))}")
        print(f"   {outcome.explanation}")
    print(f"\n{text['limits']}\n{text['warning']}")


def main(
    argv: list[str] | None = None,
    load: Callable = load_models,
    connect: Callable = connect_llm,
    ask: Callable[[str], str] = input,
    clock: Callable[[], float] = time.monotonic,
    bank_path: Path = BANK_FILE,
    catalog: SkillCatalog | None = None,
) -> int:
    parser = argparse.ArgumentParser(prog="core.quiz", description=__doc__.split("\n")[0])
    parser.add_argument("cv", help="a PDF or Word file")
    parser.add_argument("ad", help="the text of a job ad, in a .txt file")
    parser.add_argument("--lang", choices=["fr", "en"], default="fr")
    parser.add_argument("--llm", choices=list(PROVIDERS), default="groq")
    parser.add_argument("--per-level", type=int, help="questions to collect by skill and level")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stdin):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    text = QUIZ[args.lang]
    for path in (args.cv, args.ad):
        if not Path(path).is_file():
            print(NOT_FOUND[args.lang].format(path=path))
            return 1
    try:
        document = read_document(args.cv)
        write = connect(args.llm, schema=QUESTION_SCHEMA, temperature=WRITING_TEMPERATURE)
        check_model = PROVIDERS[args.llm]["check_model"]
        solve = connect(args.llm, model=check_model, schema=SOLUTION_SCHEMA)
        review = connect(args.llm, model=check_model, schema=REVIEW_SCHEMA)
        second = PROVIDERS[args.llm].get("critic")  # no model of another family set for Ollama
        critic = connect(args.llm, schema=CRITIC_SCHEMA, **second) if second else None
    except UnreadableDocument as error:
        print(UNREADABLE[error.reason][args.lang])
        return 1
    except LlmNotReady as missing:
        print(LANGUAGE_MODEL["no_key"][args.lang].format(name=missing))
        return 1

    finder, embedder = load()
    cv = read_cv(document.text, finder, embedder.passages)
    offer = read_offer(
        clean_text(Path(args.ad).read_text(encoding="utf-8")), finder, embedder.queries
    )
    skills = choose_skills(cv, offer, catalog or SkillCatalog.load())
    if not skills:
        print(text["no_skill"])
        return 0

    per_level = questions_per_level() if args.per_level is None else max(1, args.per_level)
    bank = QuestionBank(bank_path)
    generator = Generator(write, solve, review, bank, critic=critic, per_level=per_level)
    session = QuizSession(clock=clock)
    names = [skill.title_fr if args.lang == "fr" else skill.title for skill in skills]
    tasks = [(skill, name, level) for skill, name in zip(skills, names) for level in LEVELS]
    print("\n" + text["intro"].format(skills=", ".join(names), count=len(tasks)))
    # One worker writes the questions in turn, so the first is shown while the others are made.
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        coming = [pool.submit(generator, skill, args.lang, level) for skill, _, level in tasks]
        told = False  # the daily limit is said once; what can still be asked is asked
        for (_, name, level), future in zip(tasks, coming):
            if not future.done():
                print(text["preparing"])
            try:
                made = future.result()
            except LlmQuota:
                if not told:
                    print(text["quota"])
                    told = True
                continue
            if made.question is None:
                print(text["skipped"].format(skill=name, level=level))
                continue
            session.add(made.question, name)
            take(session, text, len(tasks), ask)
    finally:
        pool.shutdown(cancel_futures=True)

    if not session.items:
        print(text["nothing"])
        return 1
    show_results(session, text)
    while (reply := ask(text["report"]).strip()).isdigit():
        number = int(reply)
        if 1 <= number <= len(session.items):
            bank.report(session.question(number))
            print(text["reported"].format(number=number))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
