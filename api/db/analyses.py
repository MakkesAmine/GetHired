"""What people upload, kept for its owner for a while: CVs, offers, and the matches between them.

Every read names the owner and leaves out what has expired: an address that is not yours, or no
longer there, finds nothing, and cannot tell the two apart.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, func, insert, select
from sqlalchemy.engine import Engine

from api.db.models import CvRow, MatchRow, OfferRow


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

    def purge_expired(self) -> int:
        """Deletes what has expired, and the matches that hang on it. Returns how many rows went."""
        removed = 0
        with self.engine.begin() as connection:
            for row in (MatchRow, CvRow, OfferRow):
                table = row.__table__
                removed += connection.execute(delete(table).where(table.c.expires_at <= func.now())).rowcount
        return removed
