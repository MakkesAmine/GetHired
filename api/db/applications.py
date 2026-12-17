"""The applications an account follows. Every query names the owner: an application that is not yours
finds nothing, like one that does not exist."""

import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.engine import Connection, Engine

from api.db.models import (
    APPLICATION_STATUSES,
    ApplicationEventRow,
    ApplicationRow,
    MatchRow,
    OfferRow,
)

APPS = ApplicationRow.__table__
EVENTS = ApplicationEventRow.__table__
MATCHES = MatchRow.__table__
OFFERS = OfferRow.__table__

CLOSED = ("rejected", "abandoned")
# Reaching one of these says an application was sent (a refusal answers something that was sent).
APPLIED = ("sent", "followed_up", "interview", "offer", "rejected")
WEEKS = 12


class TooMany(Exception):
    pass


class NoSuchMatch(Exception):
    pass


class Applications:
    def __init__(self, engine: Engine, cap: int = 500):
        self.engine, self.cap = engine, cap

    def create(self, owner_id: str, values: dict, *, now: datetime) -> uuid.UUID:
        with self.engine.begin() as connection:
            # One creation at a time per owner: two requests cannot both pass under the cap.
            connection.execute(select(func.pg_advisory_xact_lock(func.hashtext(owner_id))))
            held = connection.execute(select(func.count()).where(APPS.c.owner_id == owner_id)).scalar_one()
            if held >= self.cap:
                raise TooMany
            values = dict(values)
            if values.get("match_id") is not None:
                self._copy_from_match(connection, owner_id, values)
            if values.get("status") == "sent" and values.get("applied_on") is None:
                values["applied_on"] = now.date()
            identifier = connection.execute(
                insert(APPS).values(owner_id=owner_id, created_at=now, updated_at=now, **values).returning(APPS.c.id)
            ).scalar_one()
            connection.execute(insert(EVENTS).values(application_id=identifier, from_status=None,
                                                     to_status=values.get("status", "to_apply"), at=now))
        return identifier

    def _copy_from_match(self, connection: Connection, owner_id: str, values: dict) -> None:
        query = (select(MATCHES.c.score, OFFERS.c.text)
                 .join(OFFERS, OFFERS.c.id == MATCHES.c.offer_id)
                 .where(MATCHES.c.id == values["match_id"], MATCHES.c.owner_id == owner_id,
                        MATCHES.c.expires_at > func.now()))
        found = connection.execute(query).first()
        if found is None:
            raise NoSuchMatch
        values["match_score"] = found.score
        if not values.get("offer_text"):
            values["offer_text"] = found.text

    def _rows(self, connection: Connection, owner_id: str, identifier: uuid.UUID | None = None) -> list[dict]:
        live = (MATCHES.c.id == APPS.c.match_id) & (MATCHES.c.owner_id == APPS.c.owner_id) & (
            MATCHES.c.expires_at > func.now())
        query = (select(APPS, MATCHES.c.cv_id.label("match_cv_id"), MATCHES.c.id.label("live_match_id"))
                 .select_from(APPS.outerjoin(MATCHES, live))
                 .where(APPS.c.owner_id == owner_id)
                 .order_by(APPS.c.updated_at.desc(), APPS.c.id.desc()))
        if identifier is not None:
            query = query.where(APPS.c.id == identifier)
        rows = []
        for row in connection.execute(query).mappings():
            item = {key: value for key, value in row.items() if key not in ("owner_id", "match_cv_id", "live_match_id")}
            link = row["live_match_id"]
            item["match"] = {"id": link, "cv_id": row["match_cv_id"]} if link else None
            del item["match_id"]
            rows.append(item)
        return rows

    def _events(self, connection: Connection, owner_id: str) -> dict[uuid.UUID, list[dict]]:
        query = (select(EVENTS.c.application_id, EVENTS.c.from_status, EVENTS.c.to_status, EVENTS.c.at)
                 .join(APPS, APPS.c.id == EVENTS.c.application_id)
                 .where(APPS.c.owner_id == owner_id)
                 .order_by(EVENTS.c.at, EVENTS.c.id))
        found: dict[uuid.UUID, list[dict]] = {}
        for row in connection.execute(query).mappings():
            found.setdefault(row["application_id"], []).append(
                {"from_status": row["from_status"], "to_status": row["to_status"], "at": row["at"]})
        return found

    def all_of(self, owner_id: str) -> list[dict]:
        with self.engine.connect() as connection:
            return self._rows(connection, owner_id)

    def get(self, owner_id: str, identifier: uuid.UUID) -> dict | None:
        with self.engine.connect() as connection:
            rows = self._rows(connection, owner_id, identifier)
            if not rows:
                return None
            events = self._events(connection, owner_id).get(identifier, [])
        return {**rows[0], "events": events}

    def everything(self, owner_id: str) -> list[dict]:
        with self.engine.connect() as connection:
            rows, events = self._rows(connection, owner_id), self._events(connection, owner_id)
        return [{**row, "events": events.get(row["id"], [])} for row in rows]

    def change(self, owner_id: str, identifier: uuid.UUID, changes: dict, *, now: datetime) -> bool:
        with self.engine.begin() as connection:
            current = connection.execute(
                select(APPS.c.status, APPS.c.applied_on)
                .where(APPS.c.id == identifier, APPS.c.owner_id == owner_id).with_for_update()
            ).first()
            if current is None:
                return False
            changes = dict(changes)
            if changes.get("match_id") is not None:
                self._copy_from_match(connection, owner_id, changes)
            status = changes.get("status", current.status)
            if status != current.status:
                if status == "sent" and current.applied_on is None and "applied_on" not in changes:
                    changes["applied_on"] = now.date()
                connection.execute(insert(EVENTS).values(application_id=identifier, from_status=current.status,
                                                         to_status=status, at=now))
            if changes:
                connection.execute(update(APPS).where(APPS.c.id == identifier).values(**changes, updated_at=now))
        return True

    def delete(self, owner_id: str, identifier: uuid.UUID) -> bool:
        with self.engine.begin() as connection:
            removed = connection.execute(delete(APPS).where(APPS.c.id == identifier, APPS.c.owner_id == owner_id))
            return removed.rowcount == 1

    def count(self, owner_id: str) -> int:
        with self.engine.connect() as connection:
            return connection.execute(select(func.count()).where(APPS.c.owner_id == owner_id)).scalar_one()

    def erase(self, owner_id: str) -> int:
        with self.engine.begin() as connection:
            return connection.execute(delete(APPS).where(APPS.c.owner_id == owner_id)).rowcount

    def stats(self, owner_id: str, *, today: date) -> dict:
        """The numbers of the dashboard. The funnel counts what was ever reached, not only today's status."""
        with self.engine.connect() as connection:
            rows, events = self._rows(connection, owner_id), self._events(connection, owner_id)
        by_status = dict.fromkeys(APPLICATION_STATUSES, 0)
        funnel = {"applied": 0, "interview": 0, "offer": 0}
        monday = today - timedelta(days=today.weekday())
        weeks = {monday - timedelta(weeks=back): 0 for back in range(WEEKS - 1, -1, -1)}
        for row in rows:
            by_status[row["status"]] += 1
            history = events.get(row["id"], [])
            reached = {event["to_status"] for event in history}
            if reached & set(APPLIED):
                funnel["applied"] += 1
                first = next(event["at"].date() for event in history if event["to_status"] in APPLIED)
                day = row["applied_on"] or first
                week = day - timedelta(days=day.weekday())
                if week in weeks:
                    weeks[week] += 1
            if reached & {"interview", "offer"}:
                funnel["interview"] += 1
            if "offer" in reached:
                funnel["offer"] += 1
        upcoming = sorted(
            (row for row in rows if row["next_action_on"] and row["status"] not in CLOSED),
            key=lambda row: (row["next_action_on"], row["company"]),
        )[:10]
        scores = [row["match_score"] for row in rows if row["match_score"] is not None]
        return {
            "total": len(rows),
            "by_status": by_status,
            "funnel": funnel,
            "weekly": [{"week_start": week, "applied": count} for week, count in weeks.items()],
            "upcoming": [{key: row[key] for key in
                          ("id", "company", "title", "next_action", "next_action_on", "status")} for row in upcoming],
            "average_match": round(sum(scores) / len(scores)) if scores else None,
        }
