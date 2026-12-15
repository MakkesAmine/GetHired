"""The form of a question and the checks made by code, and the question bank."""

import json

import pytest

from core.quiz.bank import MadeBy, QuestionBank
from core.quiz.questions import (
    Question,
    generation_prompt,
    parse_question,
    parse_review,
    parse_solution,
    problems,
    review_prompt,
    solving_prompt,
)
from core.quiz.skills import Details

SKILL = Details(
    key="esco:sql",
    category="knowledge",
    title="SQL",
    title_fr="SQL (fr)",
    description="A language to query databases.",
    description_fr="Un langage pour interroger des bases de données.",
)


def question(**changes):
    values = {
        "skill_key": "esco:sql",
        "language": "en",
        "difficulty": 2,
        "stem": "Which clause filters rows after grouping?",
        "choices": ("HAVING", "WHERE", "ORDER BY", "LIMIT"),
        "answers": (0,),
        "explanation": "HAVING filters groups, WHERE filters rows before grouping.",
    }
    return Question(**{**values, **changes})


def test_a_sound_question_has_no_problem():
    assert problems(question()) == []


@pytest.mark.parametrize(
    "changes, problem",
    [
        ({"choices": ("HAVING", "WHERE", "ORDER BY")}, "choices_count"),
        ({"choices": ("HAVING", "having ", "ORDER BY", "LIMIT")}, "choices_same"),
        ({"answers": (4,)}, "bad_answer"),
        ({"answers": ()}, "bad_answer"),
        ({"answers": (0, 0)}, "bad_answer"),
        ({"answers": (0, 1, 2)}, "too_many_right"),
        ({"stem": "Which one?"}, "stem_short"),
        ({"choices": ("HAVING", "WHERE", "LIMIT", "All of the above")}, "all_or_none"),
        ({"choices": ("HAVING", "WHERE", "LIMIT", "Aucune de ces réponses")}, "all_or_none"),
        ({"choices": ("A) HAVING", "B) WHERE", "C) ORDER BY", "D) LIMIT")}, "lettered"),
        ({"stem": "Which clause, HAVING or another, filters grouped rows?"}, "answer_in_stem"),
        ({"explanation": " "}, "no_explanation"),
        # seen on a real reply: code fences and line breaks written as two characters
        ({"stem": "What does this print?\n```python\nprint(1)\n```"}, "markup"),
        ({"choices": ("\\n'025'", "'005'", "'25'", "'5'")}, "markup"),
    ],
)
def test_each_defect_is_named(changes, problem):
    assert problem in problems(question(**changes))


@pytest.mark.parametrize(
    "explanation",
    [
        "Option 3 is the usual way.",
        "La réponse 0 marche aussi.",
        "Choice B also works.",
        "Les choix 1 et 2 conviennent.",
        "Ce qui correspond exactement à l'option a.",
        "Ce qui correspond à l'affirmation marquée.",
        "The marked choice is also correct.",
    ],
)
def test_an_explanation_cannot_point_at_a_choice_by_its_place(explanation):
    assert "numbered" in problems(question(explanation=explanation))  # choices are shuffled


@pytest.mark.parametrize(
    "explanation",
    [
        "Python 3 options are read by argparse.",
        "La réponse a été donnée par HAVING.",
        "A method marked static receives no instance.",
    ],
)
def test_an_explanation_may_use_these_words_otherwise(explanation):
    assert problems(question(explanation=explanation)) == []


def test_a_choice_on_several_lines_is_refused():
    assert "markup" in problems(question(choices=("def f():\n    pass", "b", "c", "d")))


def test_choices_made_of_symbols_are_not_all_the_same_choice():
    # seen on a real run: "&", "+", "*", "-" are all empty once punctuation is dropped
    stem = "Which operator joins two strings in Python?"

    assert problems(question(stem=stem, choices=("&", "+", "*", "-"), answers=(1,))) == []


def test_a_symbol_is_a_repeat_only_of_the_same_symbol():
    symbols = question(choices=("&", "+", "*", "-"), answers=(1,))

    assert problems(symbols, known_answers=["%"]) == []
    assert problems(symbols, known_answers=["+"]) == ["same_answer"]


def test_a_question_whose_answer_was_already_asked_is_a_repeat():
    again = question(stem="Which keyword filters grouped rows, then?")

    assert problems(again, known_answers=["having"]) == ["same_answer"]


def test_being_correct_matters_more_than_being_short():
    longer = ("It filters the groups made by GROUP BY", "WHERE", "ORDER", "LIMIT")

    assert problems(question(choices=longer)) == []


def test_two_correct_answers_are_allowed():
    assert problems(question(answers=(0, 1))) == []


