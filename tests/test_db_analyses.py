"""CVs, offers and matches in PostgreSQL: kept for their owner only, for a while, and refused when
wrong by the table itself. Needs the server of `docker compose up -d --wait`."""

from datetime import timedelta

import pytest
from sqlalchemy import insert, text
from sqlalchemy.exc import IntegrityError

from api.db.analyses import Analyses
from api.db.models import CvRow, MatchRow, OfferRow

DAY = timedelta(days=1)
REPORT = {"categories": [], "advice": ["Add a phone number."], "hidden": []}
OFFER_TEXT = "We need a data analyst who knows Python and SQL, three years of experience. " * 2


@pytest.fixture
def analyses(empty_engine):
    return Analyses(empty_engine)


def a_cv(analyses, owner="owner-1", retention=DAY, **changes):
    values = {"language": "en", "text": "A CV, masked.", "pages": 1, "scanned": False,
              "score": 72, "report": REPORT}
    return analyses.add_cv(owner, retention=retention, **{**values, **changes})


def an_offer(analyses, owner="owner-1", retention=DAY, text=OFFER_TEXT):
    return analyses.add_offer(owner, text=text, retention=retention)


def test_a_cv_is_kept_with_what_was_found_in_it(analyses):
    stored = a_cv(analyses)

    again = analyses.get_cv("owner-1", stored.id)

    assert again.id.version == 7
    assert (again.score, again.pages, again.scanned, again.text) == (72, 1, False, "A CV, masked.")
    assert again.report == REPORT
    assert again.expires_at > again.created_at


def test_a_word_file_has_no_page_count(analyses):
    assert analyses.get_cv("owner-1", a_cv(analyses, pages=None).id).pages is None


def test_an_offer_is_kept(analyses):
    stored = an_offer(analyses)

    assert analyses.get_offer("owner-1", stored.id).text == OFFER_TEXT


def test_a_match_is_kept_with_its_detail(analyses):
    cv, offer = a_cv(analyses), an_offer(analyses)

    stored = analyses.add_match("owner-1", cv.id, offer.id, language="en", score=61,
                                detail={"lines": []}, retention=DAY)

    again = analyses.get_match("owner-1", stored.id)
    assert (again.cv_id, again.offer_id, again.score, again.detail) == (cv.id, offer.id, 61, {"lines": []})


def test_what_belongs_to_someone_else_is_not_found_not_forbidden(analyses):
    cv, offer = a_cv(analyses), an_offer(analyses)
    match = analyses.add_match("owner-1", cv.id, offer.id, language="en", score=1, detail={}, retention=DAY)

    assert analyses.get_cv("owner-2", cv.id) is None
    assert analyses.get_offer("owner-2", offer.id) is None
    assert analyses.get_match("owner-2", match.id) is None


def test_a_cv_is_gone_after_its_time(analyses, empty_engine):
    stored = a_cv(analyses)
    with empty_engine.begin() as connection:
        connection.execute(text("UPDATE cvs SET created_at = now() - interval '2 days', "
                                "expires_at = now() - interval '1 day'"))

    assert analyses.get_cv("owner-1", stored.id) is None


def test_purging_removes_what_has_expired_and_what_hangs_on_it(analyses, empty_engine):
    old_cv, fresh_cv, offer = a_cv(analyses), a_cv(analyses), an_offer(analyses)
    analyses.add_match("owner-1", old_cv.id, offer.id, language="en", score=1, detail={}, retention=DAY)
    with empty_engine.begin() as connection:
        connection.execute(text("UPDATE cvs SET created_at = now() - interval '2 days', "
                                "expires_at = now() - interval '1 day' WHERE id = :id"), {"id": old_cv.id})

    removed = analyses.purge_expired()

    assert removed >= 1
    assert analyses.get_cv("owner-1", fresh_cv.id) is not None
    with empty_engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM matches")).scalar() == 0


def test_deleting_a_cv_deletes_its_matches(analyses, empty_engine):
    cv, offer = a_cv(analyses), an_offer(analyses)
    analyses.add_match("owner-1", cv.id, offer.id, language="en", score=1, detail={}, retention=DAY)

    with empty_engine.begin() as connection:
        connection.execute(text("DELETE FROM cvs WHERE id = :id"), {"id": cv.id})

    with empty_engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM matches")).scalar() == 0


# The tables refuse what the program would never write


def cv_row(**changes):
    row = {"owner_id": "owner-1", "language": "en", "text": "A CV.", "pages": 1, "scanned": False,
           "score": 50, "report": {}, "expires_at": text("now() + interval '1 day'")}
    return {**row, **changes}


def offer_row(**changes):
    row = {"owner_id": "owner-1", "text": OFFER_TEXT, "expires_at": text("now() + interval '1 day'")}
    return {**row, **changes}


@pytest.mark.parametrize(
    "table, build, changes",
    [
        pytest.param(CvRow, cv_row, {"score": 101}, id="cv score over 100"),
        pytest.param(CvRow, cv_row, {"score": -1}, id="cv score under 0"),
        pytest.param(CvRow, cv_row, {"language": "de"}, id="cv language"),
        pytest.param(CvRow, cv_row, {"owner_id": ""}, id="cv no owner"),
        pytest.param(CvRow, cv_row, {"owner_id": "x" * 129}, id="cv owner too long"),
        pytest.param(CvRow, cv_row, {"pages": 0}, id="cv no page"),
        pytest.param(CvRow, cv_row, {"pages": 11}, id="cv over ten pages"),
        pytest.param(CvRow, cv_row, {"expires_at": text("now() - interval '1 day'")}, id="cv expired before it exists"),
        pytest.param(OfferRow, offer_row, {"text": "too short"}, id="offer too short"),
        pytest.param(OfferRow, offer_row, {"text": "x" * 20_001}, id="offer too long"),
        pytest.param(OfferRow, offer_row, {"owner_id": " "}, id="offer blank owner"),
    ],
)
def test_a_bad_row_is_refused_by_the_table_itself(empty_engine, table, build, changes):
    with pytest.raises(IntegrityError), empty_engine.begin() as connection:
        connection.execute(insert(table.__table__).values(**build(**changes)))


def test_a_match_cannot_join_the_cv_of_one_person_to_the_offer_of_another(analyses, empty_engine):
    cv, offer = a_cv(analyses, owner="owner-1"), an_offer(analyses, owner="owner-2")

    with pytest.raises(IntegrityError), empty_engine.begin() as connection:
        connection.execute(insert(MatchRow.__table__).values(
            owner_id="owner-1", cv_id=cv.id, offer_id=offer.id, language="en", score=10,
            detail={}, expires_at=text("now() + interval '1 day'")))
