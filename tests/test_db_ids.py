"""Identifiers that can be shown to people: time-ordered UUIDs (version 7)."""

import uuid

from api.db.ids import uuid7


def test_an_id_is_a_version_7_uuid_of_the_standard_variant():
    identifier = uuid7()

    assert identifier.version == 7
    assert identifier.variant == uuid.RFC_4122


def test_an_id_carries_the_time_it_was_made_in_milliseconds():
    identifier = uuid7(milliseconds=1_800_000_000_123)

    assert identifier.int >> 80 == 1_800_000_000_123


def test_ids_made_later_sort_after_ids_made_earlier():
    ids = [uuid7(milliseconds=1_800_000_000_000 + step) for step in (5, 1, 3, 2, 4)]

    assert [i.int >> 80 for i in sorted(ids)] == [
        1_800_000_000_001,
        1_800_000_000_002,
        1_800_000_000_003,
        1_800_000_000_004,
        1_800_000_000_005,
    ]


def test_two_ids_of_the_same_millisecond_are_not_the_same():
    assert len({uuid7(milliseconds=1_800_000_000_000) for _ in range(1000)}) == 1000
