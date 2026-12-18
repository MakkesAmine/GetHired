"""The two local models run with ONNX Runtime: the rules around them, and (when the exported files
exist) the models themselves."""

import numpy as np
import pytest

from core import runtime

EXPORTED = (runtime.MODELS / "onnx" / "manifest.json").exists()
needs_models = pytest.mark.skipif(not EXPORTED, reason="run training/export_onnx.py first")


# ---- the memory used while computing grows with batch size x length ----


def test_a_batch_holds_at_most_the_budget_of_word_pieces_once_padded():
    lengths = {"a": 2, "b": 2, "c": 3, "d": 5, "e": 5, "f": 9}  # ascending, as they are given

    groups = list(runtime.batches(list(lengths), lengths.get, budget=10))

    assert groups == [["a", "b", "c"], ["d", "e"], ["f"]]
    for group in groups:
        assert len(group) * max(lengths[i] for i in group) <= 10 or len(group) == 1


def test_an_item_longer_than_the_budget_is_still_computed_alone():
    assert list(runtime.batches(["x"], {"x": 500}.get, budget=10)) == [["x"]]


def test_a_batch_never_holds_more_items_than_asked_and_none_is_lost():
    groups = list(runtime.batches(list(range(10)), lambda i: 1, budget=1000, most=4))

    assert [len(group) for group in groups] == [4, 4, 2]
    assert [i for group in groups for i in group] == list(range(10))


def test_nothing_to_compute_makes_no_batch():
    assert list(runtime.batches([], lambda i: 1, budget=10)) == []


# ---- the ids of the embedder's vocabulary ----


def test_sentencepiece_ids_are_shifted_into_the_xlm_roberta_vocabulary():
    # <s> = 0, </s> = 2, unknown = 3, every other piece one place further than SentencePiece says.
    assert runtime.xlmr_ids([5, 0, 7]) == [0, 6, 3, 8, 2]


def test_a_long_text_is_cut_but_keeps_its_end_marker():
    ids = runtime.xlmr_ids(list(range(1, 100)), limit=10)

    assert len(ids) == 10
    assert ids[0] == 0
    assert ids[-1] == 2


def test_padding_gives_a_mask_that_hides_it():
    ids, mask = runtime.pad([[7, 8, 9], [4]])

    assert ids.tolist() == [[7, 8, 9], [4, 0, 0]]
    assert mask.tolist() == [[1, 1, 1], [1, 0, 0]]


def test_releasing_memory_never_fails():
    runtime.release_memory()  # a no-op where the system cannot do it


# ---- the models are files made by training/export_onnx.py ----


def test_without_the_exported_files_the_error_says_how_to_make_them(tmp_path):
    with pytest.raises(FileNotFoundError, match="export_onnx"):
        runtime.load_finder(models=tmp_path)


@needs_models
def test_the_tagger_finds_the_skills_of_a_sentence():
    tagger = runtime.Tagger()

    spans = tagger([["Built", "REST", "APIs", "with", "FastAPI", "and", "PostgreSQL"], []])

    assert spans[0] == [(0, 3), (4, 5), (6, 7)]
    assert spans[1] == []


@needs_models
def test_the_result_does_not_depend_on_how_sentences_are_batched():
    tagger = runtime.Tagger()
    sentences = [["Python"], ["experience", "with", "Docker", "and", "Kubernetes", "required"]] * 5

    together = tagger(sentences)
    one_by_one = [tagger([s])[0] for s in sentences]

    assert together == one_by_one


@needs_models
def test_the_embedder_gives_unit_vectors_where_close_meanings_are_close():
    embedder = runtime.Embedder()

    vectors = embedder.queries(["gestion de projet", "project management", "cooking pasta"])

    assert vectors.shape == (3, 384)
    assert np.allclose(np.linalg.norm(vectors, axis=1), 1.0, atol=1e-4)
    assert vectors[0] @ vectors[1] > 0.6 > vectors[0] @ vectors[2] + 0.4


@needs_models
def test_texts_of_every_length_in_one_call_give_the_same_vectors_as_alone():
    embedder = runtime.Embedder()
    texts = ["Python", "a " * 300, "gestion de projet agile", ""]

    together = embedder.passages(texts)
    alone = np.vstack([embedder.passages([t]) for t in texts])

    assert np.allclose(together, alone, atol=1e-4)
