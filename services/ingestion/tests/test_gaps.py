"""Which questions the library could not answer, read from the refusals already stored."""

from __future__ import annotations

from typing import Any

import pytest
from psycopg.types.json import Jsonb

from agrilok_core.cache import bump_corpus_revision, question_hash
from agrilok_core.db import Conn
from agrilok_core.levels import ExamLevel
from agrilok_core.text import question_key
from ingestion.cli import build_parser, gaps_text
from ingestion.gaps import COVERAGE_STAGES, GapReport, find_gaps


async def stored(
    conn: Conn,
    answer_id: str,
    question: str,
    *,
    level: str = "level_4",
    group: str | None = None,
    stage: str | None = "no_sources",
    served: int = 1,
    origin: str = "live",
    revision: int = 0,
    consulted: list[dict[str, Any]] | None = None,
    day: int = 1,
    invalidated: bool = False,
) -> None:
    """One row of `answers`, as the pipeline stores it. `stage=None` is an answer."""
    answered = stage is None
    await conn.execute(
        """
        insert into answers (
            id, exam_level, service_group, question, question_norm, question_hash, status,
            refusal_stage, answer_text, citations, consulted, prompt_version, corpus_revision,
            cited_documents, origin, served_count, created_at, last_served_at, invalidated_at
        ) values (
            %(id)s, %(level)s, %(group)s, %(question)s, %(norm)s, %(hash)s, %(status)s,
            %(stage)s, %(answer)s, %(citations)s, %(consulted)s, 'v', %(revision)s,
            %(cited)s, %(origin)s, %(served)s, %(at)s, %(at)s, %(gone)s
        )
        """,
        {
            "id": answer_id,
            "level": level,
            "group": group,
            "question": question,
            "norm": question_key(question),
            "hash": question_hash(level, None, group, question),
            "status": "answered" if answered else "refused",
            "stage": stage,
            "answer": "It says so [1]." if answered else None,
            "citations": Jsonb([{"n": 1}] if answered else []),
            "consulted": Jsonb(consulted or []),
            "revision": revision,
            "cited": Jsonb({"D": "x"} if answered else {}),
            "origin": origin,
            "served": served,
            "at": f"2026-10-{day:02d}T06:00:00+00:00",
            "gone": f"2026-10-{day:02d}T07:00:00+00:00" if invalidated else None,
        },
    )


async def test_the_most_asked_refusal_comes_first_and_every_row_of_a_question_counts(
    conn: Conn,
) -> None:
    await stored(conn, "a1", "What is integrated pest management?", served=2)
    # Refused, withdrawn when the library changed, then asked and refused again.
    await stored(conn, "b1", "What is green manure?", served=4, invalidated=True)
    await stored(conn, "b2", "What is green manure?", served=3, day=5)

    report = await find_gaps(conn)

    assert [(g.answer_id, g.asked) for g in report.gaps] == [("b2", 7), ("a1", 2)]
    assert report.asked == 9
    assert report.gaps[0].question == "What is green manure?"
    assert report.gaps[0].last_asked.day == 5


async def test_a_question_the_library_now_answers_leaves_the_list(conn: Conn) -> None:
    await stored(conn, "r1", "Which fertilisers are organic?", served=5, invalidated=True)
    await stored(conn, "a1", "Which fertilisers are organic?", stage=None, day=4)
    await stored(conn, "r2", "What is soil pH?", served=1)

    report = await find_gaps(conn)

    assert [g.answer_id for g in report.gaps] == ["r2"]


async def test_a_question_answered_once_and_refused_now_is_a_gap_again(conn: Conn) -> None:
    # Its document was withdrawn: the answer is history, the refusal is the present.
    await stored(conn, "a1", "What does the seed act say?", stage=None, served=3, invalidated=True)
    await stored(conn, "r1", "What does the seed act say?", day=6)

    report = await find_gaps(conn)

    assert [(g.answer_id, g.asked) for g in report.gaps] == [("r1", 4)]


async def test_a_pregenerated_refusal_does_not_count_its_own_creation_as_a_student_asking(
    conn: Conn,
) -> None:
    await stored(conn, "p1", "What is the exam pattern?", origin="pregenerated")
    await stored(conn, "p2", "What is mulching?", origin="pregenerated", served=3)

    listed = await find_gaps(conn)
    everything = await find_gaps(conn, min_asked=0)

    assert [(g.answer_id, g.asked) for g in listed.gaps] == [("p2", 2)]
    assert [(g.answer_id, g.asked) for g in everything.gaps] == [("p2", 2), ("p1", 0)]


async def test_only_what_a_new_document_can_fix_is_listed_unless_asked_otherwise(
    conn: Conn,
) -> None:
    await stored(conn, "n1", "Not found", stage="no_sources")
    await stored(conn, "m1", "Found but not explained", stage="model_insufficient")
    await stored(conn, "s1", "Drafted then withheld", stage="support_check", served=9)
    await stored(conn, "x1", "Blocked by the provider", stage="blocked", served=9)

    default = await find_gaps(conn)
    withheld = await find_gaps(conn, stages=["support_check"])

    assert sorted(g.stage for g in default.gaps) == sorted(COVERAGE_STAGES)
    assert [g.answer_id for g in withheld.gaps] == ["s1"]
    with pytest.raises(ValueError, match="unknown refusal stage: quota"):
        await find_gaps(conn, stages=["quota"])


