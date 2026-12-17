"""The contact details of an account, kept until the person removes them."""

from dataclasses import asdict, dataclass, field

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Engine

from api.db.models import ProfileRow

TABLE = ProfileRow.__table__


@dataclass(frozen=True)
class Profile:
    full_name: str = ""
    email: str = ""
    phone: str = ""
    city: str = ""
    links: list[str] = field(default_factory=list)


class Profiles:
    def __init__(self, engine: Engine):
        self.engine = engine

    def get(self, owner_id: str) -> Profile:
        """What this owner saved; blanks when nothing was saved."""
        query = select(*(TABLE.c[name] for name in Profile.__dataclass_fields__)).where(TABLE.c.owner_id == owner_id)
        with self.engine.connect() as connection:
            row = connection.execute(query).mappings().first()
        return Profile(**row) if row else Profile()

    def save(self, owner_id: str, profile: Profile) -> Profile:
        """Saves what was written; a profile emptied of everything is removed, not kept as a blank line."""
        if profile == Profile():
            self.erase(owner_id)
            return profile
        values = asdict(profile)
        query = insert(TABLE).values(owner_id=owner_id, **values)
        query = query.on_conflict_do_update(index_elements=[TABLE.c.owner_id], set_={**values, "updated_at": func.now()})
        with self.engine.begin() as connection:
            connection.execute(query)
        return profile

    def count(self, owner_id: str) -> int:
        with self.engine.connect() as connection:
            return connection.execute(select(func.count()).where(TABLE.c.owner_id == owner_id)).scalar_one()

    def erase(self, owner_id: str) -> int:
        with self.engine.begin() as connection:
            return connection.execute(delete(TABLE).where(TABLE.c.owner_id == owner_id)).rowcount
