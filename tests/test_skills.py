"""Skills in job ads: reading the annotated data, finding skills, scoring an answer."""

import json

import pytest

from ml import skills as S


def write_lines(path, rows):
    path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
    return path


def sentence(text, spans=()):
    return S.Sentence(text.split(), list(spans), "test")


@pytest.mark.parametrize(
    ("tags", "spans"),
    [
        (["O", "B", "I", "O"], [(1, 3)]),
        (["B", "B", "I"], [(0, 1), (1, 3)]),
        (["O", "I", "I"], [(1, 3)]),  # a span that starts with I still counts
        (["B-HARD_SKILLS", "I-HARD_SKILLS", "O"], [(0, 2)]),
        (["O", "O"], []),
        ([], []),
    ],
)
def test_reads_spans_from_bio_tags(tags, spans):
    assert S.tag_spans(tags) == spans


def test_overlapping_spans_merge_but_neighbours_stay_apart():
    assert S.merge_spans([(0, 3), (5, 6)], [(2, 4), (6, 7)]) == [(0, 4), (5, 6), (6, 7)]


def test_skillspan_joins_its_skill_and_knowledge_layers(tmp_path):
    row = {
        "tokens": ["know", "Python", "well"],
        "tags_skill": ["B", "I", "I"],
        "tags_knowledge": ["O", "B", "O"],
    }
    (found,) = S.read_skillspan(write_lines(tmp_path / "s.json", [row]))
    assert (found.tokens, found.spans, found.source) == (row["tokens"], [(0, 3)], "skillspan")


def test_green_keeps_skills_and_ignores_job_titles(tmp_path):
    row = {
        "tokens": ["Welder", "who", "can", "weld"],
        "tags_skill": ["B-OCCUPATION", "O", "O", "B-HARD_SKILLS"],
    }
    (found,) = S.read_green(write_lines(tmp_path / "g.json", [row]))
    assert (found.spans, found.source) == ([(3, 4)], "green")


def test_training_loses_its_copies_and_the_sentences_used_to_evaluate():
    train = [
        sentence("Good communication skills"),
        sentence("good communication SKILLS"),
        sentence("Knows SQL"),
        sentence("Drives a truck"),
    ]
    kept = S.drop_seen(train, [sentence("knows sql")])
    assert [s.tokens[0] for s in kept] == ["Good", "Drives"]


def test_a_perfect_answer_scores_one():
    gold = [[(0, 2), (3, 4)], []]
    scores = S.span_scores(gold, gold)
    assert scores["exact_f1"] == 1
    assert scores["overlap_f1"] == 1


def test_a_partly_right_span_counts_for_overlap_only():
    scores = S.span_scores([[(0, 4)]], [[(1, 3)]])
    assert scores["exact_f1"] == 0
    assert scores["overlap_f1"] == 1


def test_precision_and_recall_of_a_mixed_answer():
    scores = S.span_scores([[(0, 1), (2, 3), (5, 6)]], [[(0, 1), (8, 9)]])
    assert scores["exact_precision"] == pytest.approx(1 / 2)
    assert scores["exact_recall"] == pytest.approx(1 / 3)


def test_word_scores_count_the_words_inside_skills():
    scores = S.span_scores([[(0, 2)], []], [[(1, 3)], []])
    assert scores["word_precision"] == pytest.approx(1 / 2)
    assert scores["word_recall"] == pytest.approx(1 / 2)
    assert scores["word_f1"] == pytest.approx(1 / 2)


def test_marking_the_whole_sentence_fools_overlap_but_not_the_word_score():
    scores = S.span_scores([[(2, 3)]], [[(0, 10)]])
    assert scores["overlap_f1"] == 1
    assert scores["word_f1"] < 0.2


def test_reports_how_long_the_annotated_and_found_skills_are():
    scores = S.span_scores([[(0, 1), (2, 5)]], [[(0, 6)]])
    assert scores["mean_gold_length"] == 2
    assert scores["mean_found_length"] == 6


def test_finding_nothing_scores_zero_without_crashing():
    scores = S.span_scores([[(0, 1)]], [[]])
    assert scores["exact_precision"] == 0
    assert scores["exact_f1"] == 0