async def test_level_4_and_level_7_are_never_merged(conn: Conn) -> None:
    await stored(conn, "l4", "What is crop rotation?", level="level_4", served=2)
    await stored(conn, "l7", "What is crop rotation?", level="level_7", served=5)

    both = await find_gaps(conn)
    officer = await find_gaps(conn, level=ExamLevel.LEVEL_7)
    assistant = await find_gaps(conn, level="level_4")

    assert [(g.level, g.asked) for g in both.gaps] == [("level_7", 5), ("level_4", 2)]
    assert [g.answer_id for g in officer.gaps] == ["l7"]
    assert [g.answer_id for g in assistant.gaps] == ["l4"]
    with pytest.raises(ValueError, match="level_5"):
        await find_gaps(conn, level="level_5")


async def test_a_refusal_older_than_the_library_is_marked_so_it_is_asked_again_first(
    conn: Conn,
) -> None:
    await stored(conn, "old", "Refused before the new document", revision=0, served=2)
    current = await bump_corpus_revision(conn)
    await stored(conn, "new", "Refused against the library as it is", revision=current)

    report = await find_gaps(conn)

    assert report.corpus_revision == current == 1
    assert {g.answer_id: g.stale for g in report.gaps} == {"old": True, "new": False}
    assert report.stale == 1


async def test_the_nearest_document_is_the_closest_one_the_search_reached(conn: Conn) -> None:
    await stored(
        conn,
        "c1",
        "What is vermicompost?",
        consulted=[
            {"document_id": "LUM-03", "title": "Level 4 syllabus", "similarity": 0.51},
            {"document_id": "GAN-01", "title": "Gandaki syllabus", "similarity": 0.62},
            {"document_id": "REF-04", "title": "Constitution", "similarity": None},
        ],
    )
    await stored(conn, "c2", "Nothing was close at all", consulted=[])

    report = await find_gaps(conn)
    by_id = {g.answer_id: g for g in report.gaps}

    nearest = by_id["c1"].nearest
    assert nearest is not None
    assert (nearest.document_id, nearest.title, nearest.similarity) == (
        "GAN-01",
        "Gandaki syllabus",
        0.62,
    )
    assert by_id["c2"].nearest is None


async def test_totals_are_by_level_group_and_reason_over_every_gap(conn: Conn) -> None:
    await stored(conn, "g1", "Agronomy one", group="agronomy", served=3)
    await stored(conn, "g2", "Agronomy two", group="agronomy", served=2)
    await stored(conn, "g3", "Agronomy three", group="agronomy", stage="model_insufficient")
    await stored(conn, "g4", "Any group", served=4)
    await stored(conn, "g5", "Officer", level="level_7", group="agronomy", served=6)

    totals = (await find_gaps(conn)).totals()

    assert [(t.level, t.service_group, t.stage, t.questions, t.asked) for t in totals] == [
        ("level_7", "agronomy", "no_sources", 1, 6),
        ("level_4", "agronomy", "no_sources", 2, 5),
        ("level_4", None, "no_sources", 1, 4),
        ("level_4", "agronomy", "model_insufficient", 1, 1),
    ]


async def test_the_report_reads_as_a_list_to_act_on_and_says_what_it_left_out(
    conn: Conn,
) -> None:
    await stored(
        conn,
        "top",
        "What is the recommended dose of urea for rice?\nPlease answer in detail.",
        group="agronomy",
        served=8,
        consulted=[{"document_id": "LUM-03", "title": "Syllabus", "similarity": 0.4812}],
    )
    await stored(conn, "second", "What is zero tillage?", served=2)
    await bump_corpus_revision(conn)

    text = gaps_text(await find_gaps(conn), limit=1)

    assert "2 question(s) the library could not answer, served 10 time(s)" in text
    assert "Library revision 1." in text
    assert "servings, not people" in text
    # One line per question, however it was typed.
    assert "What is the recommended dose of urea for rice? Please answer in detail." in text
    assert "LUM-03 (0.48)" in text
    assert "nothing close in the library" in text
    assert "What is zero tillage?" not in text
    assert "1 more not shown" in text
    assert "Refused before the library last changed, and not asked since: 2." in text
    assert "agrilok-ingest answers show <id>" in text


def test_an_empty_report_says_why_it_is_empty() -> None:
    text = gaps_text(GapReport(corpus_revision=3, gaps=[]), limit=30)

    assert "No stored refusal matches" in text
    assert "nothing has been asked through the API yet" in text


def test_the_command_takes_one_exam_and_only_real_refusal_reasons() -> None:
    parser = build_parser()

    args = parser.parse_args(["gaps", "--level", "level_7", "--stage", "support_check"])
    assert (args.level, args.stage, args.min_asked, args.limit) == (
        "level_7",
        ["support_check"],
        1,
        30,
    )
    assert parser.parse_args(["gaps"]).stage is None
    for bad in (["gaps", "--level", "level_5"], ["gaps", "--stage", "quota"]):
        with pytest.raises(SystemExit):
            parser.parse_args(bad)
