"""A multiple-choice question: the prompts to write and solve one, and the checks made by code.

The model receives the skill's name and description from the reference (ESCO, or the tool list),
the language and the level. Nothing from the CV or from the ad.
"""

import json
import re
from dataclasses import dataclass

from core.quiz.skills import Details

PROMPT_VERSION = 4  # a new prompt starts a new set of questions in the bank
LANGUAGES = {"en": "English", "fr": "French"}
LEVELS = {1: "basic notions", 2: "practical use", 3: "advanced"}

MIN_STEM_CHARACTERS = 15
MAX_RIGHT = 2  # two defensible answers are accepted; three leave little to get wrong

LETTERS = "abcd"
# Four named choices rather than a list: the reply cannot hold three or five.
_FIELDS = ["stem", *(f"choice_{letter}" for letter in LETTERS), "answer", "explanation"]
QUESTION_SCHEMA = {
    "type": "object",
    "properties": {name: {"type": "string"} for name in _FIELDS}
    | {"answer": {"type": "string", "enum": list(LETTERS)}},
    "required": _FIELDS,
    "additionalProperties": False,
}
REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "marked_is_correct": {"type": "boolean"},
        "other_correct": {"type": "array", "items": {"type": "integer", "enum": [0, 1, 2, 3]}},
        "explanation": {"type": "string"},
    },
    "required": ["marked_is_correct", "other_correct", "explanation"],
    "additionalProperties": False,
}
SOLUTION_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "integer", "enum": [0, 1, 2, 3]},
        "unclear": {"type": "boolean"},
    },
    "required": ["answer", "unclear"],
    "additionalProperties": False,
}

CRITIC_SCHEMA = {
    "type": "object",
    "properties": {"error_found": {"type": "boolean"}, "problem": {"type": "string"}},
    "required": ["error_found", "problem"],
    "additionalProperties": False,
}

# Why a question was refused, as told to the writing model for its next attempt.
REASONS = {
    "unreadable": "the reply was not the expected JSON",
    "choices_count": "there were not exactly four choices",
    "choices_same": "two choices said the same thing",
    "bad_answer": "the index of the answer was wrong",
    "stem_short": "the question was too short",
    "all_or_none": "a choice referred to all or none of the others",
    "lettered": "the choices were labelled with letters or numbers",
    "markup": "the text held Markdown or line breaks written as \\n; write plain text only",
    "answer_in_stem": "the question gave the answer away",
    "no_explanation": "there was no explanation",
    "numbered": "the explanation pointed at a choice by its letter or number; choices are "
    "shuffled, so name it by its words",
    "same_answer": "the correct answer was that of another question on this skill; test "
    "something else",
    "duplicate": "a very similar question already exists",
    "disagreement": "another reader chose a choice that is not correct",
    "reviewed_wrong": "a reviewer found the marked answer wrong or outdated",
    "too_many_right": "three or four choices were correct",
    "unclear": "another reader found the question unclear, or no choice correct",
    "error_found": "a second reader found an error in the question, a marked choice or the "
    "explanation",
    "unreadable_check": "the question could not be checked",
    "unreachable": "the model did not answer",
}

_ALL_OR_NONE = re.compile(
    r"\b(?:all|none) of (?:the )?(?:above|these|them)\b|\bboth [a-d] and [a-d]\b|"
    r"\btoutes (?:les |ces )?(?:réponses|propositions)\b|\baucune (?:de ces|des) "
    r"(?:réponses|propositions)\b|\bles deux (?:réponses|propositions)\b",
    re.IGNORECASE,
)
_LABEL = re.compile(r"^\s*(?:[A-Da-d]|[1-4])\s*[).:]\s")
# a code fence, or a line break, real or written as two characters
_MARKUP = re.compile(r"```|\\n|\n")
# a choice pointed at by its place ("option 3", "la réponse B") or by the reviewer's mark: the
# candidate sees shuffled choices and no mark
_NUMBERED = re.compile(
    r"\b(?i:options?|choix|choices?|réponses?|answers?|propositions?)\s+"
    r"(?:(?:[0-4]|[A-D])\b|[a-d](?=\s*(?:[.,;)]|$)))"
    r"|\b(?i:(?:option|choix|réponse|affirmation|proposition)\s+(?:marquée?|cochée?)|"
    r"marked\s+(?:choice|option|answer|statement))\b"
)


