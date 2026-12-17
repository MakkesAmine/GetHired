"""How much of the free quota of the writing model is spent, per day.

The quota is shared by all visitors and counted in calls, so it is held here, in the database: it
survives a restart. A call is reserved before it is made, by a single statement that only counts it
when it is under the cap, so two requests at once cannot both take the last place.

Two tables: what each person asked for (erased with their account) and the total of calls per model
(about nobody). Old days are purged.
"""

from datetime import date, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Engine

from api.db.models import UsageDayRow, UsageRow

PERSON, TOTAL = UsageRow.__table__, UsageDayRow.__table__
KEPT_DAYS = 7


def _count_one(connection, table, key: dict, counter: str, cap: int) -> bool:
    if cap < 1:
        return False
    column = table.c[counter]
    query = insert(table).values(**key, **{counter: 1})
    query = query.on_conflict_do_update(
        index_elements=[table.c[name] for name in key], set_={counter: column + 1}, where=column < cap
    ).returning(column)
    return connection.execute(query).first() is not None


class Usage:
    def __init__(self, engine: Engine):
        self.engine = engine

    def reserve(self, owner_id: str, feature: str, model: str, day: date,
                *, per_person: int, per_day: int) -> str | None:
        """Counts one document for the person and one call for the service. None when counted, else
        which cap refused: "person" or "day". Refused, nothing is counted."""
        with self.engine.connect() as connection, connection.begin() as transaction:
            if not _count_one(connection, PERSON, {"day": day, "owner_id": owner_id, "feature": feature},
                              "uses", per_person):
                transaction.rollback()
                return "person"
            if not _count_one(connection, TOTAL, {"day": day, "model": model}, "requests", per_day):
                transaction.rollback()
                return "day"
        return None

    def reserve_call(self, model: str, day: date, per_day: int) -> bool:
        """One more call for the service (a repair), when the day has room for it."""
        with self.engine.begin() as connection:
            return _count_one(connection, TOTAL, {"day": day, "model": model}, "requests", per_day)

    def refund(self, owner_id: str, feature: str, day: date) -> None:
        """The person got nothing: their place is given back. The call stays counted, it was made."""
        query = update(PERSON).where(
            PERSON.c.owner_id == owner_id, PERSON.c.feature == feature, PERSON.c.day == day, PERSON.c.uses > 0
        ).values(uses=PERSON.c.uses - 1)
        with self.engine.begin() as connection:
            connection.execute(query)
            connection.execute(delete(PERSON).where(PERSON.c.owner_id == owner_id, PERSON.c.uses == 0))

    def requests_today(self, model: str, day: date) -> int:
        query = select(TOTAL.c.requests).where(TOTAL.c.day == day, TOTAL.c.model == model)
        with self.engine.connect() as connection:
            return connection.execute(query).scalar() or 0

    def of_owner(self, owner_id: str) -> list[dict]:
        query = (select(PERSON.c.day, PERSON.c.feature, PERSON.c.uses)
                 .where(PERSON.c.owner_id == owner_id).order_by(PERSON.c.day, PERSON.c.feature))
        with self.engine.connect() as connection:
            return [dict(row) for row in connection.execute(query).mappings()]

    def erase(self, owner_id: str) -> int:
        with self.engine.begin() as connection:
            return connection.execute(delete(PERSON).where(PERSON.c.owner_id == owner_id)).rowcount

    def purge(self, today: date) -> int:
        oldest = today - timedelta(days=KEPT_DAYS)
        with self.engine.begin() as connection:
            return sum(connection.execute(delete(table).where(table.c.day < oldest)).rowcount
                       for table in (PERSON, TOTAL))
