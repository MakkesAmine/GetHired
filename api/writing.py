"""What every feature that asks the writing model shares: the quota, the refunds, the errors, and the
local models run inside the bounded pool.

A place is reserved before the call. When the person gets nothing (quota, model failure, busy
server), their place is given back; the call stays counted, it was made.
"""

import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta

from api.errors import ApiError
from api.services import Services
from core.llm import LlmQuota
from core.rewrite import Unusable

log = logging.getLogger(__name__)


def cause(error: Exception) -> str:
    """What went wrong, for the log: the type, and the service's status and code. Never the message
    itself: a service can quote what it was sent or what it wrote, and that is someone's CV."""
    status = re.match(r"HTTP \d{3}(?: [a-z_]{1,40}(?=:))?", str(error))  # as core/llm.py writes it
    return " ".join(part for part in (type(error).__name__, status and status[0]) if part)


def until_tomorrow(now: datetime) -> str:
    """The seconds before the day's counts start again, at midnight UTC."""
    midnight = datetime.combine(now.date() + timedelta(days=1), time(), tzinfo=UTC)
    return str(int((midnight - now).total_seconds()))


def _quota_spent(now: datetime) -> ApiError:
    return ApiError(503, "writing_quota", "The free quota of the writing model is used up for today.",
                    headers={"Retry-After": until_tomorrow(now)})


class Pooled:
    """The extractor and the embeddings, one short place per text: never more models at work than
    the server allows, and none held while the writing model is awaited. The model is already paid
    for by then, so a place is waited for longer than usual."""

    def __init__(self, services: Services):
        self.services = services

    def _run(self, job, *arguments):
        work = self.services.work
        return work.run(job, *arguments, wait_for=10 * work.wait_for_a_place)

    def find(self, text, listed=""):
        return self._run(self.services.finder.find, text, listed)

    def queries(self, texts):
        return self._run(self.services.embedder.queries, texts)

    def passages(self, texts):
        return self._run(self.services.embedder.passages, texts)


def run_writing(services: Services, settings, owner_id: str, feature: str, per_person: int,
                work: Callable):
    """Calls `work(write, models, may_repair)` with a place reserved in the day's quota."""
    write = services.writer
    if write is None:
        raise ApiError(503, "model_unavailable", "The writing model is not set up on this server.")
    now = services.clock()
    refused = services.usage.reserve(owner_id, feature, write.model, now.date(),
                                     per_person=per_person, per_day=settings.writing_requests_per_day)
    if refused == "person":
        raise ApiError(429, "daily_limit", "You reached today's number of requests for this.",
                       headers={"Retry-After": until_tomorrow(now)})
    if refused == "day":
        raise _quota_spent(now)

    def may_repair() -> bool:
        return services.usage.reserve_call(write.model, now.date(), settings.writing_requests_per_day)

    try:
        return work(write, Pooled(services), may_repair)
    except LlmQuota:
        services.usage.refund(owner_id, feature, now.date())
        raise _quota_spent(now) from None
    except (Unusable, RuntimeError, OSError) as error:
        log.warning("writing model failed for %s: %s", feature, cause(error))
        services.usage.refund(owner_id, feature, now.date())
        raise ApiError(502, "model_failed", "The writing model did not answer: try again.") from None
    except Exception:  # a busy server or a fault of ours: the person got nothing either
        services.usage.refund(owner_id, feature, now.date())
        raise
