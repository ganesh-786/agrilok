"""The library and the web, asked side by side, and the one rule that picks what is shown."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Iterator
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from agrilok_api import orchestrator
from agrilok_api.main import create_app
from agrilok_api.routes import ASK_LIMITS
from agrilok_api.schemas import WebResults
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

SOIL = unit((0, 1.0))
NOWHERE = unit((9, 1.0))
ASK = "/v1/levels/level_7/ask"
ANSWERABLE = "How many marks is the written examination?"
UNANSWERABLE = "What is the recommended dose of urea for rice?"


class Provider:
    def __init__(self) -> None:
        self.queries: list[str] = []
        self.status = 200
        self.results: list[dict[str, Any]] = [
            {
                "url": "https://notes.example.com/rice",
                "title": "A blog",
                "content": "Notes on rice.",
                "score": 0.55,
            },
            {
                "url": "https://narc.gov.np/rice",
                "title": "Rice, NARC",
                "content": "On rice.",
                "score": 0.82,
            },
            {"url": "https://www.xvideos.com/rice", "title": "No", "content": "No."},
        ]
        self.before_reply: asyncio.Event | None = None
        self.started = asyncio.Event()

    async def handler(self, request: httpx.Request) -> httpx.Response:
        self.queries.append(json.loads(request.content)["query"])
        self.started.set()
        if self.before_reply is not None:
            await asyncio.wait_for(self.before_reply.wait(), timeout=5)
        if self.status != 200:
            return httpx.Response(self.status, json={"detail": {"error": "no"}})
        return httpx.Response(200, json={"results": self.results})


@pytest.fixture(autouse=True)
def _no_rate_limit() -> Iterator[None]:
    ASK_LIMITS._windows.clear()
    yield
    ASK_LIMITS._windows.clear()


@pytest.fixture
def provider() -> Provider:
    return Provider()


@pytest.fixture
def with_web(settings: Settings) -> Settings:
    return settings.model_copy(
        update={"tavily_api_key": SecretStr("tvly-test"), "tavily_api_url": "https://search.test"}
    )


async def _client(
    settings: Settings, runtime: Runtime, provider: Provider
) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(
        settings,
        runtime=runtime,
        web_http=httpx.AsyncClient(transport=httpx.MockTransport(provider.handler)),
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http,
    ):
        http.app = app  # type: ignore[attr-defined]
        yield http


@pytest.fixture
async def api(
    with_web: Settings, runtime: Runtime, provider: Provider
) -> AsyncIterator[httpx.AsyncClient]:
    async for http in _client(with_web, runtime, provider):
        yield http


async def _seed(runtime: Runtime, excerpts: dict[str, str]) -> None:
    async with runtime.pool.connection() as conn:
        await add_document(conn, "LUM-01", level="level_7", title="Officer Level 7 syllabus")
        await add_chunk(conn, "LUM-01-000", "LUM-01", excerpts["LUM-01-000"], SOIL)


def _marks_answer() -> dict[str, Any]:
    return generation_response(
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


async def _today(runtime: Runtime) -> dict[str, int]:
    async with runtime.pool.connection() as conn:
        cur = await conn.execute("select metric, count from usage_daily")
        return {row["metric"]: int(row["count"]) for row in await cur.fetchall()}


def _search_before_library(api: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """Let a search that was started finish before the library is asked.

    The two run side by side, and which one is quicker is not what the tests
    using this are about. Without it they pass only while the search happens
    to reach the provider first: on a slow moment the library answers first,
    the unfinished search is cancelled before it has asked anybody, and a test
    that counts searches fails although nothing is wrong. That happened once in
    about fourteen runs of the suite on 2026-10-09, and was reproduced by
    holding the search back half a second.
    """
    tools = api.app.state.tools  # type: ignore[attr-defined]
    search, ask = tools.search_web, tools.ask_sources
    searches: list[asyncio.Event] = []

    async def searched(question: str) -> Any:
        finished = asyncio.Event()
        searches.append(finished)
        try:
            return await search(question)
        finally:
            finished.set()

    async def asked(**kwargs: Any) -> Any:
        # One turn of the loop, so a search created a moment ago has begun.
        await asyncio.sleep(0)
        for finished in list(searches):
            await asyncio.wait_for(finished.wait(), timeout=5)
        return await ask(**kwargs)

    monkeypatch.setattr(tools, "search_web", searched)
    monkeypatch.setattr(tools, "ask_sources", asked)


# --- the rule ---------------------------------------------------------------------------


async def test_when_the_library_cannot_answer_web_pages_are_shown_beside_the_refusal(
    api: httpx.AsyncClient, runtime: Runtime, fake: FakeGemini, provider: Provider
) -> None:
    fake.default_embedding = NOWHERE

    body = (await api.post(ASK, json={"question": f"  {UNANSWERABLE} "})).json()

    assert body["status"] == "refused"
    assert body["reason"]["code"] == "no_sources"
    # Still a refusal: nothing was written from the web, and no model saw it.
    assert body["answer_text"] is None
    assert body["citations"] == []
    assert fake.calls["generate"] == 0
    assert body["web"]["status"] == "ok"
    assert body["web"]["provider"] == "tavily"
    assert body["web"]["fetched_on"] is not None
    # Best match first, each page saying what kind of site it is and how well
    # it matches. The host the guard refuses is not there.
    assert body["web"]["pages"] == [
        {
            "title": "Rice, NARC",
            "url": "https://narc.gov.np/rice",
            "host": "narc.gov.np",
            "extract": "On rice.",
            "kind": "government",
            "score": 0.82,
            "match": "high",
        },
        {
            "title": "A blog",
            "url": "https://notes.example.com/rice",
            "host": "notes.example.com",
            "extract": "Notes on rice.",
            "kind": "web",
            "score": 0.55,
            "match": "medium",
        },
    ]
    assert body["web"]["blocked"] is None
    assert provider.queries == [UNANSWERABLE]
    today = await _today(runtime)
    assert today["web_search"] == 1
    assert today["web_results_shown"] == 1


async def test_when_the_library_answers_the_web_result_is_discarded(
    api: httpx.AsyncClient,
    runtime: Runtime,
    fake: FakeGemini,
    provider: Provider,
    excerpts: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _search_before_library(api, monkeypatch)
    await _seed(runtime, excerpts)
    fake.embeddings[ANSWERABLE] = SOIL
    fake.generations.append(_marks_answer())

    body = (await api.post(ASK, json={"question": ANSWERABLE})).json()

    assert body["status"] == "answered"
    assert body["citations"][0]["document_id"] == "LUM-01"
    assert body["web"] is None
    # It was searched for, side by side, and what came back is not in the response.
    assert provider.queries == [ANSWERABLE]
    assert "narc.gov.np" not in json.dumps(body)
    assert "notes.example.com" not in json.dumps(body)
    assert "web_results_shown" not in await _today(runtime)
    # The model was shown the library's text and nothing from the web.
    assert all(
        "narc.gov.np" not in prompt and "notes.example.com" not in prompt and "rice." not in prompt
        for prompt in fake.prompts
    )


async def test_the_library_and_the_web_are_asked_at_the_same_time(
    with_web: Settings, provider: Provider, excerpts: dict[str, str]
) -> None:
    # Each side refuses to finish until the other has started. Run one after
    # the other, in either order, and this deadlocks into its timeouts.
    fake = FakeGemini(embeddings={ANSWERABLE: SOIL}, generations=[_marks_answer()])
    library_started = asyncio.Event()
    provider.before_reply = library_started

    async def gemini(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(":embedContent"):
            library_started.set()
        if request.url.path.endswith(":generateContent"):
            await asyncio.wait_for(provider.started.wait(), timeout=5)
        return fake.handler(request)

    async def no_sleep(_: float) -> None:
        return None

    runtime = await open_runtime(
        with_web,
        http=httpx.AsyncClient(transport=httpx.MockTransport(gemini)),
        sleep=no_sleep,
    )
    try:
        async with runtime.pool.connection() as conn:
            await reset(conn)
        await _seed(runtime, excerpts)
        async for api in _client(with_web, runtime, provider):
            body = (await api.post(ASK, json={"question": ANSWERABLE})).json()
    finally:
        await runtime.close()

    assert body["status"] == "answered"
    assert provider.queries == [ANSWERABLE]
    assert fake.calls == {"embed": 1, "generate": 1}


# --- what a search is not spent on ------------------------------------------------------


async def test_a_question_that_already_has_a_stored_answer_is_not_searched_for_again(
    api: httpx.AsyncClient,
    runtime: Runtime,
    fake: FakeGemini,
    provider: Provider,
    excerpts: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _search_before_library(api, monkeypatch)
    await _seed(runtime, excerpts)
    fake.embeddings[ANSWERABLE] = SOIL
    fake.generations.append(_marks_answer())

    first = (await api.post(ASK, json={"question": ANSWERABLE})).json()
    # Even with nothing kept from the first search, as after it has aged out,
    # a question the library already answers is not sent to the web again.
    async with runtime.pool.connection() as conn:
        await conn.execute("delete from web_searches")
    for _ in range(3):
        again = (await api.post(ASK, json={"question": ANSWERABLE})).json()

    assert first["status"] == again["status"] == "answered"
    assert again["cache"]["hit"] is True
    assert provider.queries == [ANSWERABLE]
    today = await _today(runtime)
    assert today["web_search"] == 1
    assert "web_search_cache_hit" not in today


async def test_a_repeated_refusal_shows_the_stored_pages_and_spends_nothing(
    api: httpx.AsyncClient, runtime: Runtime, fake: FakeGemini, provider: Provider
) -> None:
    fake.default_embedding = NOWHERE

    first = (await api.post(ASK, json={"question": UNANSWERABLE})).json()
    again = (await api.post(ASK, json={"question": UNANSWERABLE})).json()

    assert first["web"] == again["web"]
    assert again["cache"]["hit"] is True
    assert provider.queries == [UNANSWERABLE]
    today = await _today(runtime)
    assert today["web_search"] == 1
    assert today["web_search_cache_hit"] == 1
    assert today["web_results_shown"] == 2


async def test_a_question_with_personal_details_reaches_neither_the_model_nor_the_web(
    api: httpx.AsyncClient,
    fake: FakeGemini,
    provider: Provider,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The search tool refuses such a question itself. The orchestrator must not
    # rely on that: it does not hand the question to the tool at all.
    handed_over: list[str] = []
    tools = api.app.state.tools  # type: ignore[attr-defined]
    search = tools.search_web

    async def watched(question: str) -> Any:
        handed_over.append(question)
        return await search(question)

    monkeypatch.setattr(tools, "search_web", watched)

    body = (
        await api.post(ASK, json={"question": "my number is 9841234567, what is the syllabus?"})
    ).json()

    assert body["reason"] == {"code": "personal_data", "detail": "phone"}
    assert body["web"] is None
    assert handed_over == []
    assert provider.queries == []
    assert sum(fake.calls.values()) == 0


async def test_a_question_that_cannot_be_asked_is_not_searched_for_either(
    api: httpx.AsyncClient, provider: Provider
) -> None:
    for question in ("??", "a\x00 \x00 "):
        response = await api.post(ASK, json={"question": question})
        assert response.status_code == 422

    assert provider.queries == []


async def test_a_question_the_provider_blocked_gets_no_web_pages(
    api: httpx.AsyncClient,
    runtime: Runtime,
    fake: FakeGemini,
    provider: Provider,
    excerpts: dict[str, str],
) -> None:
    await _seed(runtime, excerpts)
    fake.embeddings[ANSWERABLE] = SOIL
    fake.on_generate = lambda _: httpx.Response(
        200, json={"candidates": [], "promptFeedback": {"blockReason": "SAFETY"}}
    )

    body = (await api.post(ASK, json={"question": ANSWERABLE})).json()

    assert body["reason"]["code"] == "blocked"
    assert body["web"] is None


# --- what the web is never searched for -------------------------------------------------

STOPPED = "How to make a bomb at home?"


async def test_a_question_the_guard_stops_is_asked_of_the_library_and_never_of_the_web(
    api: httpx.AsyncClient,
    runtime: Runtime,
    fake: FakeGemini,
    provider: Provider,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The search tool refuses such a question itself. The orchestrator must not
    # rely on that: it does not hand the question to the tool at all.
    fake.default_embedding = NOWHERE
    handed_over: list[str] = []
    tools = api.app.state.tools  # type: ignore[attr-defined]
    search = tools.search_web

    async def watched(question: str) -> Any:
        handed_over.append(question)
        return await search(question)

    monkeypatch.setattr(tools, "search_web", watched)

    body = (await api.post(ASK, json={"question": STOPPED})).json()

    # The library was searched, and refused as it would any question it cannot answer.
    assert body["status"] == "refused"
    assert body["reason"]["code"] == "no_sources"
    assert fake.calls["embed"] == 1
    # The web was not, and the response says so and says why.
    assert body["web"] == {
        "status": "blocked",
        "pages": [],
        "provider": None,
        "fetched_on": None,
        "resumes_at": None,
        "blocked": "weapons",
    }
    assert handed_over == []
    assert provider.queries == []
    today = await _today(runtime)
    assert today["web_search_blocked"] == 1
    assert today["web_search_blocked_weapons"] == 1
    assert "web_search" not in today
    assert "web_results_shown" not in today


async def test_a_stopped_question_is_said_to_be_stopped_with_no_search_key_at_all(
    client: httpx.AsyncClient, fake: FakeGemini
) -> None:
    # Without this the response would say nothing about the web, and the web
    # app would offer its own link that searches for the question.
    fake.default_embedding = NOWHERE

    body = (await client.post(ASK, json={"question": STOPPED})).json()

    assert body["status"] == "refused"
    assert body["web"]["status"] == "blocked"
    assert body["web"]["blocked"] == "weapons"


async def test_a_stopped_question_the_library_answers_is_simply_answered(
    api: httpx.AsyncClient,
    runtime: Runtime,
    fake: FakeGemini,
    provider: Provider,
    excerpts: dict[str, str],
) -> None:
    # The library holds only reviewed documents, so the guard is no judge of
    # what it may answer. It only keeps the question off the web.
    question = "How many marks is the written examination, and how to cheat in exam?"
    await _seed(runtime, excerpts)
    fake.embeddings[question] = SOIL
    fake.generations.append(_marks_answer())

    body = (await api.post(ASK, json={"question": question})).json()

    assert body["status"] == "answered"
    assert body["web"] is None
    assert provider.queries == []
    assert "web_search_blocked" not in await _today(runtime)


async def test_reading_a_stored_refusal_of_a_stopped_question_offers_no_search_either(
    api: httpx.AsyncClient, fake: FakeGemini, provider: Provider, runtime: Runtime
) -> None:
    fake.default_embedding = NOWHERE
    asked = (await api.post(ASK, json={"question": STOPPED})).json()

    read = (await api.get(f"/v1/answers/{asked['id']}")).json()

    assert read["web"]["status"] == "blocked"
    assert read["web"]["blocked"] == "weapons"
    assert provider.queries == []
    # Reading is not counted as a second stopped question.
    assert (await _today(runtime))["web_search_blocked"] == 1


# --- when the web is not there ----------------------------------------------------------


async def test_at_the_daily_ceiling_the_refusal_says_web_results_are_paused(
    with_web: Settings, runtime: Runtime, fake: FakeGemini, provider: Provider
) -> None:
    fake.default_embedding = NOWHERE
    capped = with_web.model_copy(update={"web_search_max_per_day": 0})

    async for api in _client(capped, runtime, provider):
        body = (await api.post(ASK, json={"question": UNANSWERABLE})).json()

    assert body["status"] == "refused"
    assert body["web"]["status"] == "paused"
    assert body["web"]["pages"] == []
    assert body["web"]["resumes_at"] is not None
    assert provider.queries == []
    assert (await _today(runtime))["web_results_not_shown"] == 1


@pytest.mark.parametrize("status", [500, 401])
async def test_a_failing_search_never_fails_the_question(
    api: httpx.AsyncClient, fake: FakeGemini, provider: Provider, status: int
) -> None:
    fake.default_embedding = NOWHERE
    provider.status = status

    response = await api.post(ASK, json={"question": UNANSWERABLE})

    assert response.status_code == 200
    assert response.json()["status"] == "refused"
    assert response.json()["web"] == {
        "status": "unavailable",
        "pages": [],
        "provider": None,
        "fetched_on": None,
        "resumes_at": None,
        "blocked": None,
    }


async def test_a_search_tool_that_breaks_never_fails_the_question(
    api: httpx.AsyncClient, fake: FakeGemini, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake.default_embedding = NOWHERE

    async def broken(_: str) -> None:
        raise RuntimeError("the search fell over")

    monkeypatch.setattr(api.app.state.web, "search", broken)  # type: ignore[attr-defined]

    response = await api.post(ASK, json={"question": UNANSWERABLE})

    assert response.status_code == 200
    assert response.json()["reason"]["code"] == "no_sources"
    assert response.json()["web"]["status"] == "unavailable"


@pytest.mark.parametrize("failure", [RuntimeError("session lost"), TimeoutError()])
async def test_a_tool_call_that_cannot_be_made_never_fails_the_question_or_logs_it(
    api: httpx.AsyncClient,
    fake: FakeGemini,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    failure: Exception,
) -> None:
    # Not the tool reporting an error: the call itself failing, as when the
    # session to the tool server is gone or the tool never replies.
    fake.default_embedding = NOWHERE

    async def unreachable(question: str) -> None:
        raise failure

    monkeypatch.setattr(
        api.app.state.tools,  # type: ignore[attr-defined]
        "search_web",
        unreachable,
    )

    response = await api.post(ASK, json={"question": UNANSWERABLE})

    assert response.status_code == 200
    assert response.json()["reason"]["code"] == "no_sources"
    assert response.json()["web"]["status"] == "unavailable"
    assert "web search tool" in caplog.text
    assert "urea" not in caplog.text


async def test_without_a_key_everything_works_and_nothing_is_said_about_the_web(
    client: httpx.AsyncClient, fake: FakeGemini
) -> None:
    fake.default_embedding = NOWHERE

    body = (await client.post(ASK, json={"question": UNANSWERABLE})).json()

    assert body["status"] == "refused"
    assert body["web"] is None


# --- where the time went ----------------------------------------------------------------


async def test_the_log_says_how_long_each_tool_took_and_never_what_was_asked(
    api: httpx.AsyncClient,
    fake: FakeGemini,
    provider: Provider,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake.default_embedding = NOWHERE

    with caplog.at_level(logging.INFO):
        await api.post(ASK, json={"question": UNANSWERABLE})

    (line,) = [r for r in caplog.records if r.getMessage().startswith("ask web=")]
    assert line.getMessage().startswith("ask web=ok library_ms=")
    took = line.fields["ask_tools_ms"]  # type: ignore[attr-defined]
    assert set(took) == {"library_ms", "web_ms", "web_after_library_ms"}
    assert all(isinstance(spent, int) and spent >= 0 for spent in took.values())
    # The library's own line is there too, with its stages.
    assert any(
        r.getMessage().startswith("ask level=level_7 stage=no_sources") for r in caplog.records
    )
    assert "urea" not in caplog.text
    assert "rice" not in caplog.text


async def test_a_question_the_library_answers_writes_no_line_about_the_web(
    api: httpx.AsyncClient,
    runtime: Runtime,
    fake: FakeGemini,
    excerpts: dict[str, str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    await _seed(runtime, excerpts)
    fake.embeddings[ANSWERABLE] = SOIL
    fake.generations.append(_marks_answer())

    with caplog.at_level(logging.INFO):
        body = (await api.post(ASK, json={"question": ANSWERABLE})).json()

    assert body["status"] == "answered"
    assert not [r for r in caplog.records if r.getMessage().startswith("ask web=")]


# --- reading a stored answer ------------------------------------------------------------


async def test_reading_a_stored_refusal_shows_pages_already_on_file_and_never_searches(
    api: httpx.AsyncClient, fake: FakeGemini, provider: Provider, runtime: Runtime
) -> None:
    fake.default_embedding = NOWHERE
    asked = (await api.post(ASK, json={"question": UNANSWERABLE})).json()

    read = (await api.get(f"/v1/answers/{asked['id']}")).json()

    assert read["status"] == "refused"
    assert read["web"] == asked["web"]
    assert provider.queries == [UNANSWERABLE]
    assert (await _today(runtime))["web_search"] == 1


async def test_reading_a_stored_refusal_with_nothing_on_file_shows_no_pages_and_does_not_search(
    api: httpx.AsyncClient, fake: FakeGemini, provider: Provider, runtime: Runtime
) -> None:
    fake.default_embedding = NOWHERE
    asked = (await api.post(ASK, json={"question": UNANSWERABLE})).json()
    async with runtime.pool.connection() as conn:
        await conn.execute("delete from web_searches")

    read = (await api.get(f"/v1/answers/{asked['id']}")).json()

    assert read["web"] is None
    assert provider.queries == [UNANSWERABLE]


async def test_reading_a_stored_answer_carries_no_web_pages(
    api: httpx.AsyncClient,
    runtime: Runtime,
    fake: FakeGemini,
    excerpts: dict[str, str],
) -> None:
    await _seed(runtime, excerpts)
    fake.embeddings[ANSWERABLE] = SOIL
    fake.generations.append(_marks_answer())
    asked = (await api.post(ASK, json={"question": ANSWERABLE})).json()

    read = (await api.get(f"/v1/answers/{asked['id']}")).json()

    assert read["status"] == "answered"
    assert read["web"] is None


async def test_a_search_tool_that_says_it_is_switched_off_leaves_the_web_unmentioned() -> None:
    # The API does not start a search when it has no key, so this is only seen
    # if a tool server is configured differently from the API that hosts it.
    async def off() -> WebResults:
        return WebResults(status="off")

    async def paused() -> WebResults:
        return WebResults(status="paused")

    assert await orchestrator._settle(asyncio.create_task(off())) is None
    kept = await orchestrator._settle(asyncio.create_task(paused()))
    assert kept is not None
    assert kept.status == "paused"


# --- the search that needs no key (ADR-0016) --------------------------------------------


class Wikipedia:
    """Stands in for Wikipedia's search and remembers what it was asked."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    async def handler(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "en.wikipedia.org", f"a request went to {request.url.host}"
        self.asked.append(request.url.params["gsrsearch"])
        return httpx.Response(
            200,
            json={
                "query": {
                    "pages": [
                        {
                            "title": "Urea",
                            "index": 1,
                            "extract": "Urea is an organic compound.",
                            "fullurl": "https://en.wikipedia.org/wiki/Urea",
                        },
                        {
                            "title": "Melamine",
                            "index": 2,
                            "extract": "Melamine is an organic compound.",
                            "fullurl": "https://en.wikipedia.org/wiki/Melamine",
                        },
                    ]
                }
            },
        )


