"""Writing and checking questions, with stand-ins for both models."""

import json
import random
import re

import pytest

from core.llm import LlmQuota
from core.quiz.bank import MadeBy, QuestionBank
from core.quiz.generate import Generator
from core.quiz.skills import Details

SKILL = Details(
    key="esco:sql",
    category="knowledge",
    title="SQL",
    title_fr="SQL",
    description="A language to query databases.",
    description_fr="Un langage de requêtes.",
)
STEM = "Which clause filters rows after grouping?"
CHOICES = ["HAVING", "WHERE", "ORDER BY", "LIMIT"]


def written(choices=CHOICES, stem=STEM, answer=0):
    reply = {f"choice_{letter}": choice for letter, choice in zip("abcd", choices)}
    return json.dumps({"stem": stem, **reply, "answer": "abcd"[answer], "explanation": "It does."})


class Script:
    """Gives the replies in order and keeps the prompts."""

    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def picking(choice, unclear=False):
    """A checking model that always picks the choice with this text, wherever it is shown."""

    def solve(prompt):
        number = re.search(rf"^(\d)\. {re.escape(choice)}$", prompt, re.MULTILINE)[1]
        return json.dumps({"answer": int(number), "unclear": unclear})

    return solve


def satisfied(prompt):
    """A review that finds nothing wrong."""
    return '{"marked_is_correct": true, "other_correct": []}'


def also(*numbers):
    """A review that finds these other choices correct too."""
    reply = {"marked_is_correct": True, "other_correct": list(numbers)}
    return lambda prompt: json.dumps({**reply, "explanation": "Both do."})


def generator(write, solve, bank=None, review=satisfied, critic=None, per_level=1):
    bank = bank or QuestionBank()
    return Generator(write, solve, review, bank, random.Random(0), critic, per_level)


def approved(prompt):
    """A second reader that finds no error."""
    return '{"error_found": false, "problem": ""}'


def flagged(prompt):
    return '{"error_found": true, "problem": "Account 623 is advertising."}'


def numbered(number):
    """A question that differs from the others by its stem and its answers."""
    choices = [f"yes {number}", f"no {number}", f"maybe {number}", f"never {number}"]
    return written(stem=f"Which clause number {number} is it?", choices=choices)


def picks_yes(prompt):
    number = re.search(r"^(\d)\. yes \d+$", prompt, re.MULTILINE)[1]
    return json.dumps({"answer": int(number), "unclear": False})


def test_a_sound_question_is_checked_then_kept():
    bank = QuestionBank()

    made = generator(Script(written()), picking("HAVING"), bank)(SKILL, "en", 2)

    assert (made.question.stem, made.attempts, made.rejections) == (STEM, 1, [])
    assert bank.find("esco:sql", "en", 2) == [made.question]


class Recording(QuestionBank):
    """A bank that remembers which models were said to have made each question."""

    def __init__(self):
        super().__init__()
        self.made_by = []

    def add(self, question, made_by=None):
        self.made_by.append(made_by)
        super().add(question, made_by)


def named(name, function):
    function.model = name
    return function


def test_the_models_behind_a_kept_question_are_recorded_with_it():
    bank = Recording()
    write = named("groq/writer", Script(written()))
    solve = named("groq/checker", picking("HAVING"))
    review = named("groq/checker", lambda prompt: satisfied(prompt))

    Generator(write, solve, review, bank, random.Random(0))(SKILL, "en", 2)

    assert bank.made_by == [MadeBy("groq/writer", "groq/checker", None)]


def test_an_advanced_question_records_its_second_reader_too():
    bank = Recording()
    write = named("groq/writer", Script(written()))
    solve = named("groq/checker", picking("HAVING"))
    review = named("groq/checker", lambda prompt: satisfied(prompt))
    critic = named("groq/second", lambda prompt: approved(prompt))

    Generator(write, solve, review, bank, random.Random(0), critic)(SKILL, "en", 3)

    assert bank.made_by == [MadeBy("groq/writer", "groq/checker", "groq/second")]