def test_dictionary_finds_the_longest_known_label_ignoring_case():
    dictionary = S.SkillDictionary(
        ["project management", "management", "Python (computer programming)", "SQL"]
    )
    tokens = ["Project", "Management", "with", "python", "and", "SQL", "."]
    assert dictionary.find(tokens) == [(0, 2), (3, 4), (5, 6)]


def test_dictionary_ignores_one_letter_labels():
    assert S.SkillDictionary(["R", "C"]).find(["R", "and", "C"]) == []


def test_writes_skills_between_brackets_for_a_person_to_check():
    assert S.write_brackets(["Vous", "savez", "souder", "."], [(1, 3)]) == "Vous [savez souder] ."


@pytest.mark.parametrize(
    ("tokens", "spans"),
    [
        (["Excel", "et", "Word"], [(0, 1), (2, 3)]),
        (["Conduite", "d'", "un", "chariot"], [(0, 4)]),
        (["Aucune", "compétence", "ici", "."], []),
    ],
)
def test_reads_back_what_was_written(tokens, spans):
    assert S.read_brackets(S.write_brackets(tokens, spans)) == (tokens, spans)


def test_reads_brackets_typed_by_hand_with_spaces_inside():
    assert S.read_brackets("Vous maîtrisez [ la soudure TIG ] .") == (
        ["Vous", "maîtrisez", "la", "soudure", "TIG", "."],
        [(2, 5)],
    )


@pytest.mark.parametrize("line", ["Vous [savez souder .", "Vous savez] souder", "[a [b] c]"])
def test_refuses_a_bracket_that_does_not_close_properly(line):
    with pytest.raises(ValueError, match="bracket"):
        S.read_brackets(line)


def test_turns_web_codes_back_into_characters():
    assert S.split_words("Conseil &amp; vente&#xa0;!") == ["Conseil", "&", "vente", "!"]


def test_the_uncertainty_of_a_perfect_answer_is_nil():
    gold = [[(0, 1)], [(2, 3)]]
    assert S.bootstrap_interval(gold, gold, "exact_f1") == (1.0, 1.0)


def test_the_interval_surrounds_the_score():
    gold = [[(0, 1)]] * 20
    found = [[(0, 1)]] * 10 + [[(5, 6)]] * 10  # half right: a score of 0.5
    low, high = S.bootstrap_interval(gold, found, "exact_f1")
    assert 0.2 < low < 0.5 < high < 0.8


def test_splits_french_text_into_words_and_punctuation():
    assert S.split_words("Maîtrise d'Excel, [H/F].") == [
        "Maîtrise", "d'", "Excel", ",", "(", "H", "/", "F", ")", ".",
    ]


def test_spans_become_one_tag_per_word():
    assert S.span_tags([(1, 3), (3, 4)], length=5) == ["O", "B", "I", "B", "O"]


def test_tags_and_spans_say_the_same_thing():
    spans = [(0, 2), (4, 5)]
    assert S.tag_spans(S.span_tags(spans, length=6)) == spans


def test_only_the_first_piece_of_a_word_gets_its_label():
    # [start] devel ##opment of Python [end]  ->  word of each piece, None for markers
    word_of_piece = [None, 0, 0, 1, 2, None]
    labels = S.piece_labels(word_of_piece, ["B", "O", "B"])
    ignored = S.IGNORED
    assert labels == [ignored, S.LABELS.index("B"), ignored, S.LABELS.index("O"), S.LABELS.index("B"), ignored]


def test_predictions_come_back_to_words():
    word_of_piece = [None, 0, 0, 1, 2, None]
    b, i, o = S.LABELS.index("B"), S.LABELS.index("I"), S.LABELS.index("O")
    predicted = [o, b, o, i, o, b]
    assert S.word_predictions(word_of_piece, predicted, n_words=3) == ["B", "I", "O"]


def test_words_cut_off_by_the_length_limit_count_as_outside():
    word_of_piece = [None, 0, None]
    predicted = [0, S.LABELS.index("B"), 0]
    assert S.word_predictions(word_of_piece, predicted, n_words=3) == ["B", "O", "O"]