@dataclass(frozen=True)
class Question:
    skill_key: str
    language: str  # "en" or "fr"
    difficulty: int  # 1 to 3
    stem: str
    choices: tuple[str, ...]
    answers: tuple[int, ...]  # positions of the correct choices, the writer's first
    explanation: str


def generation_prompt(
    skill: Details,
    language: str,
    difficulty: int,
    refused: list[str],
    known: list[tuple[str, str]] = (),  # questions already asked, with their answers
) -> str:
    french = language == "fr"
    name = skill.title_fr if french else skill.title
    description = skill.description_fr if french else skill.description
    ability = (
        "This skill is an ability: ask about a fact, a method, a rule or a term that someone who "
        "has it must know; never ask what a sensible person would do in a situation.\n"
        if skill.category == "skill"
        else ""
    )
    prompt = (
        "You write one multiple-choice question that checks whether someone really knows a "
        "skill.\n"
        f"Skill: {name}\n"
        f"What it is: {description}\n"
        f"{ability}"
        f"Write in {LANGUAGES[language]}. Level: {LEVELS[difficulty]}.\n"
        "Rules: four choices, one of them correct without any doubt and the others wrong. A "
        "clear and correct question comes first: ask only what you are sure of, nothing "
        "deprecated, no version number and no company's habits; the wrong choices are "
        "plausible; when possible the four have about the same length; write plain text, without "
        "Markdown or code blocks; do not label the choices; never write a choice about all or "
        "none of the others; the question must not give the answer away; explain the answer in "
        "one or two sentences, never naming a choice by its letter or place.\n"
        'Reply with JSON: {"stem": "...", "choice_a": "...", "choice_b": "...", '
        '"choice_c": "...", "choice_d": "...", "answer": "a, b, c or d", "explanation": "..."}'
    )
    if known:
        asked = " | ".join(f"{stem} (answer: {answer})" for stem, answer in known)
        prompt += f"\nAlready asked about this skill; test another point: {asked}"
    if refused:
        reasons = "; ".join(REASONS[reason] for reason in refused)
        prompt += f"\nA previous attempt was refused: {reasons}. Write a different question."
    return prompt


def solving_prompt(question: Question, order: list[int]) -> str:
    """The question as a candidate sees it, choices in the given order, answer unknown."""
    choices = "\n".join(f"{shown}. {question.choices[i]}" for shown, i in enumerate(order))
    return (
        "Answer this multiple-choice question. Reply with JSON: "
        '{"answer": <number of a correct choice>, "unclear": <true if the question cannot be '
        "understood or no choice is correct; several correct choices are fine>}.\n"
        f"Question: {question.stem}\n{choices}"
    )


def review_prompt(question: Question) -> str:
    """The question with its proposed answer, for a strict second look."""
    choices = "\n".join(
        f"{'*' if i in question.answers else ' '} {i}. {choice}"
        for i, choice in enumerate(question.choices)
    )
    return (
        "You review a multiple-choice question before candidates see it, as a strict expert. The "
        "proposed correct answer is marked with *. Is the marked choice factually correct and "
        "current (nothing deprecated)? Which OTHER choices are also correct? Reply with JSON "
        '{"marked_is_correct": <true or false>, "other_correct": [<their numbers, or nothing>], '
        '"explanation": "<only if other_correct is not empty: why each correct choice is correct, '
        f'in {LANGUAGES[question.language]}, about what they say, never their numbers or the mark>"}}.\n'
        f"Question: {question.stem}\n{choices}"
    )


def critic_prompt(question: Question) -> str:
    """For a reader of another model family, told to hunt for errors."""
    choices = "\n".join(
        f"{'*' if i in question.answers else ' '} {choice}"
        for i, choice in enumerate(question.choices)
    )
    return (
        "You hunt for errors in a multiple-choice question before candidates see it. The choices "
        "marked * are presented as correct. Check, in this order: is everything the question states "
        "true and coherent; is each marked choice really correct, including every function, "
        "command, account number or term in it; is an unmarked choice also correct; is the "
        "explanation true. Report only a real factual error or an incoherence, not style. Reply "
        'with JSON {"error_found": true or false, "problem": "one sentence, empty if none"}.\n'
        f"Question: {question.stem}\n{choices}\nExplanation: {question.explanation}"
    )