def test_models_that_do_not_say_their_name_are_recorded_as_unknown():
    bank = Recording()

    generator(Script(written()), picking("HAVING"), bank)(SKILL, "en", 2)

    assert bank.made_by == [MadeBy(None, None, None)]


def test_a_question_from_the_bank_needs_no_model():
    bank = QuestionBank()
    first = generator(Script(written()), picking("HAVING"), bank)(SKILL, "en", 2)

    again = generator(Script(), Script(), bank)(SKILL, "en", 2)

    assert again.from_bank and again.question == first.question and again.attempts == 0


def test_a_flawed_question_is_written_again_and_told_why():
    write = Script(written(choices=["HAVING", "WHERE", "LIMIT", "All of the above"]), written())

    made = generator(write, picking("HAVING"))(SKILL, "en", 2)

    assert (made.attempts, made.rejections) == (2, ["all_or_none"])
    assert made.refused[0][0].choices[-1] == "All of the above"  # kept for review
    assert "referred to all or none" in write.prompts[1]


def test_the_checking_model_must_find_the_same_answer():
    write = Script(written(), written(), written())

    made = generator(write, picking("WHERE"))(SKILL, "en", 2)

    assert made.question is None
    assert (made.attempts, made.rejections) == (3, ["disagreement"] * 3)


def test_an_unclear_question_is_refused():
    write = Script(written(), written(), written())

    made = generator(write, picking("HAVING", unclear=True))(SKILL, "en", 2)

    assert made.rejections == ["unclear"] * 3


@pytest.mark.parametrize("picked", ["HAVING", "WHERE"])
def test_a_second_correct_answer_is_kept_with_the_first(picked):
    made = generator(Script(written()), picking(picked), review=also(1))(SKILL, "en", 2)

    assert made.question.answers == (0, 1) and made.rejections == []


def test_the_explanation_covers_the_second_answer():
    made = generator(Script(written()), picking("HAVING"), review=also(1))(SKILL, "en", 2)

    assert made.question.explanation == "Both do."  # the writer's one said the other was wrong


def test_a_second_answer_without_an_explanation_is_not_kept():
    silent = '{"marked_is_correct": true, "other_correct": [1], "explanation": " "}'
    write = Script(written(), written(), written())

    made = generator(write, picking("HAVING"), review=lambda prompt: silent)(SKILL, "en", 2)

    assert made.question is None and made.rejections == ["unreadable_check"] * 3


def test_the_review_cannot_point_at_a_choice_by_its_number_either():
    reply = '{"marked_is_correct": true, "other_correct": [1], "explanation": "Option 1 too."}'
    write = Script(written(), written(), written())

    made = generator(write, picking("HAVING"), review=lambda prompt: reply)(SKILL, "en", 2)

    assert made.question is None and made.rejections == ["numbered"] * 3


def test_three_correct_answers_are_too_many():
    write = Script(written(), written(), written())

    made = generator(write, picking("HAVING"), review=also(1, 2))(SKILL, "en", 2)

    assert made.question is None and made.rejections == ["too_many_right"] * 3


def test_the_writer_is_told_what_was_already_asked_about_the_skill():
    bank = QuestionBank()
    generator(Script(written()), picking("HAVING"), bank)(SKILL, "en", 1)
    other = ["DISTINCT", "UNIQUE", "ONLY", "SINGLE"]
    write = Script(written(stem="Which keyword removes duplicate rows?", choices=other))

    generator(write, picking("DISTINCT"), bank)(SKILL, "en", 2)

    assert STEM in write.prompts[0] and "HAVING" in write.prompts[0]


def test_the_same_answer_is_not_asked_twice_about_a_skill():
    bank = QuestionBank()
    generator(Script(written()), picking("HAVING"), bank)(SKILL, "en", 1)
    write = Script(*[written(stem=f"Once more, which clause is it, take {n}?") for n in range(3)])

    made = generator(write, picking("HAVING"), bank)(SKILL, "en", 2)

    assert made.question is None and made.rejections == ["same_answer"] * 3


