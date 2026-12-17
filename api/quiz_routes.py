"""The addresses of the quiz. What gives the answers away (the right choices, the explanations)
leaves only in the result, and only once every question has been answered."""

import json
import time
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import StreamingResponse

from api.auth import Owner, current_account, current_owner
from api.db.quizzes import StoredItem, StoredQuiz
from api.errors import ApiError
from api.limits import limited
from api.quiz_worker import Busy
from api.routes import Work, identifier, kept_for
from api.schemas import (
    AnswerIn,
    AnswerOut,
    AskedQuestion,
    NextQuestion,
    OutcomeOut,
    QuizCreate,
    QuizResult,
    QuizState,
    SkillVerdict,
)
from api.services import Services
from core.messages import QUIZ
from core.quiz.questions import Question
from core.quiz.session import GRACE_SECONDS, TIME_LIMIT_SECONDS, Outcome, by_skill

router = APIRouter(prefix="/api/quizzes")
Caller = Annotated[Owner, Depends(current_owner)]
# A quiz costs requests that are counted per day: it is for accounts. Checked before the body is read.
Account = Annotated[Owner, Depends(current_account)]
HEARTBEAT_SECONDS = 15
WAIT_SECONDS = 2


def quiz_of(services: Services, owner: Owner, quiz_id: str) -> StoredQuiz:
    stored = services.quizzes.get(owner.id, identifier(quiz_id, "quiz_not_found"))
    if stored is None:
        raise ApiError(404, "quiz_not_found", "No quiz with this identifier.")
    return stored


def state_of(quiz: StoredQuiz, items: list[StoredItem]) -> QuizState:
    return QuizState(
        id=quiz.id, language=quiz.language, status=quiz.status, failure=quiz.failure,
        quota_reached=quiz.quota_reached, skills=quiz.skill_titles, planned_count=quiz.planned_count,
        prepared_count=len(items), answered_count=sum(i.answered_at is not None for i in items),
        finished=quiz.finished_at is not None, created_at=quiz.created_at, expires_at=quiz.expires_at,
    )


def everything_answered(quiz: StoredQuiz, items: list[StoredItem]) -> bool:
    """Nothing more is coming, and every question that came has been answered."""
    return quiz.status == "ready" and bool(items) and all(i.answered_at is not None for i in items)


@router.post("", status_code=201, response_model=QuizState, dependencies=[limited("quizzes")])
def create(request: Request, response: Response, body: QuizCreate, owner: Account, services: Work):
    if services.analyses.get_cv(owner.id, body.cv_id) is None:
        raise ApiError(404, "cv_not_found", "No CV with this identifier.")
    if services.analyses.get_offer(owner.id, body.offer_id) is None:
        raise ApiError(404, "offer_not_found", "No offer with this identifier.")
    quiz, created = services.quizzes.create(
        owner.id, body.cv_id, body.offer_id, language=body.language, retention=kept_for(request, owner)
    )
    if created:
        try:
            services.preparer.submit(quiz.id)
        except Busy:
            services.quizzes.finish_preparation(quiz.id, status="failed", failure="nothing_prepared")
            raise ApiError(503, "busy", "Too many quizzes are being prepared: try again in a moment.",
                           headers={"Retry-After": "30"}) from None
    response.status_code = 201 if created else 200
    response.headers["Location"] = f"/api/quizzes/{quiz.id}"
    return state_of(quiz, services.quizzes.items(quiz.id))


@router.get("/{quiz_id}", response_model=QuizState)
def read_state(quiz_id: str, owner: Caller, services: Work):
    quiz = quiz_of(services, owner, quiz_id)
    return state_of(quiz, services.quizzes.items(quiz.id))


@router.get("/{quiz_id}/events")
def follow(quiz_id: str, owner: Caller, services: Work):
    """The preparation as it goes (server-sent events): `progress` each time something changes,
    then `done` or `failed`. A stream open for too long is closed with `timeout`."""
    quiz = quiz_of(services, owner, quiz_id)

    def message(name: str, state: dict) -> str:
        return f"event: {name}\ndata: {json.dumps(state)}\n\n"

    def stream():
        started = last_sent = time.monotonic()
        shown = None
        while True:
            now = services.quizzes.get(owner.id, quiz.id)
            if now is None:
                return
            items = services.quizzes.items(quiz.id)
            state = {"status": now.status, "planned": now.planned_count, "prepared": len(items),
                     "quotaReached": now.quota_reached, "failure": now.failure, "skills": now.skill_titles}
            if state != shown:
                yield message("progress", state)
                shown, last_sent = state, time.monotonic()
            if now.status != "preparing":
                yield message("failed" if now.status == "failed" else "done", state)
                return
            if time.monotonic() - started > services.stream_limit_seconds:
                yield message("timeout", state)
                return
            if time.monotonic() - last_sent > HEARTBEAT_SECONDS:
                yield ": keep-alive\n\n"
                last_sent = time.monotonic()
            time.sleep(services.poll_seconds)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.get("/{quiz_id}/next", response_model=NextQuestion)
