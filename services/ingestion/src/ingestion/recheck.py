"""Re-run the support check over cached answers, and retire those it now withholds.

A cached answer is served again without being checked again: the cache keys a
stored answer to its question and its cited documents (cache._still_valid),
not to the version of the check that let it through. That is right while the
check stands still, and wrong the day it gets stricter. The rule added for
U-04 on 2026-11-28 withholds answers the older check passed, and every such
answer already in the cache would go on being served.

This closes that gap without a model call. Every stored answer keeps its
claims and quotes (`answers.support_check`), and the chunks it cites are in
the library, so the current check can be replayed on it exactly as the
pipeline runs it. An answer that now fails is invalidated, never edited or
deleted: the next student who asks gets a fresh pass through the pipeline,
and the row stays for the record with the reason it was retired.

Run it after any change to the check (`agrilok-ingest answers recheck`, then
again with `--apply`). It reads only answers still being served.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agrilok_core.cache import invalidate
from agrilok_core.db import Conn
from agrilok_core.support_check import SUPPORT_CHECK_VERSION, check_support


@dataclass(frozen=True)
class Recheck:
    answer_id: str
    question: str
    served: int
    # None when the answer passes the current check.
    reason: str | None


@dataclass(frozen=True)
class RecheckReport:
    checked: int
    failing: list[Recheck]
    # Answered rows with no stored claims: nothing to replay. The pipeline
    # always stores them, so any here predate the support check.
    unchecked: list[str]
    applied: bool


def _claims(stored: Any) -> list[dict[str, Any]]:
    if not isinstance(stored, list):
        return []
    return [
        {"claim": c.get("claim"), "source_id": c.get("source_id"), "quote": c.get("quote")}
        for c in stored
        if isinstance(c, dict)
    ]


async def recheck_answers(conn: Conn, *, apply: bool = False) -> RecheckReport:
    """Replay the current support check on every answer still being served.

    With `apply`, each one that now fails is invalidated. Without it, nothing
    is written: the report says what would be retired.
    """
    cur = await conn.execute(
        """
        select id, question, served_count, support_check
        from answers
        where status = 'answered' and invalidated_at is null
        order by served_count desc, created_at
        """
    )
    rows = await cur.fetchall()

    wanted = {c["source_id"] for r in rows for c in _claims(r["support_check"]) if c["source_id"]}
    chunks: dict[str, dict[str, Any]] = {}
    if wanted:
        cur = await conn.execute(
            """
            select c.id, c.text, d.title, d.province, d.service_groups
            from chunks c join documents d on d.id = c.document_id
            where c.id = any(%(ids)s)
            """,
            {"ids": sorted(wanted)},
        )
        chunks = {r["id"]: r for r in await cur.fetchall()}

    failing: list[Recheck] = []
    unchecked: list[str] = []
    for row in rows:
        claims = _claims(row["support_check"])
        if not claims:
            unchecked.append(row["id"])
            continue
        cited = {c["source_id"] for c in claims if c["source_id"] in chunks}
        # The same inputs the pipeline gives the check. A chunk that has left
        # the library is missing here, and the check then fails the claim
        # citing it ("which was not retrieved"), which is the safe direction.
        result = check_support(
            claims,
            {cid: chunks[cid]["text"] for cid in cited},
            question=row["question"],
            meta_by_id={
                cid: " ".join(
                    [
                        str(chunks[cid]["title"] or ""),
                        str(chunks[cid]["province"] or ""),
                        *[str(g) for g in chunks[cid]["service_groups"] or []],
                    ]
                )
                for cid in cited
            },
        )
        if not result.supported:
            failing.append(Recheck(row["id"], row["question"], row["served_count"], result.reason))

    if apply:
        for f in failing:
            await invalidate(
                conn, f.answer_id, f"support check {SUPPORT_CHECK_VERSION} withholds it: {f.reason}"
            )
    return RecheckReport(len(rows), failing, unchecked, apply)