def test_a_critic_that_sees_the_answer_has_the_last_word():
    write = Script(written(), written())
    review = Script(
        '{"marked_is_correct": false, "other_correct": []}',
        '{"marked_is_correct": true, "other_correct": []}',
    )

    made = generator(write, picking("HAVING"), review=review)(SKILL, "en", 2)

    assert (made.attempts, made.rejections) == (2, ["reviewed_wrong"])
    assert made.question is not None and "* 0. HAVING" in review.prompts[0]


def test_a_model_that_does_not_answer_is_a_refusal_not_a_crash():
    write = Script(ConnectionError("down"), "not json", written())

    maker = generator(write, picking("HAVING"))
    made = maker(SKILL, "en", 2)

    assert made.rejections == ["unreachable", "unreadable"]
    assert made.question is not None
    assert maker.errors == ["ConnectionError: down"]


def test_the_answer_is_not_told_to_the_checking_model_by_its_position():
    seen = []

    def solve(prompt):
        seen.append(re.search(r"^(\d)\. HAVING$", prompt, re.MULTILINE)[1])
        return picking("HAVING")(prompt)

    for seed in range(8):
        rng = random.Random(seed)
        Generator(Script(written()), solve, satisfied, QuestionBank(), rng)(SKILL, "en", 2)

    assert len(set(seen)) > 1


@pytest.mark.parametrize("out_of_quota", ["write", "solve", "review"])
def test_a_quota_used_up_is_not_tried_again(out_of_quota):
    models = {"write": Script(written()), "solve": picking("HAVING"), "review": satisfied}
    models[out_of_quota] = Script(LlmQuota("requests per day"))
    maker = generator(models["write"], models["solve"], review=models["review"])

    for _ in range(2):  # the second skill must not spend a single request more
        with pytest.raises(LlmQuota):
            maker(SKILL, "en", 2)


def test_the_bank_still_serves_when_the_quota_is_used_up():
    bank = QuestionBank()
    generator(Script(written()), picking("HAVING"), bank)(SKILL, "en", 2)
    maker = generator(Script(LlmQuota("requests per day")), Script(), bank)
    with pytest.raises(LlmQuota):
        maker(SKILL, "en", 3)

    assert maker(SKILL, "en", 2).from_bank


def test_an_advanced_question_is_read_by_a_second_reader_before_it_is_kept():
    bank, critic = QuestionBank(), Script(approved(None))

    made = generator(Script(written()), picking("HAVING"), bank, critic=critic)(SKILL, "en", 3)

    assert bank.find("esco:sql", "en", 3) == [made.question]
    [prompt] = critic.prompts
    assert "* HAVING" in prompt and "  WHERE" in prompt and "It does." in prompt


@pytest.mark.parametrize("level", [1, 2])
def test_the_second_reader_is_only_asked_about_advanced_questions(level):
    made = generator(Script(written()), picking("HAVING"), critic=Script())(SKILL, "en", level)

    assert made.question is not None


def test_a_flagged_question_is_not_kept_and_the_writer_is_told():
    bank, write = QuestionBank(), Script(written(), written())
    critic = Script(flagged(None), approved(None))

    made = generator(write, picking("HAVING"), bank, critic=critic)(SKILL, "en", 3)

    assert (made.attempts, made.rejections) == (2, ["error_found"])
    assert len(bank.find("esco:sql", "en", 3)) == 1
    assert "a second reader found an error" in write.prompts[1]


@pytest.mark.parametrize(
    "reply, reason",
    [("no", "unreadable_check"), ('{"error_found": "no"}', "unreadable_check"),
     (ConnectionError("down"), "unreachable")],
)
def test_an_advanced_question_the_second_reader_did_not_judge_is_not_kept(reply, reason):
    bank = QuestionBank()
    critic = Script(reply, reply, reply)
    write = Script(written(), written(), written())

    made = generator(write, picking("HAVING"), bank, critic=critic)(SKILL, "en", 3)

    assert made.question is None and made.rejections == [reason] * 3
    assert bank.find("esco:sql", "en", 3) == []