def next_question(quiz_id: str, response: Response, owner: Caller, services: Work):
    quiz = quiz_of(services, owner, quiz_id)
    items = services.quizzes.items(quiz.id)
    current = next((item for item in items if item.answered_at is None), None)
    if current is None:
        if quiz.status == "preparing":
            response.status_code = 202
            response.headers["Retry-After"] = str(WAIT_SECONDS)
            return NextQuestion(state="preparing", retry_after=WAIT_SECONDS)
        if quiz.status == "failed":
            return NextQuestion(state="failed")
        services.quizzes.mark_finished(quiz.id, services.clock())
        return NextQuestion(state="finished")
    now = services.clock()
    sent = services.quizzes.mark_sent(current.id, now)  # the first sending fixes the time
    left = max(0.0, TIME_LIMIT_SECONDS - (now - sent.sent_at).total_seconds())
    question = AskedQuestion(
        number=current.position, skill=current.skill_title, level=current.level, stem=current.stem,
        choices=[current.choices[i] for i in current.shuffle], seconds_left=left,
    )
    return NextQuestion(state="question", question=question)


@router.post("/{quiz_id}/answers", response_model=AnswerOut)
def answer(quiz_id: str, body: AnswerIn, owner: Caller, services: Work):
    quiz = quiz_of(services, owner, quiz_id)
    items = services.quizzes.items(quiz.id)
    item = next((i for i in items if i.position == body.number), None)
    current = next((i for i in items if i.answered_at is None), None)

    def reply(stored: StoredItem) -> AnswerOut:
        fresh = services.quizzes.items(quiz.id)
        if everything_answered(quiz, fresh):
            services.quizzes.mark_finished(quiz.id, services.clock())
        return AnswerOut(number=stored.position, late=stored.late, finished=everything_answered(quiz, fresh))

    if item is not None and item.answered_at is not None:  # the same answer again: nothing changes
        if item.picked != body.choice:
            raise ApiError(409, "already_answered", "This question has already been answered.")
        return reply(item)
    if item is None or item is not current or item.sent_at is None:
        raise ApiError(409, "not_waiting", "This question is not waiting for an answer.")
    now = services.clock()
    late = (now - item.sent_at).total_seconds() > TIME_LIMIT_SECONDS + GRACE_SECONDS
    stored, accepted = services.quizzes.record_answer(item.id, picked=body.choice, answered_at=now, late=late)
    if not accepted and stored.picked != body.choice:  # another request answered first, differently
        raise ApiError(409, "already_answered", "This question has already been answered.")
    return reply(stored)


def outcome_of(item: StoredItem) -> Outcome:
    chosen = None if item.picked is None else item.shuffle[item.picked]
    return Outcome(
        number=item.position, skill=item.skill_title, level=item.level, stem=item.stem,
        your_choice=None if chosen is None else item.choices[chosen],
        right_choices=tuple(item.choices[i] for i in item.answers),
        right=chosen in item.answers and not item.late, late=item.late, explanation=item.explanation,
    )


@router.get("/{quiz_id}/result", response_model=QuizResult)
def result(quiz_id: str, owner: Caller, services: Work):
    quiz = quiz_of(services, owner, quiz_id)
    items = services.quizzes.items(quiz.id)
    if quiz.status == "failed":
        raise ApiError(409, "quiz_failed", "This quiz could not be prepared.")
    if not everything_answered(quiz, items):
        raise ApiError(409, "quiz_not_finished", "The result comes when every question is answered.")
    outcomes = [outcome_of(item) for item in items]
    text = QUIZ[quiz.language]
    return QuizResult(
        quiz_id=quiz.id,
        right=sum(o.right for o in outcomes),
        total=len(outcomes),
        skills=[SkillVerdict(skill=s.skill, right=s.right, asked=s.asked, verdict=s.verdict,
                             label=text[s.verdict]) for s in by_skill(outcomes)],
        outcomes=[OutcomeOut(number=o.number, skill=o.skill, level=o.level, stem=o.stem,
                             your_choice=o.your_choice, right_choices=list(o.right_choices),
                             right=o.right, late=o.late, explanation=o.explanation) for o in outcomes],
        limits=text["limits"],
        warning=text["warning"],
    )


@router.post("/{quiz_id}/items/{number}/report", status_code=204)
def report(quiz_id: str, number: int, owner: Caller, services: Work):
    """"This question is wrong": it leaves the bank. Only a question that was answered, so that
    the person has seen it."""
    quiz = quiz_of(services, owner, quiz_id)
    item = next((i for i in services.quizzes.items(quiz.id) if i.position == number), None)
    if item is None:
        raise ApiError(404, "question_not_found", "No such question in this quiz.")
    if item.answered_at is None:
        raise ApiError(409, "not_answered", "Answer the question before reporting it.")
    services.bank.report(Question(
        skill_key=item.skill_key, language=quiz.language, difficulty=item.level, stem=item.stem,
        choices=tuple(item.choices), answers=tuple(item.answers), explanation=item.explanation,
    ))
    return Response(status_code=204)