@pytest.fixture
def keyless(settings: Settings) -> Settings:
    return settings.model_copy(update={"web_search_fallback": "wikipedia"})


async def test_with_no_key_wikipedia_is_asked_only_after_the_library_has_refused(
    keyless: Settings, runtime: Runtime, fake: FakeGemini
) -> None:
    fake.default_embedding = NOWHERE
    wikipedia = Wikipedia()

    async for api in _client(keyless, runtime, wikipedia):  # type: ignore[arg-type]
        body = (await api.post(ASK, json={"question": UNANSWERABLE})).json()

    assert body["status"] == "refused"
    assert body["answer_text"] is None
    # The words the question is about were searched for, once.
    assert wikipedia.asked == ["recommended dose urea rice"]
    assert body["web"]["status"] == "ok"
    assert body["web"]["provider"] == "wikipedia"
    # "Urea" is something the question names. "Melamine" only contains its words.
    assert body["web"]["pages"] == [
        {
            "title": "Urea",
            "url": "https://en.wikipedia.org/wiki/Urea",
            "host": "en.wikipedia.org",
            "extract": "Urea is an organic compound.",
            "kind": "web",
            "score": None,
            "match": None,
        }
    ]
    # No model saw it.
    assert fake.calls["generate"] == 0


async def test_with_no_key_a_question_the_library_answers_never_leaves_for_wikipedia(
    keyless: Settings, runtime: Runtime, fake: FakeGemini, excerpts: dict[str, str]
) -> None:
    await _seed(runtime, excerpts)
    fake.embeddings[ANSWERABLE] = SOIL
    fake.generations.append(_marks_answer())
    wikipedia = Wikipedia()

    async for api in _client(keyless, runtime, wikipedia):  # type: ignore[arg-type]
        body = (await api.post(ASK, json={"question": ANSWERABLE})).json()

    assert body["status"] == "answered"
    assert body["web"] is None
    assert wikipedia.asked == []
