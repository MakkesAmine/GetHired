"""Text made to be slow: an uploaded file can hold anything, and a slow pattern would let two files
take every place of the server."""

import time

import pytest

from core.faithful import figures_of
from core.privacy import mask_contacts, mask_personal_data
from core.reading import MAX_TEXT_CHARACTERS, UnreadableDocument, read_document
from tests.conftest import Files

SIZE = 100_000
HOSTILE = {
    "one long word": "a" * SIZE,
    "dotted word": "a." * (SIZE // 2),
    "half an address": "a" * (SIZE // 2) + "@" + "a." * (SIZE // 4),
    "digits": "1" * SIZE,
}


@pytest.mark.parametrize("function", [mask_contacts, mask_personal_data, figures_of])
@pytest.mark.parametrize("name", list(HOSTILE))
def test_a_pattern_reads_a_hostile_text_in_a_moment(function, name):
    started = time.perf_counter()

    function(HOSTILE[name])

    assert time.perf_counter() - started < 1.5


def test_addresses_and_figures_are_still_found():
    assert mask_contacts("Contact: camille.exemple+cv@example.com.") == "Contact: [email]."
    assert [value for value, _ in figures_of("2000 clients, 10k lignes, 1 500 000 €")] == [2000.0, 10000.0, 1500000.0]


def test_a_file_with_far_more_text_than_a_cv_is_refused(tmp_path):
    path = tmp_path / "cv.docx"
    path.write_bytes(Files.docx(["mot " * 200] * (MAX_TEXT_CHARACTERS // 700 + 2)))

    with pytest.raises(UnreadableDocument) as refused:
        read_document(path)

    assert refused.value.reason == "too_long"


def test_a_word_longer_than_any_real_one_is_cut(tmp_path):
    path = tmp_path / "cv.docx"
    path.write_bytes(Files.docx(["Experience", "x" * 5000, "Built a tool with Python"]))

    text = read_document(path).text

    assert max(len(word) for word in text.split()) <= 200
