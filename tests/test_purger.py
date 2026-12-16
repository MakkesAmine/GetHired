"""What has expired is not only hidden: it is deleted, by itself, again and again."""

import time
from datetime import timedelta

import pytest
from sqlalchemy import text

from api.db.analyses import Analyses
from api.purger import Purger

DAY = timedelta(days=1)


@pytest.fixture
def analyses(empty_engine):
    return Analyses(empty_engine)


def a_cv(analyses, owner="owner-1"):
    return analyses.add_cv(owner, retention=DAY, language="en", text="A CV.", pages=1,
                           scanned=False, score=70, report={})


def expire(engine, table):
    with engine.begin() as connection:
        connection.execute(text(f"UPDATE {table} SET created_at = now() - interval '2 days', "
                                "expires_at = now() - interval '1 day'"))


def count(engine, table):
    with engine.connect() as connection:
        return connection.execute(text(f"SELECT count(*) FROM {table}")).scalar()


def test_one_pass_removes_what_has_expired_and_keeps_the_rest(analyses, empty_engine):
    old, fresh = a_cv(analyses), a_cv(analyses, owner="owner-2")
    with empty_engine.begin() as connection:
        connection.execute(text("UPDATE cvs SET created_at = now() - interval '2 days', "
                                "expires_at = now() - interval '1 day' WHERE id = :id"), {"id": old.id})

    removed = Purger(analyses, interval_seconds=3600).purge_once()

    assert removed == 1 and count(empty_engine, "cvs") == 1
    assert analyses.get_cv("owner-2", fresh.id) is not None


def test_the_deletion_is_complete_for_every_table(analyses, empty_engine):
    cv = a_cv(analyses)
    offer = analyses.add_offer("owner-1", retention=DAY, text="We need a data analyst. " * 5)
    analyses.add_match("owner-1", cv.id, offer.id, retention=DAY, language="en", score=1, detail={})
    for table in ("matches", "offers", "cvs"):
        expire(empty_engine, table)

    Purger(analyses, interval_seconds=3600).purge_once()

    assert [count(empty_engine, t) for t in ("cvs", "offers", "matches")] == [0, 0, 0]


def test_a_pass_with_nothing_to_remove_removes_nothing(analyses):
    a_cv(analyses)

    assert Purger(analyses, interval_seconds=3600).purge_once() == 0


def test_in_the_background_it_purges_at_the_start_and_then_at_each_turn(analyses, empty_engine):
    before = a_cv(analyses)
    expire(empty_engine, "cvs")
    purger = Purger(analyses, interval_seconds=0.1)
    purger.start()
    try:
        for _ in range(40):  # at the start
            if count(empty_engine, "cvs") == 0:
                break
            time.sleep(0.05)
        assert count(empty_engine, "cvs") == 0
        later = a_cv(analyses, owner="owner-2")  # something that expires while it runs
        with empty_engine.begin() as connection:
            connection.execute(text("UPDATE cvs SET created_at = now() - interval '2 days', "
                                    "expires_at = now() - interval '1 day' WHERE id = :id"), {"id": later.id})
        for _ in range(40):  # at a later turn
            if count(empty_engine, "cvs") == 0:
                break
            time.sleep(0.05)
    finally:
        purger.stop()

    assert count(empty_engine, "cvs") == 0 and before.id != later.id


def test_a_failure_of_the_database_does_not_stop_it(analyses, empty_engine):
    calls = []

    class Flaky:
        def purge_expired(self):
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("the database is down")
            return 0

    purger = Purger(Flaky(), interval_seconds=0.05)
    purger.start()
    try:
        for _ in range(60):
            if len(calls) >= 3:
                break
            time.sleep(0.05)
    finally:
        purger.stop()

    assert len(calls) >= 3
