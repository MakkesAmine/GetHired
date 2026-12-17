"""The CVs written in the app, kept until the person removes them.

A save names the version it was made from: two tabs on the same CV cannot silently overwrite each
other.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.engine import Engine

from api.db.models import ResumeRow

TABLE = ResumeRow.__table__


@dataclass(frozen=True)
class StoredResume:
    id: uuid.UUID
    name: str
    language: str
    country: str
    data: dict
    version: int
    created_at: datetime
    updated_at: datetime


_COLUMNS = [TABLE.c[name] for name in StoredResume.__dataclass_fields__]


class TooManyResumes(RuntimeError):
    pass


class VersionConflict(RuntimeError):
    pass


class Resumes:
    def __init__(self, engine: Engine, cap: int = 20):
        self.engine, self.cap = engine, cap

    def create(self, owner_id: str, **values) -> StoredResume:
        with self.engine.begin() as connection:
            connection.execute(select(func.pg_advisory_xact_lock(func.hashtext(owner_id))))
            count = select(func.count()).where(TABLE.c.owner_id == owner_id)
            if connection.execute(count).scalar_one() >= self.cap:
                raise TooManyResumes
            query = insert(TABLE).values(owner_id=owner_id, version=1, **values).returning(*_COLUMNS)
            return StoredResume(**connection.execute(query).mappings().one())

    def all_of(self, owner_id: str) -> list[StoredResume]:
        query = select(*_COLUMNS).where(TABLE.c.owner_id == owner_id).order_by(TABLE.c.updated_at.desc())
        with self.engine.connect() as connection:
            return [StoredResume(**row) for row in connection.execute(query).mappings()]

    def get(self, owner_id: str, identifier: uuid.UUID) -> StoredResume | None:
        query = select(*_COLUMNS).where(TABLE.c.owner_id == owner_id, TABLE.c.id == identifier)
        with self.engine.connect() as connection:
            row = connection.execute(query).mappings().first()
        return StoredResume(**row) if row else None

    def save(self, owner_id: str, identifier: uuid.UUID, version: int, **values) -> StoredResume | None:
        """None when there is no such CV; raises `VersionConflict` when it changed meanwhile."""
        query = (update(TABLE)
                 .where(TABLE.c.owner_id == owner_id, TABLE.c.id == identifier, TABLE.c.version == version)
                 .values(**values, version=version + 1, updated_at=func.now()).returning(*_COLUMNS))
        with self.engine.begin() as connection:
            row = connection.execute(query).mappings().first()
        if row:
            return StoredResume(**row)
        if self.get(owner_id, identifier):
            raise VersionConflict
        return None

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
