"""Everything that is kept about one person, as plain data for a file they can take away.

A quiz that is not finished gives none of its questions: they hold the right answers, and the person
would be handed what the quiz is there to check."""

from dataclasses import asdict
from datetime import UTC, date, datetime
from uuid import UUID

from api.quiz_routes import everything_answered, outcome_of
from api.services import Services


def _plain(value):
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, dict):
        return {_camel(key): _plain(item) for key, item in value.items() if key != "owner_id"}
    if isinstance(value, list | tuple):
        return [_plain(item) for item in value]
    return value


def _camel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(word.capitalize() for word in rest)


def _quiz(services: Services, quiz) -> dict:
    items = services.quizzes.items(quiz.id)
    finished = everything_answered(quiz, items)
    questions = []
    if finished:
        for item in items:
            outcome = outcome_of(item)
            questions.append({
                "number": outcome.number, "skill": outcome.skill, "level": outcome.level, "stem": outcome.stem,
                "choices": [item.choices[i] for i in item.shuffle], "yourChoice": outcome.your_choice,
                "rightChoices": list(outcome.right_choices), "late": outcome.late,
                "explanation": outcome.explanation,
            })
    return {"id": str(quiz.id), "cvId": str(quiz.cv_id), "offerId": str(quiz.offer_id), "language": quiz.language,
            "status": quiz.status, "skills": quiz.skill_titles, "finished": finished,
            "createdAt": quiz.created_at.isoformat(), "questions": questions}


def export_of(services: Services, owner_id: str) -> dict:
    kept = services.analyses.everything(owner_id)
    return {
        "exportedAt": datetime.now(UTC).isoformat(),
        "profile": _plain(asdict(services.profiles.get(owner_id))),
        **{name: _plain(rows) for name, rows in kept.items()},
        "quizzes": [_quiz(services, quiz) for quiz in services.quizzes.of_owner(owner_id)],
        "applications": _plain(services.applications.everything(owner_id)),
        "rewrites": _plain(services.rewrites.of_owner(owner_id)),
        "letters": _plain(services.letters.everything(owner_id)),
        "resumes": _plain(services.resumes.everything(owner_id)),
        "writingUsage": _plain(services.usage.of_owner(owner_id)),
    }
