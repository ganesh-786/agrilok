"""Which questions the library could not answer, and how often they were asked.

A refusal is the designed behaviour when the library does not hold an answer
(ADR-0003), and the only cure is a better library. This reads the refusals the
pipeline has already stored and puts the most asked first, so the next
official document to add is chosen by what students ask and not by guesswork.

Nothing new is recorded for it. Every figure comes from the `answers` table,
which already keeps a refused question so that it is not sent to the model
twice. A question refused for carrying personal details is never stored
(pipeline.CACHEABLE_STAGES), so it cannot appear here. The report is for the
maintainer's terminal: it prints question text and is not served by the API.

What the numbers are, and are not:

- A question is one wording in one exam (level, province, group), as the
  exact cache sees it. A near-duplicate served from the semantic cache counts
  towards the question it matched.
- "Asked" is how many times it was served, across every stored row of it.
  That is servings, not people: nothing here knows who asked. A question the
  maintainer pre-generated does not count its own creation.
- A question is a gap only while its latest stored result is a refusal. Once
  the library answers it, it leaves the list without anyone removing it.
- A refusal was judged against the library as it then was. When the library
  has changed since, the gap is marked `stale`: nobody has asked again, so
  nobody knows yet whether it would still be refused.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from agrilok_core.db import Conn
from agrilok_core.levels import ExamLevel

# Why the library fell short. A new document can fix the first two.
NOT_FOUND = "no_sources"  # nothing close enough was retrieved
NOT_EXPLAINED = "model_insufficient"  # text was retrieved, and it did not say
WITHHELD = "support_check"  # an answer was drafted and the check stopped it
BLOCKED = "blocked"  # the provider would not answer the question at all

COVERAGE_STAGES = (NOT_FOUND, NOT_EXPLAINED)
STAGES = (NOT_FOUND, NOT_EXPLAINED, WITHHELD, BLOCKED)
LEVELS = tuple(level.value for level in ExamLevel)


@dataclass(frozen=True)
class Nearest:
    """The closest document retrieval reached for a refused question."""

    document_id: str
    title: str | None
    similarity: float | None


@dataclass(frozen=True)
class Gap:
    answer_id: str  # the latest stored row, for `agrilok-ingest answers show`
    question: str
    level: str
    province: str | None
    service_group: str | None
    stage: str
    asked: int
    last_asked: datetime
    nearest: Nearest | None
    # Refused before the library last changed, and not asked again since.
    stale: bool


@dataclass(frozen=True)
class Total:
    level: str
    service_group: str | None
    stage: str
    questions: int
    asked: int


@dataclass(frozen=True)
class GapReport:
    corpus_revision: int
    gaps: list[Gap]  # every gap that matched, most asked first

    @property
    def asked(self) -> int:
        return sum(g.asked for g in self.gaps)

    @property
    def stale(self) -> int:
        return sum(1 for g in self.gaps if g.stale)

    def totals(self) -> list[Total]:
        """Questions and servings per exam level, service group and reason."""
        questions: Counter[tuple[str, str | None, str]] = Counter()
        asked: Counter[tuple[str, str | None, str]] = Counter()
        for g in self.gaps:
            key = (g.level, g.service_group, g.stage)
            questions[key] += 1
            asked[key] += g.asked
        return [
            Total(level, group, stage, questions[(level, group, stage)], count)
            for (level, group, stage), count in sorted(
                asked.items(), key=lambda item: (-item[1], item[0][0], item[0][1] or "", item[0][2])
            )
        ]


def _nearest(consulted: Any) -> Nearest | None:
    """The consulted document with the highest similarity, if any was recorded."""
    entries = [e for e in consulted or [] if isinstance(e, dict) and e.get("document_id")]
    if not entries:
        return None
    best = max(
        entries,
        key=lambda e: e["similarity"] if isinstance(e.get("similarity"), int | float) else -1.0,
    )
    similarity = best.get("similarity")
    return Nearest(
        document_id=str(best["document_id"]),
        title=best.get("title"),
        similarity=float(similarity) if isinstance(similarity, int | float) else None,
    )


# The latest row decides whether a question is still a gap; every row counts
# towards how often it was asked. An invalidated row is still history: a
# refusal withdrawn when the library changed was asked all the same.
_GAPS_SQL = """
with latest as (
    select distinct on (question_hash)
        question_hash, id, question, exam_level, province, service_group,
        status, refusal_stage, consulted, corpus_revision
    from answers
    order by question_hash, created_at desc, id desc
),
asked as (
    select
        question_hash,
        sum(served_count - case when origin = 'pregenerated' then 1 else 0 end) as asked,
        max(last_served_at) as last_asked
    from answers
    group by question_hash
)
select l.id, l.question, l.exam_level, l.province, l.service_group, l.refusal_stage,
       l.consulted, l.corpus_revision, a.asked, a.last_asked
from latest l
join asked a using (question_hash)
where l.status = 'refused'
  and l.refusal_stage = any(%(stages)s)
  and (%(level)s::text is null or l.exam_level = %(level)s)
  and a.asked >= %(min_asked)s
order by a.asked desc, a.last_asked desc, l.id
"""


async def find_gaps(
    conn: Conn,
    *,
    stages: Sequence[str] = COVERAGE_STAGES,
    level: ExamLevel | str | None = None,
    min_asked: int = 1,
) -> GapReport:
    """Every question whose latest stored result is a refusal for one of `stages`.

    Level 4 and Level 7 are never merged: a question asked in both is two
    gaps, and `level` narrows the report to one exam.
    """
    unknown = sorted(set(stages) - set(STAGES))
    if unknown:
        raise ValueError(f"unknown refusal stage: {', '.join(unknown)}")
    # ExamLevel() refuses anything that is not one of the two exams.
    exam = ExamLevel(level) if level is not None else None
    cur = await conn.execute("select revision from corpus_state where id = 1")
    state = await cur.fetchone()
    revision = int(state["revision"]) if state else 0
    cur = await conn.execute(
        _GAPS_SQL,
        {
            "stages": list(stages),
            "level": exam.value if exam else None,
            "min_asked": min_asked,
        },
    )
    gaps = [
        Gap(
            answer_id=row["id"],
            question=row["question"],
            level=row["exam_level"],
            province=row["province"],
            service_group=row["service_group"],
            stage=row["refusal_stage"],
            asked=int(row["asked"]),
            last_asked=row["last_asked"],
            nearest=_nearest(row["consulted"]),
            stale=int(row["corpus_revision"]) != revision,
        )
        for row in await cur.fetchall()
    ]
    return GapReport(corpus_revision=revision, gaps=gaps)
