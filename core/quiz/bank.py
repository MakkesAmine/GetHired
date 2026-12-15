"""The questions already written and checked, so they are not paid for twice.

A file for now; PostgreSQL in phase 5. It holds questions about skills, nothing about anyone.
"""

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

from core.quiz.questions import PROMPT_VERSION, Question


@dataclass(frozen=True)
class MadeBy:
    """The models that wrote and checked a question; None for a model that gave no name."""

    writer: str | None
    checker: str | None
    second_reader: str | None  # only the advanced level has one


class QuestionStore(Protocol):
    """What the quiz needs of a bank: a file, or a database table (api/db/bank.py)."""

    def find(self, skill_key: str, language: str, difficulty: int) -> list[Question]: ...

    def asked(self, skill_key: str, language: str) -> list[tuple[str, str]]: ...

    def add(self, question: Question, made_by: MadeBy | None = None) -> None: ...

    def report(self, question: Question) -> None: ...


class QuestionBank:
    def __init__(self, path: Path | None = None):
        self.path = path
        stored = path is not None and path.is_file()
        self.rows: list[dict] = json.loads(path.read_text("utf-8")) if stored else []

    def _of(self, skill_key: str, language: str) -> list[dict]:
        return [
            row
            for row in self.rows
            if (row["skill_key"], row["language"]) == (skill_key, language)
            and row["prompt_version"] == PROMPT_VERSION
        ]

    def find(self, skill_key: str, language: str, difficulty: int) -> list[Question]:
        """The questions that can be served at this level."""
        names = Question.__dataclass_fields__
        lists = ("choices", "answers")  # JSON has no tuples
        return [
            Question(**{n: tuple(row[n]) if n in lists else row[n] for n in names})
            for row in self._of(skill_key, language)
            if not row["reported"] and row["difficulty"] == difficulty
        ]

    def stems(self, skill_key: str, language: str) -> list[str]:
        """Every question ever written for the skill, reported ones too."""
        return [row["stem"] for row in self._of(skill_key, language)]

    def asked(self, skill_key: str, language: str) -> list[tuple[str, str]]:
        """Every question ever written for the skill, with the answer its writer gave."""
        rows = self._of(skill_key, language)
        return [(row["stem"], row["choices"][row["answers"][0]]) for row in rows]

    def add(self, question: Question, made_by: MadeBy | None = None) -> None:
        lists = {"choices": list(question.choices), "answers": list(question.answers)}
        row = {**asdict(question), **lists}
        row |= {"prompt_version": PROMPT_VERSION, "reported": False}
        if made_by:
            row["made_by"] = asdict(made_by)
        self.rows.append(row)
        self._save()

    def report(self, question: Question) -> None:
        """A person found the question wrong: it is never served again."""
        for row in self._of(question.skill_key, question.language):
            if row["stem"] == question.stem:
                row["reported"] = True
        self._save()

    def _save(self) -> None:
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.rows, ensure_ascii=False, indent=1), "utf-8")
