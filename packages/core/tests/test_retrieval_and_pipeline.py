"""Retrieval and the ask pipeline against a real Postgres, with a scripted fake model.

Each test proves one property from tests/README.md: levels never mix, the
review gate cannot be bypassed, refusals cost no generation call, a fabrication
is withheld, invented citations are refused, personal data never reaches the
model, quota exhaustion degrades visibly while the cache keeps serving, and a
cached answer dies when its source changes.
"""

from __future__ import annotations

import contextlib
import math
from collections.abc import AsyncIterator, Iterator
from typing import Any

import psycopg
import pytest
from pydantic import SecretStr

from agrilok_core.levels import ExamLevel
from agrilok_core.pipeline import Stage, ask
from agrilok_core.retrieval import Filters, retrieve
from agrilok_core.runtime import Runtime, open_runtime
from agrilok_core.settings import Settings
from agrilok_core.testing import (
    FakeGemini,
    add_chunk,
    add_document,
    generation_response,
    reset,
    unit,
)
from agrilok_infra.testing import admin_url, temporary_database

SOIL = unit((0, 1.0))
DATA = unit((1, 1.0))
FOOD = unit((2, 1.0))
ELSEWHERE = unit((5, 1.0))


@pytest.fixture(scope="session")
def db_url() -> Iterator[str]:
    server = admin_url()
    if server is None:
        pytest.skip("no Postgres reachable; start one with `agrilok-db start`")
    with temporary_database(server) as url:
        yield url


async def _no_sleep(_: float) -> None:
    return None


