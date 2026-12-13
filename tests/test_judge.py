"""The closed question put to a language model, with a stand-in for the model."""

import pytest

from core.judge import ConcreteResultJudge


def test_asks_once_and_remembers_the_answers():
    prompts = []

    def complete(prompt):
        prompts.append(prompt)
        return '{"answers": [true, false]}'

    judge = ConcreteResultJudge(complete)

    assert judge(["Cut costs by 10%", "Various tasks"]) == [True, False]
    assert judge(["Various tasks", "Cut costs by 10%"]) == [False, True]
    assert len(prompts) == 1


def test_only_asks_about_lines_it_has_not_seen():
    prompts = []

    def complete(prompt):
        prompts.append(prompt)
        return '{"answers": [true]}'

    judge = ConcreteResultJudge(complete)
    judge(["first line"])
    judge(["first line", "second line"])

    assert "second line" in prompts[1]
    assert "first line" not in prompts[1]


def test_reads_an_answer_wrapped_in_other_text():
    judge = ConcreteResultJudge(lambda prompt: 'Here:\n```json\n{"answers": [true]}\n```')

    assert judge(["line"]) == [True]


@pytest.mark.parametrize(
    "reply",
    ["I cannot answer", '{"answers": [true]}', '{"answers": "yes"}', '{"answers": [1, 0]}', "{"],
)
def test_gives_no_answer_rather_than_a_wrong_one(reply):
    assert ConcreteResultJudge(lambda prompt: reply)(["one", "two"]) is None


def test_a_model_that_cannot_be_reached_gives_no_answer():
    def unreachable(prompt):
        raise ConnectionError("no network")

    assert ConcreteResultJudge(unreachable)(["one"]) is None


def test_remembers_from_one_run_to_the_next(tmp_path):
    cache = tmp_path / "judge.json"
    first = ConcreteResultJudge(lambda prompt: '{"answers": [true]}', cache)
    assert first(["Cut costs by 10%"]) == [True]

    def not_again(prompt):
        raise AssertionError("this line was already judged")

    assert ConcreteResultJudge(not_again, cache)(["Cut costs by 10%"]) == [True]
    assert "costs" not in cache.read_text(encoding="utf-8")  # fingerprints only, no CV text


def test_asks_again_when_the_model_changes(tmp_path):
    cache = tmp_path / "judge.json"

    def model(name, answer):
        def complete(prompt):
            return f'{{"answers": [{answer}]}}'

        complete.model = name
        return complete

    assert ConcreteResultJudge(model("one", "true"), cache)(["line"]) == [True]
    assert ConcreteResultJudge(model("two", "false"), cache)(["line"]) == [False]


def test_keeps_the_reason_of_a_failure():
    def unreachable(prompt):
        raise ConnectionError("no network")

    judge = ConcreteResultJudge(unreachable)

    assert judge(["one"]) is None
    assert "no network" in judge.error
