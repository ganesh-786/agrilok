"""Cached answers are replayed through the current support check, and retired if it withholds them.

The case is U-04: the check passed "Article 16 (Right to live with dignity)"
on 2026-10-08, the stricter check of 2026-11-28 withholds it, and the cache
would otherwise go on serving the old answer.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from psycopg.types.json import Jsonb

from agrilok_core.cache import question_hash
from agrilok_core.db import Conn
from agrilok_core.support_check import SUPPORT_CHECK_VERSION
from agrilok_core.testing import add_chunk, add_document
from agrilok_core.text import question_key
from ingestion.cli import build_parser, recheck_text
from ingestion.recheck import recheck_answers

EXCERPTS: dict[str, str] = json.loads(
    (
        Path(__file__).resolve().parents[3] / "packages/core/tests/fixtures/syllabus_excerpts.json"
    ).read_text(encoding="utf-8")
)
U04_QUOTE = (
    "(१०) उपधारा (१) बमोजजम सङ्कटकालीन अिस्थाको घोर्णा िा आद े श जारी गदाव त्यस्िो "
    "घोर्णा िा आद े श बिाल रि े सम्मका लामग भाग–३ मा व्यिस्था भएका मौमलक िक मनलम्बन "
    "गनव सवकन े छ । िर धारा १६, धारा १७ को उपधारा (२) को खण्ड (ग) र (घ), धारा १८,"
)
NAMED = "Article 16 (Right to live with dignity) is excluded from this suspension."
PLAIN = "Article 16 is excluded from this suspension."


async def _library(conn: Conn) -> None:
    await add_document(conn, "REF-04", level=None, doc_class="reference", province="federal")
    await add_chunk(conn, "REF-04-186", "REF-04", EXCERPTS["REF-04-186"], None)


async def _answer(
    conn: Conn, answer_id: str, claim: str, *, chunk: str = "REF-04-186", served: int = 1
) -> None:
    question = f"Which right is excluded from suspension? ({answer_id})"
    claims: list[dict[str, Any]] = [
        {"claim": claim, "source_id": chunk, "quote": U04_QUOTE, "ok": True}
    ]
    await conn.execute(
        """
        insert into answers (
            id, exam_level, question, question_norm, question_hash, status, answer_text,
            citations, support_check, prompt_version, corpus_revision, cited_documents,
            origin, served_count
        ) values (
            %(id)s, 'level_7', %(q)s, %(norm)s, %(hash)s, 'answered', %(answer)s,
            %(citations)s, %(support)s, 'v', 0, %(cited)s, 'live', %(served)s
        )
        """,
        {
            "id": answer_id,
            "q": question,
            "norm": question_key(question),
            "hash": question_hash("level_7", None, None, question),
            "answer": f"{claim} [1]",
            "citations": Jsonb([{"n": 1, "chunk_id": chunk}]),
            "support": Jsonb(claims),
            "cited": Jsonb({"REF-04": "x"}),
            "served": served,
        },
    )


async def _invalidated(conn: Conn) -> dict[str, str | None]:
    cur = await conn.execute("select id, invalidated_reason from answers order by id")
    return {r["id"]: r["invalidated_reason"] for r in await cur.fetchall()}


async def test_without_apply_it_reports_and_changes_nothing(conn: Conn) -> None:
    await _library(conn)
    await _answer(conn, "u04", NAMED, served=5)
    await _answer(conn, "fine", PLAIN)

    report = await recheck_answers(conn)

    assert report.checked == 2
    assert [(f.answer_id, f.served) for f in report.failing] == [("u04", 5)]
    assert 'names 16 "Right to live with dignity"' in (report.failing[0].reason or "")
    assert await _invalidated(conn) == {"fine": None, "u04": None}
    assert "Run again with --apply" in recheck_text(report)


async def test_with_apply_only_the_answer_it_now_withholds_is_retired(conn: Conn) -> None:
    await _library(conn)
    await _answer(conn, "u04", NAMED)
    await _answer(conn, "fine", PLAIN)

    await recheck_answers(conn, apply=True)

    reasons = await _invalidated(conn)
    assert reasons["fine"] is None
    assert (reasons["u04"] or "").startswith(f"support check {SUPPORT_CHECK_VERSION} withholds it:")
    # Retired, not deleted: the row stays for the record.
    again = await recheck_answers(conn)
    assert again.checked == 1
    assert not again.failing


async def test_an_answer_whose_chunk_left_the_library_is_retired(conn: Conn) -> None:
    await _library(conn)
    await _answer(conn, "orphan", PLAIN, chunk="REF-04-999")

    report = await recheck_answers(conn)

    assert [f.answer_id for f in report.failing] == ["orphan"]
    assert "not retrieved" in (report.failing[0].reason or "")


async def test_refusals_and_retired_answers_are_not_replayed(conn: Conn) -> None:
    await _library(conn)
    await _answer(conn, "old", NAMED)
    await conn.execute("update answers set invalidated_at = now() where id = 'old'")
    assert (await recheck_answers(conn)).checked == 0


def test_the_command_is_wired() -> None:
    args = build_parser().parse_args(["answers", "recheck", "--apply"])
    assert args.apply is True
    assert args.func.__name__ == "cmd_answers_recheck"