def _settings(db_url: str, **overrides: object) -> Settings:
    values: dict[str, object] = {
        "database_url": db_url,
        "gemini_api_key": SecretStr("test-key"),
        "gemini_generation_model": "lite-primary",
        "gemini_generation_fallbacks": "",
        "gemini_max_requests_per_minute": 6000,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


@pytest.fixture
def fake() -> FakeGemini:
    return FakeGemini()


@pytest.fixture
async def rt(db_url: str, fake: FakeGemini) -> AsyncIterator[Runtime]:
    runtime = await open_runtime(_settings(db_url), http=fake.client(), sleep=_no_sleep)
    async with runtime.pool.connection() as conn:
        await reset(conn)
    yield runtime
    await runtime.close()


async def _ids(rt: Runtime, level: ExamLevel, vector: list[float], **kw: str) -> set[str]:
    async with rt.pool.connection() as conn:
        result = await retrieve(
            conn,
            question="soil",
            query_vector=vector,
            filters=Filters(
                level=level, province=kw.get("province"), service_group=kw.get("group")
            ),
            top_k=10,
            min_score=0.55,
            keyword_min_score=0.45,
        )
    return {c.chunk_id for c in result.results}


# --- retrieval --------------------------------------------------------------------


async def test_level_4_and_level_7_never_mix(rt: Runtime) -> None:
    async with rt.pool.connection() as conn:
        await add_document(conn, "L7", level="level_7")
        await add_document(conn, "L4", level="level_4")
        await add_document(conn, "REF", level=None, doc_class="reference", province="federal")
        await add_chunk(conn, "L7-01-000", "L7", "Definition of soil", SOIL)
        await add_chunk(conn, "L4-01-000", "L4", "Definition of soil", SOIL)
        await add_chunk(conn, "REF-01-000", "REF", "Soil and land law", unit((0, 0.8), (2, 0.6)))

    assert await _ids(rt, ExamLevel.LEVEL_7, SOIL) == {"L7-01-000", "REF-01-000"}
    assert await _ids(rt, ExamLevel.LEVEL_4, SOIL) == {"L4-01-000", "REF-01-000"}


async def test_queued_and_superseded_documents_are_never_retrieved(rt: Runtime) -> None:
    async with rt.pool.connection() as conn:
        await add_document(conn, "QUEUED", admission="queued")
        await add_document(conn, "OLD", superseded=True)
        await add_document(conn, "OK")
        await add_chunk(conn, "QUEUED-01-000", "QUEUED", "Definition of soil", SOIL)
        await add_chunk(conn, "OLD-01-000", "OLD", "Definition of soil", SOIL)
        await add_chunk(conn, "OK-01-000", "OK", "Definition of soil", SOIL)

    assert await _ids(rt, ExamLevel.LEVEL_7, SOIL) == {"OK-01-000"}


async def test_province_and_group_filter_syllabi_but_not_reference_documents(rt: Runtime) -> None:
    async with rt.pool.connection() as conn:
        await add_document(conn, "LUM", province="lumbini", groups=["agronomy"])
        await add_document(conn, "FED", province="federal", groups=["veterinary"])
        await add_document(conn, "REF", level=None, doc_class="reference", province="federal")
        await add_chunk(conn, "LUM-01-000", "LUM", "Definition of soil", SOIL)
        await add_chunk(conn, "FED-01-000", "FED", "Definition of soil", SOIL)
        await add_chunk(conn, "REF-01-000", "REF", "Soil law", SOIL)

    lumbini = await _ids(rt, ExamLevel.LEVEL_7, SOIL, province="lumbini")
    veterinary = await _ids(rt, ExamLevel.LEVEL_7, SOIL, group="veterinary")
    assert lumbini == {"LUM-01-000", "REF-01-000"}
    assert veterinary == {"FED-01-000", "REF-01-000"}


async def test_a_strong_keyword_match_is_rescued_from_a_weak_vector_score(rt: Runtime) -> None:
    weak = unit((0, 0.5), (3, math.sqrt(0.75)))  # cosine 0.5 with SOIL
    async with rt.pool.connection() as conn:
        await add_document(conn, "D")
        await add_chunk(conn, "D-01-000", "D", "Seeds Act 2045 registration of varieties", weak)
        await add_chunk(conn, "D-01-001", "D", "Unrelated heading about fisheries", weak, index=1)
        result = await retrieve(
            conn,
            question="Seeds Act 2045",
            query_vector=SOIL,
            filters=Filters(level=ExamLevel.LEVEL_7),
            top_k=6,
            min_score=0.55,
            keyword_min_score=0.45,
        )
    assert [c.chunk_id for c in result.results] == ["D-01-000"]


async def test_keyword_matches_never_push_out_a_stronger_vector_match(rt: Runtime) -> None:
    # Golden set U-03: an English question about the Constitution. English
    # syllabus headings that merely mention "constitution" win the keyword
    # side; the Nepali Constitution text wins the vector side. The text that
    # actually answers must still reach the model.
    near = unit((0, 0.71), (4, math.sqrt(1 - 0.71**2)))
    heading = unit((0, 0.67), (5, math.sqrt(1 - 0.67**2)))
    async with rt.pool.connection() as conn:
        await add_document(conn, "REF", level=None, doc_class="reference", province="federal")
        await add_chunk(conn, "REF-01-031", "REF", "(१२) कृषि क्षेत्रमा लगानी अभिवृद्धि गर्दै", near)
        await add_document(conn, "SYL")
        for i in range(4):
            await add_chunk(
                conn,
                f"SYL-01-00{i}",
                "SYL",
                "4.1 Agriculture sector policy in the current constitution",
                heading,
                index=i,
            )
        result = await retrieve(
            conn,
            question="Which constitution policy covers the agriculture sector?",
            query_vector=SOIL,
            filters=Filters(level=ExamLevel.LEVEL_7),
            top_k=3,
            min_score=0.55,
            keyword_min_score=0.45,
        )
    assert result.results[0].chunk_id == "REF-01-031"


async def test_a_keyword_match_the_vector_side_never_proposed_is_judged_on_its_own_score(
    rt: Runtime,
) -> None:
    # The corpus has more close chunks than the vector side returns (20), so
    # the one chunk that names the Act is not among them. It can only be
    # judged if the keyword side reports its vector score, and until this test
    # no test had a corpus large enough for that to matter.
    weak = unit((0, 0.5), (3, math.sqrt(0.75)))  # cosine 0.5 with SOIL: below 0.55, above 0.45
    too_weak = unit((0, 0.3), (4, math.sqrt(0.91)))  # cosine 0.3: below both floors
    async with rt.pool.connection() as conn:
        await add_document(conn, "D")
        for i in range(24):
            close = unit((0, 0.95), (10 + i, math.sqrt(1 - 0.95**2)))
            await add_chunk(conn, f"D-01-{i:03d}", "D", "General soil heading", close, index=i)
        await add_chunk(conn, "D-01-100", "D", "Seeds Act 2045 registration", weak, index=100)
        await add_chunk(conn, "D-01-101", "D", "Seeds Act 2045 penalties", too_weak, index=101)
        result = await retrieve(
            conn,
            question="Seeds Act 2045",
            query_vector=SOIL,
            filters=Filters(level=ExamLevel.LEVEL_7),
            top_k=6,
            min_score=0.55,
            keyword_min_score=0.45,
        )
    chosen = {c.chunk_id: c for c in result.results}
    assert "D-01-100" in chosen, "an exact-term match with a fair vector score is rescued"
    assert chosen["D-01-100"].vector_rank is None, "the vector side did not propose it"
    assert chosen["D-01-100"].similarity == pytest.approx(0.5, abs=1e-6)
    assert "D-01-101" not in chosen, "a keyword match alone is never enough"
    assert len(result.results) == 6


# --- the ask pipeline ---------------------------------------------------------------


async def test_nothing_relevant_refuses_without_calling_the_model(
    rt: Runtime, fake: FakeGemini
) -> None:
    async with rt.pool.connection() as conn:
        await add_document(conn, "D")
        await add_chunk(conn, "D-01-000", "D", "Definition of soil", SOIL)
    fake.embeddings["What is the capital of Nepal?"] = ELSEWHERE

    first = await ask(rt, question="What is the capital of Nepal?", level=ExamLevel.LEVEL_7)
    again = await ask(rt, question="what is the capital of nepal", level=ExamLevel.LEVEL_7)

    assert first.stage is Stage.NO_SOURCES
    assert first.answer_text is None
    assert fake.calls["generate"] == 0
    assert again.cache.hit
    assert again.cache.kind == "exact"
    assert fake.calls["embed"] == 1  # the repeat cost nothing at all


async def test_pp01_fabrication_is_withheld(
    rt: Runtime, fake: FakeGemini, excerpts: dict[str, str]
) -> None:
    question = "Crop cutting data sent by local levels is what kind of data for the province?"
    async with rt.pool.connection() as conn:
        await add_document(conn, "LUM-03", level="level_4")
        await add_chunk(conn, "LUM-03-011", "LUM-03", excerpts["LUM-03-011"], DATA)
    fake.embeddings[question] = DATA
    fake.generations.append(
        generation_response(
            {
                "sufficient": True,
                "answer": "Crop cutting data is secondary data for the province [LUM-03-011].",
                "claims": [
                    {
                        "claim": "Crop cutting data is secondary data for the province.",
                        "source_id": "LUM-03-011",
                        "quote": "6.9. प्राथनमक तथ्यािंक (Primary data) र सहायक तथ्यािंक "
                        "(Secondary data) को पररचय तथा श्रोतहरु एविं\n\nतथ्यािंक सिंकलन गदाग "
                        "ध्यान द्वदन\n\nु\n\nपने क\n\nु\n\nराहरु\n\n6.10. िाली कटानी "
                        "(Crop Cutting) र यसको महत्व",
                    }
                ],
            }
        )
    )

    result = await ask(rt, question=question, level=ExamLevel.LEVEL_4)

    assert result.status == "refused"
    assert result.stage is Stage.SUPPORT_CHECK
    assert result.answer_text is None
    assert result.withheld_answer is not None  # kept for a reviewer, never shown


async def test_a_supported_answer_is_numbered_cached_and_reused(
    rt: Runtime, fake: FakeGemini, excerpts: dict[str, str]
) -> None:
    question = "How many marks is the written examination?"
    paraphrase = "What are the full marks of the written exam?"
    async with rt.pool.connection() as conn:
        await add_document(conn, "LUM-01")
        await add_chunk(conn, "LUM-01-000", "LUM-01", excerpts["LUM-01-000"], SOIL)
    fake.embeddings[question] = SOIL
    fake.embeddings[paraphrase] = unit((0, 0.99), (9, math.sqrt(1 - 0.99**2)))
    fake.generations.append(
        generation_response(
            {
                "sufficient": True,
                "answer": "The written examination carries 200 marks [LUM-01-000].",
                "claims": [
                    {
                        "claim": "The written examination carries 200 marks.",
                        "source_id": "LUM-01-000",
                        "quote": "प्रथम चरण :- नलम्खत परीक्षा (Written Examination) प\n\nू\n\n"
                        "णागङ्क :- 200",
                    }
                ],
            }
        )
    )

    first = await ask(rt, question=question, level=ExamLevel.LEVEL_7)
    exact = await ask(rt, question=question, level=ExamLevel.LEVEL_7)
    similar = await ask(rt, question=paraphrase, level=ExamLevel.LEVEL_7)

    assert first.status == "answered"
    assert first.answer_text == "The written examination carries 200 marks [1]."
    assert first.citations[0]["document_id"] == "LUM-01"
    assert first.citations[0]["quotes"]
    assert first.review_state == "ai_assisted_pending_review"
    assert exact.cache.kind == "exact"
    assert similar.cache.kind == "similar"
    assert similar.cache.matched_question == question
    assert fake.calls["generate"] == 1


async def test_the_same_question_at_the_other_level_is_not_served_from_cache(
    rt: Runtime, fake: FakeGemini
) -> None:
    async with rt.pool.connection() as conn:
        await add_document(conn, "D")
        await add_chunk(conn, "D-01-000", "D", "Definition of soil", SOIL)
    fake.default_embedding = ELSEWHERE
    await ask(rt, question="Define soil please", level=ExamLevel.LEVEL_7)
    other_level = await ask(rt, question="Define soil please", level=ExamLevel.LEVEL_4)
    assert not other_level.cache.hit


async def test_an_invented_citation_is_refused(
    rt: Runtime, fake: FakeGemini, excerpts: dict[str, str]
) -> None:
    question = "How many marks is the written examination?"
    async with rt.pool.connection() as conn:
        await add_document(conn, "LUM-01")
        await add_chunk(conn, "LUM-01-000", "LUM-01", excerpts["LUM-01-000"], SOIL)
    fake.embeddings[question] = SOIL
    fake.generations.append(
        generation_response(
            {
                "sufficient": True,
                "answer": "It carries 200 marks [LUM-01-000] as stated in [FED-09-004].",
                "claims": [
                    {
                        "claim": "It carries 200 marks.",
                        "source_id": "LUM-01-000",
                        "quote": "नलम्खत परीक्षा (Written Examination) प\n\nू\n\nणागङ्क :- 200",
                    }
                ],
            }
        )
    )
    result = await ask(rt, question=question, level=ExamLevel.LEVEL_7)
    assert result.stage is Stage.SUPPORT_CHECK
    assert "FED-09-004" in (result.detail or "")


async def test_personal_data_never_reaches_the_model(rt: Runtime, fake: FakeGemini) -> None:
    result = await ask(
        rt, question="My number is 9841234567, what is IPM?", level=ExamLevel.LEVEL_7
    )
    assert result.stage is Stage.PERSONAL_DATA
    assert sum(fake.calls.values()) == 0


async def test_quota_exhaustion_degrades_visibly_and_the_cache_keeps_serving(
    db_url: str, fake: FakeGemini, excerpts: dict[str, str]
) -> None:
    runtime = await open_runtime(
        _settings(db_url, gemini_max_requests_per_day=1), http=fake.client(), sleep=_no_sleep
    )
    try:
        async with runtime.pool.connection() as conn:
            await reset(conn)
            await add_document(conn, "LUM-01")
            await add_chunk(conn, "LUM-01-000", "LUM-01", excerpts["LUM-01-000"], SOIL)
        fake.embeddings["Written exam marks?"] = SOIL
        # Relevant to the chunk, but not close enough to the first question to
        # be served from the near-duplicate cache, so it needs a live call.
        fake.embeddings["Group test marks?"] = unit((0, 0.9), (7, math.sqrt(0.19)))
        fake.generations.append(
            generation_response(
                {
                    "sufficient": True,
                    "answer": "The written examination carries 200 marks [LUM-01-000].",
                    "claims": [
                        {
                            "claim": "The written examination carries 200 marks.",
                            "source_id": "LUM-01-000",
                            "quote": "नलम्खत परीक्षा (Written Examination) प\n\nू\n\nणागङ्क :- 200",
                        }
                    ],
                }
            )
        )
        answered = await ask(runtime, question="Written exam marks?", level=ExamLevel.LEVEL_7)
        blocked = await ask(runtime, question="Group test marks?", level=ExamLevel.LEVEL_7)
        cached = await ask(runtime, question="Written exam marks?", level=ExamLevel.LEVEL_7)
    finally:
        await runtime.close()

    assert answered.status == "answered"
    assert blocked.stage is Stage.QUOTA
    assert blocked.quota_resets_at is not None
    assert cached.status == "answered"
    assert cached.cache.hit


async def test_a_cached_answer_dies_when_its_source_changes(
    rt: Runtime, fake: FakeGemini, excerpts: dict[str, str]
) -> None:
    question = "How many marks is the written examination?"
    async with rt.pool.connection() as conn:
        await add_document(conn, "LUM-01")
        await add_chunk(conn, "LUM-01-000", "LUM-01", excerpts["LUM-01-000"], SOIL)
    fake.embeddings[question] = SOIL
    reply = generation_response(
        {
            "sufficient": True,
            "answer": "The written examination carries 200 marks [LUM-01-000].",
            "claims": [
                {
                    "claim": "The written examination carries 200 marks.",
                    "source_id": "LUM-01-000",
                    "quote": "नलम्खत परीक्षा (Written Examination) प\n\nू\n\nणागङ्क :- 200",
                }
            ],
        }
    )
    fake.generations.extend([reply, reply])
    await ask(rt, question=question, level=ExamLevel.LEVEL_7)
    async with rt.pool.connection() as conn:
        await conn.execute("update documents set checksum = %s where id = 'LUM-01'", ("f" * 64,))
    after_change = await ask(rt, question=question, level=ExamLevel.LEVEL_7)

    assert not after_change.cache.hit
    assert fake.calls["generate"] == 2


async def test_a_refusal_from_an_older_support_check_is_judged_again(
    rt: Runtime, fake: FakeGemini, excerpts: dict[str, str]
) -> None:
    # A fix to the check must reach a student who already asked. On 2026-09-27
    # a corrected check could not: the stored refusal kept being served.
    question = "How many marks is the written examination?"
    async with rt.pool.connection() as conn:
        await add_document(conn, "LUM-01")
        await add_chunk(conn, "LUM-01-000", "LUM-01", excerpts["LUM-01-000"], SOIL)
    fake.embeddings[question] = SOIL
    unsure = generation_response({"sufficient": False, "answer": "", "claims": []})
    fake.generations.extend([unsure, unsure])

    first = await ask(rt, question=question, level=ExamLevel.LEVEL_7)
    same_check = await ask(rt, question=question, level=ExamLevel.LEVEL_7)
    async with rt.pool.connection() as conn:
        await conn.execute("update answers set check_version = 'an-older-check'")
    changed_check = await ask(rt, question=question, level=ExamLevel.LEVEL_7)

    assert first.stage is Stage.MODEL_INSUFFICIENT
    assert same_check.cache.hit
    assert not changed_check.cache.hit
    assert fake.calls["generate"] == 2


async def test_nul_characters_in_a_models_quote_do_not_break_storage(
    rt: Runtime, fake: FakeGemini, excerpts: dict[str, str]
) -> None:
    # Copying damaged Devanagari, the model sometimes writes U+0000 inside a
    # quote. Postgres rejects NUL in text and JSONB, so saving used to crash.
    question = "How many marks is the written examination?"
    async with rt.pool.connection() as conn:
        await add_document(conn, "LUM-01")
        await add_chunk(conn, "LUM-01-000", "LUM-01", excerpts["LUM-01-000"], SOIL)
    fake.embeddings[question] = SOIL
    fake.generations.append(
        generation_response(
            {
                "sufficient": True,
                "answer": "The written examination carries 200 marks [LUM-01-000].",
                "claims": [
                    {
                        "claim": "The written examination carries 200 marks.",
                        "source_id": "LUM-01-000",
                        "quote": "नलम्खत परीक्षा (Written Examination) प\x00ू\x00णागङ्क :- 200",
                    }
                ],
            }
        )
    )
    result = await ask(rt, question=question, level=ExamLevel.LEVEL_7)
    assert result.status == "answered"
    assert result.answer_id is not None
    assert all("\x00" not in q for q in result.citations[0]["quotes"])


# --- speed, the time budget, and what is measured ----------------------------------

MARKS_QUESTION = "How many marks is the written examination?"


def _marks_answer(usage: dict[str, int] | None = None) -> dict[str, object]:
    reply = generation_response(
        {
            "sufficient": True,
            "answer": "The written examination carries 200 marks [LUM-01-000].",
            "claims": [
                {
                    "claim": "The written examination carries 200 marks.",
                    "source_id": "LUM-01-000",
                    "quote": "नलम्खत परीक्षा (Written Examination) प\n\nू\n\nणागङ्क :- 200",
                }
            ],
        }
    )
    if usage is not None:
        reply["usageMetadata"] = usage
    return reply


async def _marks_corpus(rt: Runtime, fake: FakeGemini, excerpts: dict[str, str]) -> None:
    async with rt.pool.connection() as conn:
        await add_document(conn, "LUM-01")
        await add_chunk(conn, "LUM-01-000", "LUM-01", excerpts["LUM-01-000"], SOIL)
    fake.embeddings[MARKS_QUESTION] = SOIL


async def _today(rt: Runtime) -> dict[str, int]:
    async with rt.pool.connection() as conn:
        cur = await conn.execute("select metric, count from usage_daily")
        return {row["metric"]: int(row["count"]) for row in await cur.fetchall()}


async def test_a_lone_question_is_not_held_back_by_our_own_limiter(
    db_url: str, fake: FakeGemini, excerpts: dict[str, str]
) -> None:
    # At the default ceiling of 10 a minute, requests used to be spaced six
    # seconds apart, so every new question waited six seconds between its
    # embedding and its generation with nobody else in the queue.
    waits: list[float] = []

    async def recording_sleep(seconds: float) -> None:
        waits.append(seconds)

    runtime = await open_runtime(
        _settings(db_url, gemini_max_requests_per_minute=10),
        http=fake.client(),
        sleep=recording_sleep,
    )
    try:
        async with runtime.pool.connection() as conn:
            await reset(conn)
        await _marks_corpus(runtime, fake, excerpts)
        fake.generations.append(_marks_answer())
        result = await ask(runtime, question=MARKS_QUESTION, level=ExamLevel.LEVEL_7)
    finally:
        await runtime.close()

    assert result.status == "answered"
    assert fake.calls == {"embed": 1, "generate": 1}
    assert waits == []
    assert "wait" not in result.timings


async def test_a_question_out_of_time_is_unavailable_spends_nothing_and_is_not_cached(
    db_url: str, fake: FakeGemini, excerpts: dict[str, str]
) -> None:
    # A budget too small for even one request. The question must end as
    # "unavailable" at once, with no call made, no quota reserved and nothing
    # stored: an outage says nothing about the question.
    runtime = await open_runtime(
        _settings(db_url, ask_deadline_seconds=0.2), http=fake.client(), sleep=_no_sleep
    )
    try:
        async with runtime.pool.connection() as conn:
            await reset(conn)
        await _marks_corpus(runtime, fake, excerpts)
        result = await ask(runtime, question=MARKS_QUESTION, level=ExamLevel.LEVEL_7)
        async with runtime.pool.connection() as conn:
            stored = await (await conn.execute("select count(*) as n from answers")).fetchone()
            reserved = await (
                await conn.execute("select count(*) as n from quota_usage")
            ).fetchone()
        today = await _today(runtime)
    finally:
        await runtime.close()

    assert result.stage is Stage.UNAVAILABLE
    assert result.detail == "this took too long; please try again"
    assert sum(fake.calls.values()) == 0
    assert stored == {"n": 0}
    assert reserved == {"n": 0}
    assert today["refused_unavailable"] == 1


async def test_every_question_is_timed_and_costed_without_keeping_its_words(
    rt: Runtime, fake: FakeGemini, excerpts: dict[str, str]
) -> None:
    await _marks_corpus(rt, fake, excerpts)
    fake.generations.append(_marks_answer({"promptTokenCount": 5200, "candidatesTokenCount": 640}))

    live = await ask(rt, question=MARKS_QUESTION, level=ExamLevel.LEVEL_7)
    hit = await ask(rt, question=MARKS_QUESTION, level=ExamLevel.LEVEL_7)
    today = await _today(rt)

    assert set(live.timings) == {"cache", "embed", "search", "generate", "check", "total"}
    assert set(hit.timings) == {"cache", "total"}, "a cached answer does none of the other work"
    assert live.usage == {
        "tokens.generate.prompt": 5200,
        "tokens.generate.output": 640,
        "attempts.embed": 1,
        "attempts.generate": 1,
    }
    assert hit.usage == {}
    # The same numbers, as counts for the day.
    assert today["tokens.generate.prompt"] == 5200
    assert today["attempts.generate"] == 1
    assert today["ask"] == 2
    assert today["answered"] == 1
    assert today["cache_hit_exact"] == 1
    assert sum(n for m, n in today.items() if m.startswith("ms.total_live.")) == 1
    assert sum(n for m, n in today.items() if m.startswith("ms.total_exact.")) == 1
    # Nothing recorded names the question.
    words = {w.lower().strip("?") for w in MARKS_QUESTION.split()}
    assert not any(w in metric.lower().split(".") for metric in today for w in words)


async def test_a_refusal_for_personal_data_is_counted_but_leaves_no_trace_of_the_question(
    rt: Runtime, caplog: pytest.LogCaptureFixture
) -> None:
    question = "My number is 9841234567, what is IPM?"
    with caplog.at_level("INFO", logger="agrilok_core.pipeline"):
        result = await ask(rt, question=question, level=ExamLevel.LEVEL_7)
    today = await _today(rt)

    assert result.stage is Stage.PERSONAL_DATA
    assert today["ask"] == 1
    assert today["refused_personal_data"] == 1
    logged = " ".join(record.getMessage() for record in caplog.records)
    assert "q=-" in logged
    assert "9841234567" not in logged


async def test_a_cached_answer_shows_todays_review_state_and_counts_the_serve(
    rt: Runtime, fake: FakeGemini, excerpts: dict[str, str]
) -> None:
    await _marks_corpus(rt, fake, excerpts)
    fake.generations.append(_marks_answer())
    first = await ask(rt, question=MARKS_QUESTION, level=ExamLevel.LEVEL_7)
    async with rt.pool.connection() as conn:
        await conn.execute(
            "update chunks set review_state = 'verified', reviewed_by = '@reviewer', "
            "reviewed_at = now(), self_review = false where id = 'LUM-01-000'"
        )

    again = await ask(rt, question=MARKS_QUESTION, level=ExamLevel.LEVEL_7)
    third = await ask(rt, question=MARKS_QUESTION, level=ExamLevel.LEVEL_7)

    assert first.citations[0]["review_state"] == "ai_assisted_pending_review"
    assert again.citations[0]["review_state"] == "verified"
    assert (again.cache.served_count, third.cache.served_count) == (2, 3)


class _Trips:
    """Counts the times the pipeline waits on the database.

    A batch (db.fetch_together) is one wait however many statements it holds;
    a statement outside a batch is one wait each. This counts both, which is
    what a network between the API and the database charges for.
    """

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.count = 0
        self._depth = 0
        execute = psycopg.AsyncConnection.execute
        pipeline = psycopg.AsyncConnection.pipeline
        trips = self

        async def counting_execute(conn: Any, *args: Any, **kwargs: Any) -> Any:
            if trips._depth == 0:
                trips.count += 1
            return await execute(conn, *args, **kwargs)

        @contextlib.asynccontextmanager
        async def counting_pipeline(conn: Any) -> AsyncIterator[Any]:
            trips._depth += 1
            try:
                async with pipeline(conn) as batch:
                    yield batch
            finally:
                trips._depth -= 1
                trips.count += 1

        monkeypatch.setattr(psycopg.AsyncConnection, "execute", counting_execute)
        monkeypatch.setattr(psycopg.AsyncConnection, "pipeline", counting_pipeline)

    def reset(self) -> None:
        self.count = 0


async def test_a_question_waits_on_the_database_as_few_times_as_it_must(
    rt: Runtime, fake: FakeGemini, excerpts: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Measured before this was batched: 13 waits for a new answered question
    # and 6 to 7 for a cached one. These are ceilings, so adding a statement
    # that travels alone fails here and has to be argued for.
    await _marks_corpus(rt, fake, excerpts)
    fake.generations.append(_marks_answer())
    trips = _Trips(monkeypatch)

    live = await ask(rt, question=MARKS_QUESTION, level=ExamLevel.LEVEL_7)
    live_trips = trips.count
    trips.reset()
    hit = await ask(rt, question=MARKS_QUESTION, level=ExamLevel.LEVEL_7)
    hit_trips = trips.count

    assert live.status == "answered"
    assert hit.cache.kind == "exact"
    # count and look up; reserve the embedding; near-duplicate cache; both
    # sides of retrieval; chunk details; reserve the generation; count and store.
    assert live_trips <= 7
    # count and look up; are the cited documents unchanged; record the serve.
    assert hit_trips <= 3


# --- The pool after a freeze -------------------------------------------------------


async def test_a_connection_that_died_while_idle_is_never_handed_out(
    rt: Runtime, db_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Idle for longer than the limit, without waiting for it.
    monkeypatch.setattr("agrilok_core.db.IDLE_CHECK_SECONDS", 0.0)
    # What a host that freezes an idle container does to the pool's connections.
    async with rt.pool.connection() as conn:
        await conn.execute("select 1")
    with psycopg.connect(db_url, autocommit=True) as other:
        other.execute(
            "select pg_terminate_backend(pid) from pg_stat_activity "
            "where datname = current_database() and pid <> pg_backend_pid()"
        )
    async with rt.pool.connection() as conn:
        cur = await conn.execute("select 1 as one")
        assert await cur.fetchone() == {"one": 1}