def test_without_the_second_readers_quota_only_the_advanced_level_stops():
    write = Script(written(), numbered(1))
    critic = Script(LlmQuota("requests per day"))

    def solve(prompt):
        return (picking("HAVING") if "HAVING" in prompt else picks_yes)(prompt)

    maker = generator(write, solve, critic=critic)

    with pytest.raises(LlmQuota):
        maker(SKILL, "en", 3)
    with pytest.raises(LlmQuota):
        maker(SKILL, "en", 3)  # not a single request more
    made = maker(SKILL, "en", 2)

    assert made.question is not None and len(write.prompts) == 2


def test_writes_a_new_question_until_the_level_has_enough_of_them():
    bank = QuestionBank()
    write = Script(numbered(1), numbered(2))
    maker = generator(write, picks_yes, bank, per_level=2)

    first, second = maker(SKILL, "en", 2), maker(SKILL, "en", 2)
    third = maker(SKILL, "en", 2)

    assert not first.from_bank and not second.from_bank and third.from_bank
    assert len(bank.find("esco:sql", "en", 2)) == 2 and len(write.prompts) == 2
    assert third.question in (first.question, second.question)


def test_a_full_level_gives_any_of_its_questions():
    bank = QuestionBank()
    maker = generator(Script(numbered(1), numbered(2)), picks_yes, bank, per_level=2)
    maker(SKILL, "en", 2), maker(SKILL, "en", 2)

    served = {maker(SKILL, "en", 2).question.stem for _ in range(20)}

    assert len(served) == 2


@pytest.mark.parametrize(
    "replies, attempts",
    [([LlmQuota("requests per day")], 0), (["no"], 1)],
    ids=["no quota", "nothing usable"],
)
def test_a_level_not_yet_full_is_served_from_the_bank_when_writing_fails(replies, attempts):
    bank = QuestionBank()
    first = generator(Script(numbered(1)), picks_yes, bank, per_level=3)(SKILL, "en", 2)

    again = generator(Script(*replies), Script(), bank, per_level=3)(SKILL, "en", 2)

    assert again.from_bank and again.question == first.question and again.attempts == attempts


def test_only_the_last_questions_of_the_skill_are_shown_to_the_writer():
    bank = QuestionBank()
    write = Script(*[numbered(n) for n in range(1, 16)])
    maker = generator(write, picks_yes, bank, per_level=15)

    for _ in range(15):
        maker(SKILL, "en", 2)

    shown = re.findall(r"Which clause number (\d+) is it\?", write.prompts[-1])
    assert shown == [str(n) for n in range(3, 15)]  # twelve of the fourteen already asked


def test_adding_to_a_level_that_has_a_question_costs_one_attempt_only():
    bank = QuestionBank()
    generator(Script(numbered(1)), picks_yes, bank, per_level=3)(SKILL, "en", 2)
    write = Script("no", numbered(2))

    again = generator(write, picks_yes, bank, per_level=3)(SKILL, "en", 2)

    assert again.from_bank and again.rejections == ["unreadable"] and len(write.prompts) == 1


class Seconds:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_a_model_that_ran_out_of_requests_is_asked_again_after_a_while():
    clock, write = Seconds(), Script(LlmQuota("per day"), written())
    made = Generator(write, picking("HAVING"), satisfied, QuestionBank(), random.Random(0),
                     clock=clock, quota_pause_seconds=1800)

    with pytest.raises(LlmQuota):
        made(SKILL, "en", 2)
    with pytest.raises(LlmQuota):  # during the pause: refused without any request
        made(SKILL, "en", 2)
    asked_during_the_pause = len(write.prompts)
    clock.now += 1801
    question = made(SKILL, "en", 2).question

    assert asked_during_the_pause == 1  # the second refusal cost no request
    assert question is not None and len(write.prompts) == 2


def test_the_pause_has_a_default_of_half_an_hour():
    write = Script(LlmQuota("per day"))
    made = Generator(write, picking("HAVING"), satisfied, QuestionBank(), random.Random(0))

    assert made.quota_pause_seconds == 1800
