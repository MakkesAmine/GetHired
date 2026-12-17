"""The cover letters of an account, kept until the person removes them."""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.engine import Engine

from api.db.models import LetterRow

TABLE = LetterRow.__table__


@dataclass(frozen=True)
class StoredLetter:
    id: uuid.UUID
    company: str
    title: str
    language: str
    tone: str
    body: str
    checks: list[dict]
    removed: int
    model: str
    created_at: datetime
    updated_at: datetime


_COLUMNS = [TABLE.c[name] for name in StoredLetter.__dataclass_fields__]


class TooManyLetters(RuntimeError):
    pass


class Letters:
    def __init__(self, engine: Engine, cap: int = 100):
        self.engine, self.cap = engine, cap

    def room_for(self, owner_id: str) -> None:
        """Raises before anything costly is done when the owner already keeps the most allowed."""
        if self.count(owner_id) >= self.cap:
            raise TooManyLetters

    def create(self, owner_id: str, **values) -> StoredLetter:
        with self.engine.begin() as connection:
            connection.execute(select(func.pg_advisory_xact_lock(func.hashtext(owner_id))))
            count = select(func.count()).where(TABLE.c.owner_id == owner_id)
            if connection.execute(count).scalar_one() >= self.cap:
                raise TooManyLetters
            query = insert(TABLE).values(owner_id=owner_id, **values).returning(*_COLUMNS)
            return StoredLetter(**connection.execute(query).mappings().one())

    def all_of(self, owner_id: str) -> list[StoredLetter]:
        query = select(*_COLUMNS).where(TABLE.c.owner_id == owner_id).order_by(TABLE.c.updated_at.desc())
        with self.engine.connect() as connection:
            return [StoredLetter(**row) for row in connection.execute(query).mappings()]

    def get(self, owner_id: str, identifier: uuid.UUID) -> StoredLetter | None:
        query = select(*_COLUMNS).where(TABLE.c.owner_id == owner_id, TABLE.c.id == identifier)
        with self.engine.connect() as connection:
            row = connection.execute(query).mappings().first()
        return StoredLetter(**row) if row else None

    def change(self, owner_id: str, identifier: uuid.UUID, changes: dict) -> StoredLetter | None:
        if not changes:
            return self.get(owner_id, identifier)
        query = (update(TABLE).where(TABLE.c.owner_id == owner_id, TABLE.c.id == identifier)
                 .values(**changes, updated_at=func.now()).returning(*_COLUMNS))
        with self.engine.begin() as connection:
            row = connection.execute(query).mappings().first()
        return StoredLetter(**row) if row else None

    def delete(self, owner_id: str, identifier: uuid.UUID) -> bool:
        query = delete(TABLE).where(TABLE.c.owner_id == owner_id, TABLE.c.id == identifier)
        with self.engine.begin() as connection:
            return connection.execute(query).rowcount > 0

    def everything(self, owner_id: str) -> list[dict]:
        query = select(TABLE).where(TABLE.c.owner_id == owner_id).order_by(TABLE.c.created_at, TABLE.c.id)
        with self.engine.connect() as connection:
            return [dict(row) for row in connection.execute(query).mappings()]

    def count(self, owner_id: str) -> int:
        with self.engine.connect() as connection:
            return connection.execute(select(func.count()).where(TABLE.c.owner_id == owner_id)).scalar_one()

    def erase(self, owner_id: str) -> int:
        with self.engine.begin() as connection:
            return connection.execute(delete(TABLE).where(TABLE.c.owner_id == owner_id)).rowcount