def _read_object(reply: str) -> dict | None:
    try:
        value = json.loads(reply[reply.find("{") : reply.rfind("}") + 1])
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def parse_question(reply: str, skill_key: str, language: str, difficulty: int) -> Question | None:
    value = _read_object(reply) or {}
    stem, explanation = value.get("stem"), value.get("explanation")
    choices = [value.get(f"choice_{letter}") for letter in LETTERS]
    answer = value.get("answer")
    if not (
        isinstance(stem, str)
        and all(isinstance(choice, str) for choice in choices)
        and answer in list(LETTERS)
        and isinstance(explanation, str)
    ):
        return None
    choices = tuple(choice.strip() for choice in choices)
    answers = (LETTERS.index(answer),)
    return Question(skill_key, language, difficulty, stem.strip(), choices, answers, explanation)


def parse_review(reply: str) -> tuple[bool, tuple[int, ...], str] | None:
    """Whether the marked choice is correct, which others are too, and why if there are any."""
    value = _read_object(reply) or {}
    right, others = value.get("marked_is_correct"), value.get("other_correct")
    explanation = value.get("explanation", "")
    if not (isinstance(right, bool) and isinstance(others, list) and isinstance(explanation, str)):
        return None
    if not all(type(number) is int and 0 <= number < len(LETTERS) for number in others):
        return None
    return right, tuple(others), explanation.strip()


def parse_solution(reply: str) -> tuple[int, bool] | None:
    value = _read_object(reply) or {}
    answer, unclear = value.get("answer"), value.get("unclear")
    if type(answer) is not int or not isinstance(unclear, bool):
        return None
    return answer, unclear


def parse_critic(reply: str) -> bool | None:
    """Whether an error was found; None when the reply does not say."""
    found = (_read_object(reply) or {}).get("error_found")
    return found if isinstance(found, bool) else None


def plain(text: str) -> str:
    """Words only, lower case: two texts that differ by punctuation are the same."""
    return " ".join(re.findall(r"\w+", text.casefold()))


def same_thing(text: str) -> str:
    """What makes two choices different: their words, or their characters when they have none
    ("+" and "&" are two choices, though both are empty once punctuation is dropped)."""
    return plain(text) or text.strip().casefold()


def points_at_a_choice(text: str) -> bool:
    return bool(_NUMBERED.search(text))


def problems(
    question: Question, known_stems: list[str] = (), known_answers: list[str] = ()
) -> list[str]:
    """What is wrong with a question, by code alone; an empty list when nothing is."""
    found = []
    choices = question.choices
    if len(choices) != 4 or not all(choices):
        found.append("choices_count")
    if len({same_thing(choice) for choice in choices}) < len(choices):
        found.append("choices_same")
    answers = question.answers
    positions = bool(answers) and len(set(answers)) == len(answers)
    positions = positions and all(0 <= position < len(choices) for position in answers)
    if not positions:
        found.append("bad_answer")
    elif len(answers) > MAX_RIGHT:
        found.append("too_many_right")
    if len(question.stem) < MIN_STEM_CHARACTERS:
        found.append("stem_short")
    if any(_ALL_OR_NONE.search(choice) for choice in choices):
        found.append("all_or_none")
    if any(_LABEL.match(choice) for choice in choices):
        found.append("lettered")
    if any(_MARKUP.search(part) for part in (question.stem, *choices)):
        found.append("markup")
    for position in answers if positions else ():
        words = plain(choices[position])
        if len(words) >= 5 and re.search(rf"\b{re.escape(words)}\b", plain(question.stem)):
            found.append("answer_in_stem")
            break
    if not question.explanation.strip():
        found.append("no_explanation")
    if points_at_a_choice(question.explanation):
        found.append("numbered")
    taken = {same_thing(answer) for answer in known_answers}
    if positions and any(same_thing(choices[position]) in taken for position in answers):
        found.append("same_answer")
    if plain(question.stem) in {plain(stem) for stem in known_stems}:
        found.append("duplicate")
    return found