def test_a_question_already_in_the_bank_is_a_duplicate():
    known = ["which clause filters rows  after grouping"]

    assert problems(question(), known_stems=known) == ["duplicate"]


def test_reads_the_reply_of_the_writing_model():
    reply = json.dumps(
        {
            "stem": "S?",
            "choice_a": "a",
            "choice_b": "b",
            "choice_c": "c",
            "choice_d": "d",
            "answer": "c",
            "explanation": "Because.",
        }
    )

    read = parse_question(reply, "esco:sql", "fr", 1)

    assert (read.choices, read.answers, read.language) == (("a", "b", "c", "d"), (2,), "fr")
    assert parse_question("not json", "esco:sql", "fr", 1) is None
    assert parse_question('{"stem": "S?"}', "esco:sql", "fr", 1) is None


def test_reads_the_reply_of_the_checking_model():
    assert parse_solution('{"answer": 1, "unclear": false}') == (1, False)
    assert parse_solution('{"answer": "b", "unclear": false}') is None
    assert parse_solution("sorry") is None


def test_the_writing_prompt_holds_the_reference_text_and_the_language():
    prompt = generation_prompt(SKILL, "fr", 3, refused=[])

    assert "SQL (fr)" in prompt and SKILL.description_fr in prompt
    assert "French" in prompt and "advanced" in prompt
    assert SKILL.description not in prompt


def test_a_new_attempt_is_told_why_the_last_one_was_refused():
    prompt = generation_prompt(SKILL, "en", 2, refused=["disagreement"])

    assert "a choice that is not correct" in prompt


def test_the_writer_is_told_what_was_already_asked():
    asked = "Which keyword removes duplicate rows?"

    assert asked in generation_prompt(SKILL, "en", 2, [], known=[(asked, "DISTINCT")])
    assert "DISTINCT" in generation_prompt(SKILL, "en", 2, [], known=[(asked, "DISTINCT")])
    assert "Already asked" not in generation_prompt(SKILL, "en", 2, [])


def test_an_ability_is_tested_through_what_one_must_know():
    ability = Details(**{**vars(SKILL), "category": "skill", "title": "manage the ledger"})

    assert "never ask what a sensible person would do" in generation_prompt(ability, "en", 2, [])
    assert "sensible person" not in generation_prompt(SKILL, "en", 2, [])


def test_the_review_sees_the_proposed_answer():
    prompt = review_prompt(question(answers=(1,)))

    assert "* 1. WHERE" in prompt and "* 0. HAVING" not in prompt


def test_the_review_explains_in_the_language_of_the_question():
    assert "in French" in review_prompt(question(language="fr"))
    assert "in English" in review_prompt(question())


def test_reads_the_verdict_of_the_review():
    agreed = '{"marked_is_correct": true, "other_correct": [], "explanation": ""}'
    refused = '{"marked_is_correct": false, "other_correct": [2], "explanation": "C too."}'

    assert parse_review(agreed) == (True, (), "")
    assert parse_review(refused) == (False, (2,), "C too.")
    assert parse_review('{"marked_is_correct": "yes", "other_correct": []}') is None
    assert parse_review('{"marked_is_correct": true, "other_correct": [7]}') is None


def test_the_checking_prompt_hides_the_answer_and_follows_the_given_order():
    prompt = solving_prompt(question(), order=[2, 0, 3, 1])

    assert "0. ORDER BY" in prompt and "1. HAVING" in prompt
    assert "filters groups" not in prompt  # the explanation would give the answer away
    assert "several correct choices are fine" in prompt


# The bank


def test_the_bank_keeps_questions_from_one_run_to_the_next(tmp_path):
    path = tmp_path / "bank.json"
    QuestionBank(path).add(question())

    bank = QuestionBank(path)

    assert bank.find("esco:sql", "en", 2) == [question()]
    assert bank.find("esco:sql", "fr", 2) == []
    assert bank.find("esco:sql", "en", 1) == []  # written for another level


def test_the_bank_file_remembers_which_models_made_a_question(tmp_path):
    path = tmp_path / "bank.json"

    QuestionBank(path).add(question(), MadeBy("groq/writer", "groq/checker", None))

    row = json.loads(path.read_text("utf-8"))[0]
    assert row["made_by"] == {"writer": "groq/writer", "checker": "groq/checker", "second_reader": None}


def test_a_question_reported_as_wrong_is_not_served_again(tmp_path):
    path = tmp_path / "bank.json"
    bank = QuestionBank(path)
    bank.add(question())

    bank.report(question())

    assert QuestionBank(path).find("esco:sql", "en", 2) == []
    assert QuestionBank(path).stems("esco:sql", "en") == [question().stem]
