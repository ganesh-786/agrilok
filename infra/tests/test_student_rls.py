"""Row-level security on student progress (migration 0011, ADR-0017).

Each policy gets its own test, run as `agrilok_student` the way the API runs
it: SET LOCAL ROLE and the student's id for one transaction. The connection
itself is a superuser, which bypasses RLS, so every assertion here is made
after the switch; a test that forgot to switch would see every row and fail.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from uuid import UUID, uuid4

import psycopg
import pytest

from agrilok_infra.testing import admin_url, temporary_database

A = UUID("00000000-0000-4000-8000-00000000000a")
B = UUID("00000000-0000-4000-8000-00000000000b")


@pytest.fixture(scope="module")
def db_url() -> Iterator[str]:
    server = admin_url()
    if server is None:
        pytest.skip("no Postgres reachable; start one with `agrilok-db start`")
    with temporary_database(server) as url:
        yield url


@pytest.fixture
def conn(db_url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(db_url) as connection:
        # Seed both students as the owner, outside any student's transaction.
        for student in (A, B):
            connection.execute(
                "insert into student_progress (student_id, level, syllabus_id, data) "
                "values (%s, 'level_4', 'lumbini-level-4', %s)",
                (student, json.dumps({"answers": {}, "owner": str(student)})),
            )
            connection.execute(
                "insert into mock_attempts (student_id, id, level, syllabus_id, started_at, "
                "submitted_at, minutes_allowed, seconds_used, question_count, "
                "real_question_count, correct, wrong, skipped, net, out_of, timed_out) values "
                "(%s, %s, 'level_4', 'lumbini-level-4', now() - interval '10 minutes', now(), "
                "15, 600, 10, 50, 6, 3, 1, 5.4, 10, false)",
                (student, uuid4()),
            )
        yield connection
        connection.rollback()


def act_as(conn: psycopg.Connection, student: UUID | None) -> None:
    conn.execute("set local role agrilok_student")
    if student is not None:
        conn.execute("select set_config('agrilok.student_id', %s, true)", (str(student),))


def owners(conn: psycopg.Connection, table: str) -> set[UUID]:
    rows = conn.execute(f"select student_id from {table}").fetchall()  # noqa: S608
    return {row[0] for row in rows}


# --- student_progress ----------------------------------------------------------


def test_progress_select_shows_only_the_students_own_rows(conn: psycopg.Connection) -> None:
    act_as(conn, A)
    assert owners(conn, "student_progress") == {A}


def test_progress_select_without_a_student_shows_nothing(conn: psycopg.Connection) -> None:
    act_as(conn, None)
    assert owners(conn, "student_progress") == set()


def test_progress_insert_for_oneself_is_allowed(conn: psycopg.Connection) -> None:
    act_as(conn, A)
    conn.execute(
        "insert into student_progress (student_id, level, syllabus_id, data) "
        "values (%s, 'level_7', 'lumbini-level-7', '{}')",
        (A,),
    )
    assert conn.execute("select count(*) from student_progress").fetchone() == (2,)


def test_progress_insert_for_another_student_is_refused(conn: psycopg.Connection) -> None:
    act_as(conn, A)
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"):
        conn.execute(
            "insert into student_progress (student_id, level, syllabus_id, data) "
            "values (%s, 'level_7', 'lumbini-level-7', '{}')",
            (B,),
        )


def test_progress_update_reaches_only_the_students_own_row(conn: psycopg.Connection) -> None:
    act_as(conn, A)
    changed = conn.execute("update student_progress set data = '{\"x\": 1}'").rowcount
    assert changed == 1
    conn.execute("reset role")
    still = conn.execute("select data from student_progress where student_id = %s", (B,)).fetchone()
    assert still is not None
    assert still[0]["owner"] == str(B)


def test_progress_update_cannot_hand_a_row_to_another_student(conn: psycopg.Connection) -> None:
    act_as(conn, A)
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"):
        conn.execute("update student_progress set student_id = %s", (B,))


def test_progress_delete_removes_only_the_students_own_rows(conn: psycopg.Connection) -> None:
    act_as(conn, A)
    assert conn.execute("delete from student_progress").rowcount == 1
    conn.execute("reset role")
    assert owners(conn, "student_progress") == {B}


# --- mock_attempts ---------------------------------------------------------------


def test_attempts_select_shows_only_the_students_own(conn: psycopg.Connection) -> None:
    act_as(conn, B)
    assert owners(conn, "mock_attempts") == {B}


def test_attempts_insert_for_another_student_is_refused(conn: psycopg.Connection) -> None:
    act_as(conn, A)
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"):
        conn.execute(
            "insert into mock_attempts (student_id, id, level, syllabus_id, started_at, "
            "submitted_at, minutes_allowed, seconds_used, question_count, "
            "real_question_count, correct, wrong, skipped, net, out_of, timed_out) values "
            "(%s, %s, 'level_4', 'x', now(), now(), 1, 0, 1, 1, 1, 0, 0, 1, 1, false)",
            (B, uuid4()),
        )


def test_attempts_cannot_be_edited_after_submitting(conn: psycopg.Connection) -> None:
    act_as(conn, A)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("update mock_attempts set net = out_of")


def test_attempts_delete_removes_only_the_students_own(conn: psycopg.Connection) -> None:
    act_as(conn, A)
    assert conn.execute("delete from mock_attempts").rowcount == 1
    conn.execute("reset role")
    assert owners(conn, "mock_attempts") == {B}


# --- Around the policies ---------------------------------------------------------


def test_a_role_with_table_grants_but_no_policy_sees_nothing(conn: psycopg.Connection) -> None:
    # What Supabase's Data API roles would be if the Data API were turned on:
    # granted the table, given no policy. Role creation rolls back with the test.
    conn.execute("create role rls_probe nologin")
    conn.execute("grant select on student_progress, mock_attempts to rls_probe")
    conn.execute("set local role rls_probe")
    conn.execute("select set_config('agrilok.student_id', %s, true)", (str(A),))
    assert owners(conn, "student_progress") == set()
    assert owners(conn, "mock_attempts") == set()


def test_the_student_switch_ends_with_the_transaction(db_url: str) -> None:
    # Its own connection: committing the shared one would keep the seed rows.
    with psycopg.connect(db_url) as other:
        act_as(other, A)
        assert other.execute("select current_user").fetchone() == ("agrilok_student",)
        other.commit()
        assert other.execute("select current_user").fetchone() != ("agrilok_student",)
        assert other.execute("select student_id()").fetchone() == (None,)


def test_the_student_role_cannot_read_the_library(conn: psycopg.Connection) -> None:
    act_as(conn, A)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("select count(*) from answers")


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("level", "level_9"),
        ("syllabus_id", "../other"),
        ("data", json.dumps({"pad": "x" * 300_000})),
        ("data", json.dumps([1, 2])),
    ],
    # Short ids: pytest copies the id into an environment variable, and on
    # Windows the 300 kB value would overflow its 32 kB limit.
    ids=["unknown-level", "path-like-syllabus", "oversized-data", "data-not-an-object"],
)
def test_progress_rows_are_bounded_and_carry_a_real_level(
    conn: psycopg.Connection, column: str, value: str
) -> None:
    row = {"level": "level_4", "syllabus_id": "s", "data": "{}", column: value}
    with pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.ForeignKeyViolation)):
        conn.execute(
            "insert into student_progress (student_id, level, syllabus_id, data) "
            "values (%s, %s, %s, %s)",
            (uuid4(), row["level"], row["syllabus_id"], row["data"]),
        )


def test_an_attempts_counts_must_add_up(conn: psycopg.Connection) -> None:
    with pytest.raises(psycopg.errors.CheckViolation, match="mock_attempts_counts"):
        conn.execute(
            "insert into mock_attempts (student_id, id, level, syllabus_id, started_at, "
            "submitted_at, minutes_allowed, seconds_used, question_count, "
            "real_question_count, correct, wrong, skipped, net, out_of, timed_out) values "
            "(%s, %s, 'level_4', 's', now(), now(), 1, 0, 10, 10, 9, 9, 9, 1, 10, false)",
            (uuid4(), uuid4()),
        )


# --- Deleted accounts (migration 0012) --------------------------------------------


def test_a_student_marks_only_their_own_account_deleted(conn: psycopg.Connection) -> None:
    act_as(conn, A)
    conn.execute("insert into student_deletions (student_id) values (student_id())")
    with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
        conn.execute("insert into student_deletions (student_id) values (%s)", (B,))
    act_as(conn, B)
    assert owners(conn, "student_deletions") == set()


def test_a_marker_is_never_taken_back(conn: psycopg.Connection) -> None:
    act_as(conn, A)
    conn.execute("insert into student_deletions (student_id) values (student_id())")
    for statement in (
        "delete from student_deletions",
        "update student_deletions set deleted_at = now()",
    ):
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            conn.execute(statement)


@pytest.mark.parametrize("table", ["student_progress", "mock_attempts"])
def test_no_write_reaches_a_deleted_account(conn: psycopg.Connection, table: str) -> None:
    # As the owner, which bypasses RLS on Supabase: the trigger still refuses.
    touch = f"update {table} set level = level where student_id = %s"  # noqa: S608
    conn.execute("insert into student_deletions (student_id) values (%s)", (A,))
    with pytest.raises(psycopg.Error) as refused, conn.transaction():
        conn.execute(touch, (A,))
    assert refused.value.sqlstate == "PD410"
    assert conn.execute(touch, (B,)).rowcount == 1
