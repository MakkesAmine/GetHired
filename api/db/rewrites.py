"""The proposals made for the weak lines of a CV, one set per CV, gone when the CV goes.

Each line keeps what the person decided: accepted (perhaps in their own words) or rejected.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Engine

from api.db.models import CvRow, RewriteRow

TABLE, CVS = RewriteRow.__table__, CvRow.__table__


@dataclass(frozen=True)
class StoredRewrite:
    id: uuid.UUID
    cv_id: uuid.UUID
    model: str
    lines: list[dict]
    created_at: datetime


class LineNotFound(LookupError):
    pass


class NothingToAccept(ValueError):
    pass


_COLUMNS = [TABLE.c[name] for name in StoredRewrite.__dataclass_fields__]


class Rewrites:
    def __init__(self, engine: Engine):
        self.engine = engine

    def _found(self, *conditions):
        """Of the owner, and only while the CV is still served."""
        return (select(*_COLUMNS).join(CVS, CVS.c.id == TABLE.c.cv_id)
                .where(CVS.c.expires_at > func.now(), *conditions))

    def _one(self, query) -> StoredRewrite | None:
        with self.engine.connect() as connection:
            row = connection.execute(query).mappings().first()
        return StoredRewrite(**row) if row else None

    def for_cv(self, owner_id: str, cv_id: uuid.UUID) -> StoredRewrite | None:
        return self._one(self._found(TABLE.c.owner_id == owner_id, TABLE.c.cv_id == cv_id))

    def save(self, owner_id: str, cv_id: uuid.UUID, model: str, lines: list[dict]) -> StoredRewrite:
        query = insert(TABLE).values(owner_id=owner_id, cv_id=cv_id, model=model, lines=lines)
        query = query.on_conflict_do_update(
            index_elements=[TABLE.c.cv_id], set_={"model": model, "lines": lines, "updated_at": func.now()}
        ).returning(*_COLUMNS)
        with self.engine.begin() as connection:
            return StoredRewrite(**connection.execute(query).mappings().one())

    def choose(self, owner_id: str, identifier: uuid.UUID, index: int,
               choice: str | None, text: str | None) -> StoredRewrite | None:
        with self.engine.begin() as connection:
            row = connection.execute(
                self._found(TABLE.c.owner_id == owner_id, TABLE.c.id == identifier).with_for_update(of=TABLE)
            ).mappings().first()
            if row is None:
                return None
            lines = list(row["lines"])
            if not 0 <= index < len(lines):
                raise LineNotFound
            if choice == "accepted" and not (text or lines[index]["suggestion"]):
                raise NothingToAccept
            lines[index] = {**lines[index], "choice": choice, "text": text}
            connection.execute(update(TABLE).where(TABLE.c.id == identifier)
                               .values(lines=lines, updated_at=func.now()))
        return StoredRewrite(**{**row, "lines": lines})

    def delete(self, owner_id: str, identifier: uuid.UUID) -> bool:
        query = delete(TABLE).where(TABLE.c.owner_id == owner_id, TABLE.c.id == identifier)
        with self.engine.begin() as connection:
            return connection.execute(query).rowcount > 0

    def of_owner(self, owner_id: str) -> list[dict]:
        query = self._found(TABLE.c.owner_id == owner_id).order_by(TABLE.c.created_at, TABLE.c.id)
        with self.engine.connect() as connection:
            return [dict(row) for row in connection.execute(query).mappings()]
