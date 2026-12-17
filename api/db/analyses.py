"""What people upload, kept for its owner for a while: CVs, offers, and the matches between them.

Every read names the owner and leaves out what has expired: an address that is not yours, or no
longer there, finds nothing, and cannot tell the two apart.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.engine import Engine

from api.db.models import CvRow, MatchRow, OfferRow, QuizRow


@dataclass(frozen=True)
class StoredCv:
    id: uuid.UUID
    language: str
    text: str
    pages: int | None
    scanned: bool
    score: int
    report: dict
    created_at: datetime
    expires_at: datetime


@dataclass(frozen=True)
class StoredOffer:
    id: uuid.UUID
    text: str
    created_at: datetime
    expires_at: datetime


@dataclass(frozen=True)
class StoredMatch:
    id: uuid.UUID
    cv_id: uuid.UUID
    offer_id: uuid.UUID
    language: str
    score: int
    detail: dict
    created_at: datetime
    expires_at: datetime


class Analyses:
    def __init__(self, engine: Engine):
        self.engine = engine

    def _add(self, row, stored, owner_id: str, retention: timedelta, **values):
        table = row.__table__
        query = (
            insert(table)
            .values(owner_id=owner_id, expires_at=func.now() + retention, **values)
            .returning(*(table.c[name] for name in stored.__dataclass_fields__))
        )
        with self.engine.begin() as connection:
            return stored(**connection.execute(query).mappings().one())

    def _get(self, row, stored, owner_id: str, identifier: uuid.UUID):
        table = row.__table__
        query = select(*(table.c[name] for name in stored.__dataclass_fields__)).where(
            table.c.id == identifier, table.c.owner_id == owner_id, table.c.expires_at > func.now()
        )
        with self.engine.connect() as connection:
            found = connection.execute(query).mappings().first()
        return stored(**found) if found else None

    def add_cv(self, owner_id: str, *, retention: timedelta, **values) -> StoredCv:
        return self._add(CvRow, StoredCv, owner_id, retention, **values)

    def get_cv(self, owner_id: str, identifier: uuid.UUID) -> StoredCv | None:
        return self._get(CvRow, StoredCv, owner_id, identifier)

    def add_offer(self, owner_id: str, *, retention: timedelta, **values) -> StoredOffer:
        return self._add(OfferRow, StoredOffer, owner_id, retention, **values)

    def get_offer(self, owner_id: str, identifier: uuid.UUID) -> StoredOffer | None:
        return self._get(OfferRow, StoredOffer, owner_id, identifier)

    def add_match(self, owner_id: str, cv_id, offer_id, *, retention: timedelta, **values) -> StoredMatch:
        return self._add(MatchRow, StoredMatch, owner_id, retention, cv_id=cv_id, offer_id=offer_id, **values)

    def get_match(self, owner_id: str, identifier: uuid.UUID) -> StoredMatch | None:
        return self._get(MatchRow, StoredMatch, owner_id, identifier)

    def summary(self, owner_id: str) -> tuple[dict[str, int], datetime | None]:
        """What is kept for this owner: how many of each, and when the first of it goes."""
        counts, first = {}, None
        with self.engine.connect() as connection:
            for name, row in (("cvs", CvRow), ("offers", OfferRow), ("matches", MatchRow), ("quizzes", QuizRow)):
                table = row.__table__
                found, soonest = connection.execute(
                    select(func.count(), func.min(table.c.expires_at)).where(
                        table.c.owner_id == owner_id, table.c.expires_at > func.now()
                    )
                ).one()
                counts[name] = found
                if soonest is not None and (first is None or soonest < first):
                    first = soonest
        return counts, first

    def everything(self, owner_id: str) -> dict[str, list[dict]]:
        """Every CV, offer and comparison of this owner that has not expired, for the download of their data."""
        found = {}
        with self.engine.connect() as connection:
            for name, row in (("cvs", CvRow), ("offers", OfferRow), ("matches", MatchRow)):
                table = row.__table__
                query = (select(table).where(table.c.owner_id == owner_id, table.c.expires_at > func.now())
                         .order_by(table.c.created_at, table.c.id))
                found[name] = [dict(item) for item in connection.execute(query).mappings()]
        return found

    def erase(self, owner_id: str) -> dict[str, int]:
        """Deletes everything kept for this owner, expired or not, and says how much of each.

        The CVs and the offers are deleted; the comparisons, the quizzes and their questions go
        with them (the tables are linked so). One transaction: all of it, or nothing."""
        counts = {}
        with self.engine.begin() as connection:
            for name, row in (("cvs", CvRow), ("offers", OfferRow), ("matches", MatchRow), ("quizzes", QuizRow)):
                counts[name] = connection.execute(
                    select(func.count()).where(row.__table__.c.owner_id == owner_id)
                ).scalar()
            for row in (CvRow, OfferRow):
                connection.execute(delete(row.__table__).where(row.__table__.c.owner_id == owner_id))
        return counts

    def adopt(self, guest_id: str, owner_id: str, retention: timedelta) -> dict[str, int]:
        """What a guest sent becomes the account's, kept as long as an account is kept.

        What has expired is deleted first, as the purge would soon do: then everything that is left
        belongs together, and it moves in one statement (the tables point at each other by owner,
        and are only checked when the statement is over). One transaction: all of it, or nothing."""
        counts = {"cvs": 0, "offers": 0, "matches": 0, "quizzes": 0}
        if guest_id == owner_id:
            return counts
        moves = []
        for row in (CvRow, OfferRow, MatchRow, QuizRow):
            table = row.__table__
            moves.append(
                update(table)
                .where(table.c.owner_id == guest_id)
                .values(owner_id=owner_id,
                        expires_at=func.greatest(table.c.expires_at, table.c.created_at + retention))
                .returning(table.c.id)
                .cte(f"moved_{table.name}")
            )
        query = select(*(select(func.count()).select_from(move).scalar_subquery() for move in moves))
        with self.engine.begin() as connection:
            for row in (CvRow, OfferRow):
                table = row.__table__
                connection.execute(delete(table).where(table.c.owner_id == guest_id,
                                                       table.c.expires_at <= func.now()))
            found = connection.execute(query).one()
        return dict(zip(counts, found, strict=True))

    def purge_expired(self) -> int:
        """Deletes what has expired, and the matches that hang on it. Returns how many rows went."""
        removed = 0
        with self.engine.begin() as connection:
            for row in (QuizRow, MatchRow, CvRow, OfferRow):
                table = row.__table__
                removed += connection.execute(delete(table).where(table.c.expires_at <= func.now())).rowcount
        return removed
