"""A student's own progress and mock tests, for students who chose to keep them (ADR-0017).

Every query here MUST run inside `as_student`: one transaction as the
`agrilok_student` role with the verified account id set, so row-level
security (migration 0011) decides which rows exist. Each query also names the
student itself, as a second lock.

The role switch is the guarantee, not FORCE: on Supabase the API connects as
`postgres`, which has BYPASSRLS (measured 2026-11-28), so a query run without
`as_student` would see every student's rows there, even though the same
mistake reads nothing on the local database.

Deleting is final for an account: it leaves a marker, and the database refuses
every later write for it (migration 0012). A save that was already on its way
when the student pressed delete gets 410, never a row.

Nothing here touches the library, the model or the quota. Level is in every
path, as for study content: a syllabus belongs to one level, and a row written
for Level 4 is never read back for Level 7.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from psycopg import AsyncConnection
from psycopg import Error as DatabaseError
from psycopg.rows import DictRow
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from agrilok_api.accounts import (
    AccountsUnavailableError,
    InvalidTokenError,
    Student,
    TokenVerifier,
)
from agrilok_api.clients import RateLimiter, require_internal
from agrilok_core.db import Pool
from agrilok_core.levels import ExamLevel
from agrilok_core.runtime import Runtime

router = APIRouter(prefix="/v1/me")

# Saving is cheap but not free on a 500 MB database: a device syncs after each
# answer at most once every few seconds, so this is far above honest use.
STUDENT_LIMITS = RateLimiter([(60, 60.0), (3000, 86_400.0)])

Id = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._-]{1,64}$")]
OptionId = Literal["a", "b", "c", "d"]


# Raised by migration 0012's trigger when the account was deleted.
DELETED_SQLSTATE = "PD410"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- The device's progress record, as apps/web/lib/practice.ts shapes it ----------


class AnswerRecord(_Strict):
    attempts: int = Field(ge=0, le=100_000)
    correct: int = Field(ge=0, le=100_000)
    lastChoice: OptionId | None  # noqa: N815 - the device's own field names
    lastCorrect: bool  # noqa: N815
    lastAt: datetime  # noqa: N815
    stage: int = Field(ge=0, le=5)
    due: date | None


class SyllabusProgress(_Strict):
    answers: dict[Id, AnswerRecord] = Field(default_factory=dict, max_length=5000)
    studied: dict[Id, datetime] = Field(default_factory=dict, max_length=2000)
    lastTopicId: Id | None = None  # noqa: N815
    saved: list[Id] = Field(default_factory=list, max_length=2000)
    # When `saved` last changed on a device, so an unsave on one phone is not
    # undone by the other phone's older list.
    savedAt: datetime | None = None  # noqa: N815
    # Nepal days with practice, for the streak. Bounded like the device's own.
    days: list[date] = Field(default_factory=list, max_length=400)


class ProgressPut(_Strict):
    data: SyllabusProgress


class ProgressOut(BaseModel):
    level: str
    syllabus_id: str
    data: SyllabusProgress | None
    updated_at: datetime | None


# --- A finished mock test ------------------------------------------------------------


class SubjectScore(_Strict):
    subject_id: Id
    right: int = Field(ge=0, le=500)
    total: int = Field(ge=1, le=500)


class MockAttempt(_Strict):
    id: UUID
    syllabus_id: Id
    started_at: datetime
    submitted_at: datetime
    minutes_allowed: int = Field(ge=1, le=600)
    seconds_used: int = Field(ge=0, le=600 * 60 * 2)
    question_count: int = Field(ge=1, le=500)
    real_question_count: int = Field(ge=1, le=500)
    correct: int = Field(ge=0)
    wrong: int = Field(ge=0)
    skipped: int = Field(ge=0)
    net: float = Field(ge=-100_000, le=100_000)
    out_of: float = Field(gt=0, le=100_000)
    timed_out: bool
    by_subject: list[SubjectScore] = Field(default_factory=list, max_length=60)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.correct + self.wrong + self.skipped != self.question_count:
            raise ValueError("correct, wrong and skipped must add up to the questions")
        if self.real_question_count < self.question_count:
            raise ValueError("the real paper cannot have fewer questions than the mock")
        if self.submitted_at < self.started_at:
            raise ValueError("a mock test cannot end before it starts")
        if self.net > self.out_of:
            raise ValueError("the score cannot exceed the marks")
        return self


class MockAttemptOut(MockAttempt):
    level: str


class Deleted(BaseModel):
    progress: int
    mock_attempts: int


# --- Who is asking ---------------------------------------------------------------------


async def _student(request: Request) -> Student:
    runtime: Runtime = request.app.state.runtime
    require_internal(request, runtime.settings)
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(
            status_code=401, detail="sign in first", headers={"www-authenticate": "Bearer"}
        )
    verifier: TokenVerifier = request.app.state.accounts
    try:
        student = await verifier.verify(token.strip())
    except AccountsUnavailableError as exc:
        raise HTTPException(status_code=503, detail="accounts are not available") from exc
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=401,
            detail="the sign-in has expired or is not valid",
            headers={"www-authenticate": 'Bearer error="invalid_token"'},
        ) from exc
    key = hashlib.sha256(student.id.bytes).hexdigest()[:32]
    wait = STUDENT_LIMITS.hit(key)
    if wait is not None:
        raise HTTPException(
            status_code=429, detail="saving too often", headers={"retry-after": str(int(wait))}
        )
    return student


@asynccontextmanager
async def as_student(pool: Pool, student: Student) -> AsyncIterator[AsyncConnection[DictRow]]:
    """One transaction in which row-level security sees this student only."""
    try:
        async with pool.connection() as conn, conn.transaction():
            await conn.execute("set local role agrilok_student")
            await conn.execute(
                "select set_config('agrilok.student_id', %s, true)", (str(student.id),)
            )
            yield conn
    except DatabaseError as exc:
        if exc.sqlstate != DELETED_SQLSTATE:
            raise
        raise HTTPException(status_code=410, detail="this account was deleted") from exc


def _pool(request: Request) -> Pool:
    runtime: Runtime = request.app.state.runtime
    return runtime.pool


# --- Routes ------------------------------------------------------------------------------


@router.get("/levels/{level}/progress/{syllabus_id}", response_model=ProgressOut)
async def get_progress(
    request: Request, response: Response, level: ExamLevel, syllabus_id: Id
) -> ProgressOut:
    student = await _student(request)
    async with as_student(_pool(request), student) as conn:
        cur = await conn.execute(
            "select data, updated_at from student_progress "
            "where student_id = student_id() and syllabus_id = %s and level = %s",
            (syllabus_id, level.value),
        )
        row = await cur.fetchone()
    response.headers["cache-control"] = "private, no-store"
    return ProgressOut(
        level=level.value,
        syllabus_id=syllabus_id,
        data=SyllabusProgress.model_validate(row["data"]) if row else None,
        updated_at=row["updated_at"] if row else None,
    )


@router.put("/levels/{level}/progress/{syllabus_id}", response_model=ProgressOut)
async def put_progress(
    request: Request, response: Response, level: ExamLevel, syllabus_id: Id, body: ProgressPut
) -> ProgressOut:
    student = await _student(request)
    data = body.data.model_dump(mode="json")
    async with as_student(_pool(request), student) as conn:
        cur = await conn.execute(
            "insert into student_progress (student_id, level, syllabus_id, data) "
            "values (student_id(), %s, %s, %s) "
            "on conflict (student_id, syllabus_id) do update "
            "set data = excluded.data, updated_at = now() "
            "where student_progress.level = excluded.level "
            "returning updated_at",
            (level.value, syllabus_id, json.dumps(data)),
        )
        row = await cur.fetchone()
    if row is None:
        # The syllabus is already stored under the other level. Never merged.
        raise HTTPException(status_code=409, detail="this syllabus belongs to the other level")
    response.headers["cache-control"] = "private, no-store"
    return ProgressOut(
        level=level.value, syllabus_id=syllabus_id, data=body.data, updated_at=row["updated_at"]
    )


@router.get("/levels/{level}/mocks/{syllabus_id}", response_model=list[MockAttemptOut])
async def list_mocks(
    request: Request, response: Response, level: ExamLevel, syllabus_id: Id
) -> list[MockAttemptOut]:
    student = await _student(request)
    async with as_student(_pool(request), student) as conn:
        cur = await conn.execute(
            "select id, level, syllabus_id, started_at, submitted_at, minutes_allowed, "
            "seconds_used, question_count, real_question_count, correct, wrong, skipped, "
            "net::float8 as net, out_of::float8 as out_of, timed_out, by_subject "
            "from mock_attempts "
            "where student_id = student_id() and syllabus_id = %s and level = %s "
            "order by submitted_at desc limit 50",
            (syllabus_id, level.value),
        )
        rows = await cur.fetchall()
    response.headers["cache-control"] = "private, no-store"
    return [MockAttemptOut.model_validate(dict(row)) for row in rows]


@router.post("/levels/{level}/mocks", response_model=MockAttemptOut)
async def add_mock(
    request: Request, response: Response, level: ExamLevel, body: MockAttempt
) -> MockAttemptOut:
    student = await _student(request)
    async with as_student(_pool(request), student) as conn:
        cur = await conn.execute(
            "insert into mock_attempts (student_id, id, level, syllabus_id, started_at, "
            "submitted_at, minutes_allowed, seconds_used, question_count, "
            "real_question_count, correct, wrong, skipped, net, out_of, timed_out, by_subject) "
            "values (student_id(), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
            "%s, %s) on conflict (student_id, id) do nothing returning id",
            (
                body.id,
                level.value,
                body.syllabus_id,
                body.started_at,
                body.submitted_at,
                body.minutes_allowed,
                body.seconds_used,
                body.question_count,
                body.real_question_count,
                body.correct,
                body.wrong,
                body.skipped,
                body.net,
                body.out_of,
                body.timed_out,
                json.dumps([s.model_dump() for s in body.by_subject]),
            ),
        )
        inserted = await cur.fetchone()
        if inserted is None:
            # Already saved: a retry after a dropped connection. The stored row
            # wins, and it must be the same level.
            cur = await conn.execute(
                "select level from mock_attempts where student_id = student_id() and id = %s",
                (body.id,),
            )
            existing = await cur.fetchone()
            if existing is None or existing["level"] != level.value:
                raise HTTPException(status_code=409, detail="this attempt is already saved")
    response.status_code = 201 if inserted else 200
    return MockAttemptOut(level=level.value, **body.model_dump())


@router.delete("/data", response_model=Deleted)
async def delete_my_data(request: Request) -> Deleted:
    """Everything this account saved, gone for good. The device's own copy is the browser's."""
    student = await _student(request)
    async with as_student(_pool(request), student) as conn:
        # First, and in its own statement: its trigger waits for any save in
        # progress, so the deletes below see that save's row. Asking twice is
        # fine, for a browser whose first answer was lost on the way.
        await conn.execute(
            "insert into student_deletions (student_id) values (student_id()) "
            "on conflict (student_id) do nothing"
        )
        progress = (
            await conn.execute("delete from student_progress where student_id = student_id()")
        ).rowcount
        mocks = (
            await conn.execute("delete from mock_attempts where student_id = student_id()")
        ).rowcount
    return Deleted(progress=progress, mock_attempts=mocks)
