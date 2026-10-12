"""The search that needs no key: when Wikipedia is asked, what for, and what is kept (ADR-0016)."""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from agrilok_api.tools.web_search import (
    BlockedQuestionError,
    PersonalDetailsError,
    WebSearch,
    any_of,
    content_words,
    named_in,
)
from agrilok_core.runtime import Runtime
from agrilok_core.text import question_key

EN = "en.wikipedia.org"
NE = "ne.wikipedia.org"


def article(title: str, opening: str, place: int, host: str = EN) -> dict[str, Any]:
    """One page as Wikipedia's API lists it."""
    return {
        "pageid": 1000 + place,
        "ns": 0,
        "title": title,
        "index": place,
        "extract": opening,
        "fullurl": f"https://{host}/wiki/{title.replace(' ', '_')}",
    }


TRUMP = [
    # Listed by page id, as the API does, not by the place the search gave each.
    article("Trump family", "The Trump family is a wealthy American family.", 3),
    article("Donald Trump Jr.", "Donald John Trump Jr. is an American businessman.", 2),
    article("Donald Trump", "Donald John Trump is an American politician.", 1),
    article("Mug shot of Donald Trump", "On August 24, 2023, a mug shot was taken.", 4),
]


class Web:
    """Stands in for both searches and remembers what each was asked."""

    def __init__(self) -> None:
        self.tavily: list[dict[str, Any]] = []
        self.tavily_status = 200
        self.tavily_results: list[dict[str, Any]] = [
            {"url": "https://narc.gov.np/x", "title": "A page", "content": "Text.", "score": 0.9}
        ]
        self.wikipedia: list[httpx.Request] = []
        self.wiki_status = 200
        self.wiki_pages: list[dict[str, Any]] | None = list(TRUMP)
        # Pages for one particular search, by the words it was asked with.
        self.wiki_pages_for: dict[str, list[dict[str, Any]]] = {}
        # Statuses for the requests in turn, before `wiki_status` applies.
        self.wiki_statuses: list[int] = []
        self.wiki_error: dict[str, Any] | None = None
        self.wiki_raw: bytes | None = None
        self.wiki_fail: Exception | None = None
        self.wiki_delay = 0.0
        self._in_flight = 0
        self.most_at_once = 0

    async def handler(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host == "search.test":
            self.tavily.append(json.loads(request.content))
            if self.tavily_status != 200:
                return httpx.Response(self.tavily_status, json={"detail": {"error": "no"}})
            return httpx.Response(200, json={"results": self.tavily_results})
        # Anywhere else is a request that should never have been made.
        assert host in (EN, NE), f"a request went to {host}"
        self.wikipedia.append(request)
        self._in_flight += 1
        self.most_at_once = max(self.most_at_once, self._in_flight)
        try:
            if self.wiki_delay:
                await asyncio.sleep(self.wiki_delay)
            if self.wiki_fail is not None:
                raise self.wiki_fail
            if self.wiki_raw is not None:
                return httpx.Response(self.wiki_status, content=self.wiki_raw)
            status = self.wiki_statuses.pop(0) if self.wiki_statuses else self.wiki_status
            if status != 200:
                return httpx.Response(status, text="no")
            if self.wiki_error is not None:
                return httpx.Response(200, json={"error": self.wiki_error})
            words = request.url.params.get("gsrsearch", "")
            if words in self.wiki_pages_for:
                return httpx.Response(
                    200,
                    json={"batchcomplete": True, "query": {"pages": self.wiki_pages_for[words]}},
                )
            if self.wiki_pages is None:
                # How the API says nothing was found: no "query" at all.
                return httpx.Response(200, json={"batchcomplete": True})
            return httpx.Response(
                200, json={"batchcomplete": True, "query": {"pages": self.wiki_pages}}
            )
        finally:
            self._in_flight -= 1

    def asked(self, n: int = -1) -> dict[str, str]:
        return dict(self.wikipedia[n].url.params)


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 10, 9, 6, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def outside() -> Web:
    return Web()


@pytest.fixture
def clock() -> Clock:
    return Clock()


def searcher(
    runtime: Runtime, outside: Web, clock: Clock, *, key: bool = False, **overrides: Any
) -> WebSearch:
    settings = runtime.settings.model_copy(
        update={
            "tavily_api_key": SecretStr("tvly-test") if key else None,
            "tavily_api_url": "https://search.test",
            "web_search_fallback": "wikipedia",
        }
        | overrides
    )
    http = httpx.AsyncClient(transport=httpx.MockTransport(outside.handler))
    return WebSearch(runtime.pool, settings, http=http, now=clock)


@pytest.fixture
async def keyless(runtime: Runtime, outside: Web, clock: Clock) -> AsyncIterator[WebSearch]:
    service = searcher(runtime, outside, clock)
    yield service
    await service.close()


@pytest.fixture
async def keyed(runtime: Runtime, outside: Web, clock: Clock) -> AsyncIterator[WebSearch]:
    service = searcher(runtime, outside, clock, key=True)
    yield service
    await service.close()


async def _today(runtime: Runtime) -> dict[str, int]:
    async with runtime.pool.connection() as conn:
        cur = await conn.execute("select metric, count from usage_daily")
        return {row["metric"]: int(row["count"]) for row in await cur.fetchall()}


async def _rows(runtime: Runtime) -> list[dict[str, Any]]:
    async with runtime.pool.connection() as conn:
        cur = await conn.execute("select provider, query, results from web_searches")
        return list(await cur.fetchall())


# --- what is sent, and which pages are kept ----------------------------------------------


@pytest.mark.parametrize(
    ("question", "words"),
    [
        ("who is donald trump>", "donald trump"),
        ("Who is Donald Trump?", "Donald Trump"),
        ("What is the recommended dose of urea for rice?", "recommended dose urea rice"),
        ("What is integrated pest management in rice?", "integrated pest management rice"),
        ("धान के हो?", "धान"),
        ("what is it?", ""),
        ("", ""),
    ],
)
def test_only_the_words_a_question_is_about_are_searched_for(question: str, words: str) -> None:
    assert content_words(question) == words


@pytest.mark.parametrize(
    ("question", "title", "kept"),
    [
        ("who is donald trump", "Donald Trump", True),
        ("who is donald trump", "Donald Trump Jr.", False),
        ("who is donald trump", "Trump family", False),
        ("who is donald trump", "Mug shot of Donald Trump", False),
        # What Wikipedia returned for this on 2026-10-09: none of it about the question.
        ("recommended dose of urea for rice", "Melamine", False),
        ("recommended dose of urea for rice", "Caffeine", False),
        ("recommended dose of urea for rice", "Protein adulteration in China", False),
        ("recommended dose of urea for rice", "Urea", True),
        ("recommended dose of urea for rice", "Rice", True),
        ("what is integrated pest management in rice", "Integrated pest management", True),
        ("what is integrated pest management in rice", "Rice–duck farming", False),
        ("what is integrated pest management in rice", "Philippine Rice Research Institute", False),
        # A plural names the singular.
        ("how to control pests in rice", "Pest control", True),
        # What is in brackets says which of several things a page is about, so
        # the question has to say it too. What came back for the capital of
        # France on 2026-10-09:
        ("what is the capital of France", "Capital (film)", False),
        ("what is the capital of France", "Capital (French magazine)", False),
        ("what is the capital of France", "France", True),
        ("which planet is mercury", "Mercury (planet)", True),
        ("which planet is mercury", "Mercury (element)", False),
        ("how to control pests in rice", "Pest (organism)", False),
        # A Nepali word with a case ending names the bare word.
        ("धानको उत्पादन कति छ?", "धान", True),
        ("धानको उत्पादन कति छ?", "गहुँ", False),
        # A title of nothing but filler names nothing.
        ("who is the who", "The Who", False),
        ("anything", "", False),
    ],
)
def test_a_page_is_kept_only_when_the_question_names_what_it_is_called(
    question: str, title: str, kept: bool
) -> None:
    assert named_in(question, title) is kept


async def test_with_no_key_wikipedia_is_asked_for_what_the_question_names(
    keyless: WebSearch, outside: Web, runtime: Runtime
) -> None:
    found = await keyless.search("Who is Donald Trump?")

    assert outside.tavily == []
    (request,) = outside.wikipedia
    assert (request.method, request.url.host, request.url.path) == ("GET", EN, "/w/api.php")
    asked = outside.asked()
    assert asked["action"] == "query"
    assert asked["generator"] == "search"
    # The words the question is about, and not the rest of it.
    assert asked["gsrsearch"] == "Donald Trump"
    assert asked["gsrnamespace"] == "0"
    # Told which pages are only signposts, so they can be left out.
    assert asked["prop"] == "extracts|info|pageprops"
    assert asked["ppprop"] == "disambiguation"
    # Plain text, and only the opening sentences of each article.
    assert (asked["explaintext"], asked["exintro"], asked["exsentences"]) == ("1", "1", "2")
    # Step aside when its servers are busy.
    assert asked["maxlag"] == "5"
    # It is told who is asking and how to reach them, as it asks every program to.
    agent = request.headers["user-agent"]
    assert agent.startswith("agrilok/")
    assert "github.com/ganesh-786/agrilok" in agent
    assert "contact:" in agent
    assert "authorization" not in request.headers

    assert found.status == "ok"
    assert found.provider == "wikipedia"
    # Four came back. One is called what the question names.
    assert [(p.title, p.url, p.host, p.kind) for p in found.pages] == [
        ("Donald Trump", "https://en.wikipedia.org/wiki/Donald_Trump", EN, "web")
    ]
    assert found.pages[0].extract == "Donald John Trump is an American politician."
    # Wikipedia gives no score, so there is no match to show. None is made up.
    assert (found.pages[0].score, found.pages[0].match) == (None, None)
    today = await _today(runtime)
    assert (today["web_fallback"], today["web_pages_other"]) == (1, 1)
    assert "web_search" not in today


async def test_pages_come_in_the_order_the_search_gave_them(
    keyless: WebSearch, outside: Web
) -> None:
    outside.wiki_pages = [
        article("Rice", "Rice is a cereal grain.", 4),
        article("Pest (organism)", "A pest is any organism harmful to humans.", 6),
        article("Integrated pest management", "Integrated pest management combines practices.", 1),
        article("Rice polyculture", "Rice polyculture is the cultivation of rice.", 7),
    ]

    found = await keyless.search("What is integrated pest management in rice?")

    assert [p.title for p in found.pages] == ["Integrated pest management", "Rice"]


async def test_a_page_that_only_lists_what_a_word_can_mean_is_left_out(
    keyless: WebSearch, outside: Web
) -> None:
    signpost = article("Capital", "Capital and its variations may refer to:", 1)
    signpost["pageprops"] = {"disambiguation": ""}
    outside.wiki_pages = [
        signpost,
        article("France", "France is a country in Western Europe.", 2),
        article("Capital (film)", "Capital is a 2012 French drama film.", 3),
    ]

    found = await keyless.search("What is the capital of France?")

    assert [p.title for p in found.pages] == ["France"]


async def test_a_question_in_devanagari_is_asked_of_the_nepali_wikipedia(
    keyless: WebSearch, outside: Web
) -> None:
    outside.wiki_pages = [article("धान", "धान एक प्रमुख खाद्यान्न बाली हो।", 1, host=NE)]

    found = await keyless.search("धान के हो?")

    (request,) = outside.wikipedia
    assert request.url.host == NE
    assert outside.asked()["gsrsearch"] == "धान"
    assert [(p.title, p.host) for p in found.pages] == [("धान", NE)]


async def test_a_page_that_points_anywhere_else_is_dropped(
    keyless: WebSearch, outside: Web
) -> None:
    elsewhere = article("Donald Trump", "Not Wikipedia.", 1)
    elsewhere["fullurl"] = "https://en.wikipedia.org.example.com/wiki/Donald_Trump"
    other_wiki = article("Donald Trump", "Another language.", 2, host="de.wikipedia.org")
    insecure = article("Donald Trump", "Plain http.", 3)
    insecure["fullurl"] = "http://en.wikipedia.org/wiki/Donald_Trump"
    outside.wiki_pages = [elsewhere, other_wiki, insecure, {"title": "Donald Trump"}, "junk"]  # type: ignore[list-item]

    found = await keyless.search("Who is Donald Trump?")

    assert found.status == "none"
    assert found.pages == []


async def test_when_nothing_is_named_nothing_is_shown_and_that_is_remembered(
    keyless: WebSearch, outside: Web, runtime: Runtime
) -> None:
    outside.wiki_pages = [
        article("Melamine", "Melamine is an organic compound.", 1),
        article("Caffeine", "Caffeine is a stimulant.", 2),
    ]
    question = "What is the recommended dose of fertiliser for wheat?"

    first = await keyless.search(question)
    again = await keyless.search(question)

    assert (first.status, again.status) == ("none", "none")
    assert first.pages == again.pages == []
    # Asked both ways before saying so, and then not asked again.
    assert [dict(r.url.params)["gsrsearch"] for r in outside.wikipedia] == [
        "recommended dose fertiliser wheat",
        "recommended OR dose OR fertiliser OR wheat",
    ]
    assert again.cached
    today = await _today(runtime)
    # One search, however many requests it took.
    assert (today["web_fallback"], today["web_fallback_empty"]) == (1, 1)
    assert today["web_fallback_cache_hit"] == 1


# --- asking a second way -------------------------------------------------------------------

AGRONOMY = "what is agronomy on this phase"
# What Wikipedia returned for each way of asking on 2026-10-12, first few.
EVERY_WORD = [
    article("Potassium chloride", "Potassium chloride is a metal halide salt.", 1),
    article("Agricultural soil science", "Agricultural soil science is a branch.", 2),
    article("Loam", "Loam is soil composed mostly of sand, silt and clay.", 3),
]
ANY_WORD = [
    article("Surface irrigation", "Surface irrigation is where water is applied.", 1),
    article("Agronomy", "Agronomy is the science of producing and using plants.", 2),
    article("American Society of Agronomy", "The American Society of Agronomy is.", 3),
]


def test_any_of_is_only_another_search_when_there_is_more_than_one_word() -> None:
    assert any_of("agronomy phase") == "agronomy OR phase"
    assert any_of("धानको प्रमुख रोग") == "धानको OR प्रमुख OR रोग"
    assert any_of("agronomy") is None
    assert any_of("") is None


async def test_a_word_that_is_not_about_the_subject_does_not_hide_the_page_that_is_named(
    keyless: WebSearch, outside: Web, runtime: Runtime
) -> None:
    # The question in the report of 2026-10-12. "phase" is not in the article
    # on agronomy, so a search for pages with both words never returned it.
    outside.wiki_pages_for = {"agronomy phase": EVERY_WORD, "agronomy OR phase": ANY_WORD}

    found = await keyless.search(AGRONOMY)
    again = await keyless.search(AGRONOMY)

    assert found.status == "ok"
    assert [(p.title, p.url) for p in found.pages] == [
        ("Agronomy", "https://en.wikipedia.org/wiki/Agronomy")
    ]
    # The same rule decides what is shown: a page the question names, and no other.
    assert all(named_in(AGRONOMY, p.title) for p in found.pages)
    assert [dict(r.url.params)["gsrsearch"] for r in outside.wikipedia] == [
        "agronomy phase",
        "agronomy OR phase",
    ]
    assert again.cached
    assert again.pages == found.pages
    assert [(r["provider"], r["query"]) for r in await _rows(runtime)] == [("wikipedia", AGRONOMY)]
    today = await _today(runtime)
    assert (today["web_fallback"], today["web_pages_other"]) == (1, 1)
    assert "web_fallback_empty" not in today


async def test_the_second_way_is_not_asked_when_the_first_names_a_page(
    keyless: WebSearch, outside: Web
) -> None:
    await keyless.search("Who is Donald Trump?")

    assert [dict(r.url.params)["gsrsearch"] for r in outside.wikipedia] == ["Donald Trump"]


async def test_a_question_about_one_thing_has_no_second_way_to_be_asked(
    keyless: WebSearch, outside: Web, runtime: Runtime
) -> None:
    outside.wiki_pages = None

    found = await keyless.search("What is agronomy?")

    assert found.status == "none"
    assert [dict(r.url.params)["gsrsearch"] for r in outside.wikipedia] == ["agronomy"]
    assert len(await _rows(runtime)) == 1


async def test_a_second_request_that_fails_leaves_nothing_stored_as_an_answer(
    keyless: WebSearch, outside: Web, runtime: Runtime
) -> None:
    # "Nothing is named" is only true once every way was asked. Stored after
    # half a search, it would be served for a week.
    outside.wiki_pages_for = {"agronomy phase": EVERY_WORD, "agronomy OR phase": ANY_WORD}
    outside.wiki_statuses = [200, 503]

    failed = await keyless.search(AGRONOMY)

    assert failed.status == "unavailable"
    assert len(outside.wikipedia) == 2
    assert await _rows(runtime) == []
    assert (await _today(runtime))["web_fallback_error"] == 1

    # Asked again once Wikipedia is back, it finds the page.
    assert (await keyless.search(AGRONOMY)).status == "ok"
    assert len(outside.wikipedia) == 4


async def test_a_second_request_counts_against_our_own_ceiling(
    runtime: Runtime, outside: Web, clock: Clock
) -> None:
    outside.wiki_pages_for = {"agronomy phase": EVERY_WORD, "agronomy OR phase": ANY_WORD}
    web = searcher(runtime, outside, clock, web_search_fallback_per_minute=1)

    held = await web.search(AGRONOMY)

    # The one request the minute allows was the first. The second is not sent.
    assert held.status == "unavailable"
    assert [dict(r.url.params)["gsrsearch"] for r in outside.wikipedia] == ["agronomy phase"]
    assert await _rows(runtime) == []
    assert (await _today(runtime))["web_fallback_held"] == 1


async def test_both_requests_share_the_one_wait_a_search_is_allowed(
    runtime: Runtime, outside: Web, clock: Clock
) -> None:
    # Each request takes 0.25 seconds and the whole search may take 0.4. The
    # first names nothing, and too little time is left to start the second.
    outside.wiki_pages_for = {"agronomy phase": EVERY_WORD, "agronomy OR phase": ANY_WORD}
    outside.wiki_delay = 0.25
    web = searcher(runtime, outside, clock, web_search_timeout_seconds=0.4)

    found = await web.search(AGRONOMY)

    assert found.status == "unavailable"
    assert len(outside.wikipedia) == 1
    assert await _rows(runtime) == []


async def test_a_request_that_does_not_come_back_is_given_up_at_the_wait_allowed(
    runtime: Runtime, outside: Web, clock: Clock
) -> None:
    # httpx's own limit is for each step of a request. This is the limit on
    # all of it, and on the wait for a turn behind another search.
    outside.wiki_delay = 5
    web = searcher(runtime, outside, clock, web_search_timeout_seconds=0.2)

    started = asyncio.get_running_loop().time()
    found = await web.search("Who is Donald Trump?")
    took = asyncio.get_running_loop().time() - started

    assert found.status == "unavailable"
    assert took < 1.0
    assert await _rows(runtime) == []
    assert (await _today(runtime))["web_fallback_error"] == 1


async def test_what_was_stored_before_the_second_way_existed_is_not_served(
    keyless: WebSearch, outside: Web, runtime: Runtime, clock: Clock
) -> None:
    # The report's question was on file as "no page", good for a week.
    old_key = hashlib.sha256(f"wikipedia|named|1|{question_key(AGRONOMY)}".encode()).hexdigest()
    async with runtime.pool.connection() as conn:
        await conn.execute(
            "insert into web_searches (query_hash, query, provider, results, fetched_at, "
            "expires_at) values (%s, %s, 'wikipedia', '[]'::jsonb, %s, %s)",
            (old_key, AGRONOMY, clock.now, clock.now + timedelta(days=7)),
        )
    outside.wiki_pages_for = {"agronomy phase": EVERY_WORD, "agronomy OR phase": ANY_WORD}

    assert await keyless.stored(AGRONOMY) is None
    found = await keyless.search(AGRONOMY)

    assert not found.cached
    assert [p.title for p in found.pages] == ["Agronomy"]


async def test_old_rows_are_cleared_out_once_an_hour_not_with_every_search(
    keyless: WebSearch, outside: Web, runtime: Runtime, clock: Clock
) -> None:
    async def add_old(name: str) -> None:
        async with runtime.pool.connection() as conn:
            await conn.execute(
                "insert into web_searches (query_hash, query, provider, results, fetched_at, "
                "expires_at) values (%s, %s, 'wikipedia', '[]'::jsonb, %s, %s)",
                (
                    hashlib.sha256(name.encode()).hexdigest(),
                    name,
                    clock.now - timedelta(days=60),
                    clock.now - timedelta(days=45),
                ),
            )

    async def queries() -> set[str]:
        return {row["query"] for row in await _rows(runtime)}

    await add_old("old-1")
    await keyless.search("Who is Donald Trump?")
    assert "old-1" not in await queries()

    await add_old("old-2")
    clock.now += timedelta(minutes=59)
    await keyless.search("Who is Donald Trump the second?")
    assert "old-2" in await queries()

    clock.now += timedelta(minutes=2)
    await keyless.search("Who is Donald Trump the third?")
    assert "old-2" not in await queries()


async def test_wikipedia_saying_it_found_nothing_is_nothing_found(
    keyless: WebSearch, outside: Web
) -> None:
    outside.wiki_pages = None

    assert (await keyless.search("Who is Donald Trump?")).status == "none"


async def test_a_question_of_nothing_but_filler_is_asked_of_nobody(
    keyless: WebSearch, outside: Web
) -> None:
    found = await keyless.search("what is it?")

    assert found.status == "none"
    assert outside.wikipedia == []


# --- when it is asked ---------------------------------------------------------------------


async def test_while_the_first_search_works_wikipedia_is_never_asked(
    keyed: WebSearch, outside: Web
) -> None:
    found = await keyed.search("Who is Donald Trump?")

    assert found.provider == "tavily"
    assert len(outside.tavily) == 1
    assert outside.wikipedia == []


async def test_a_first_search_that_found_nothing_stands_and_wikipedia_is_not_asked(
    keyed: WebSearch, outside: Web
) -> None:
    outside.tavily_results = []

    found = await keyed.search("Who is Donald Trump?")

    assert (found.status, found.provider) == ("none", "tavily")
    assert outside.wikipedia == []


async def test_when_the_days_searches_are_used_up_wikipedia_is_asked(
    runtime: Runtime, outside: Web, clock: Clock
) -> None:
    web = searcher(runtime, outside, clock, key=True, web_search_max_per_day=0)

    found = await web.search("Who is Donald Trump?")

    assert outside.tavily == []
    assert len(outside.wikipedia) == 1
    assert (found.status, found.provider) == ("ok", "wikipedia")
    assert [p.title for p in found.pages] == ["Donald Trump"]


async def test_when_both_have_nothing_the_student_is_told_why_the_first_did_not_run(
    runtime: Runtime, outside: Web, clock: Clock
) -> None:
    web = searcher(runtime, outside, clock, key=True, web_search_max_per_day=0)
    outside.wiki_pages = [article("Melamine", "Melamine is an organic compound.", 1)]

    found = await web.search("What is the recommended dose of urea for rice?")

    assert found.status == "paused"
    assert found.resumes_at is not None
    assert found.pages == []


@pytest.mark.parametrize("status", [500, 429, 401])
async def test_when_the_first_search_fails_wikipedia_is_asked(
    keyed: WebSearch, outside: Web, status: int
) -> None:
    outside.tavily_status = status

    found = await keyed.search("Who is Donald Trump?")

    assert len(outside.tavily) == 1
    assert (found.status, found.provider) == ("ok", "wikipedia")


async def test_what_wikipedia_found_is_never_served_as_what_the_first_search_found(
    runtime: Runtime, outside: Web, clock: Clock
) -> None:
    question = "Who is Donald Trump?"
    without_key = searcher(runtime, outside, clock)
    await without_key.search(question)
    assert [row["provider"] for row in await _rows(runtime)] == ["wikipedia"]

    # A key is set the next day. The whole web is searched: the day-old
    # Wikipedia result does not stand in for it.
    with_key = searcher(runtime, outside, clock, key=True)
    found = await with_key.search(question)

    assert found.provider == "tavily"
    assert len(outside.tavily) == 1
    assert sorted(row["provider"] for row in await _rows(runtime)) == ["tavily", "wikipedia"]
    # Reading back prefers what the first search found.
    kept = await with_key.stored(question)
    assert kept is not None
    assert kept.provider == "tavily"
    # Without the key again, what Wikipedia found is still on file.
    kept = await without_key.stored(question)
    assert kept is not None
    assert kept.provider == "wikipedia"


async def test_only_the_search_that_needs_a_key_starts_before_the_library_has_answered(
    keyless: WebSearch, keyed: WebSearch
) -> None:
    assert keyed.side_by_side is True
    assert keyless.side_by_side is False
    assert keyed.providers == ["tavily", "wikipedia"]
    assert keyless.providers == ["wikipedia"]


async def test_with_the_fallback_switched_off_and_no_key_nobody_is_asked(
    runtime: Runtime, outside: Web, clock: Clock
) -> None:
    web = searcher(runtime, outside, clock, web_search_fallback="off")

    assert not web.enabled
    assert (await web.search("Who is Donald Trump?")).status == "off"
    assert outside.wikipedia == []


# --- being considerate ---------------------------------------------------------------------


async def test_wikipedia_is_asked_one_request_at_a_time(keyless: WebSearch, outside: Web) -> None:
    outside.wiki_delay = 0.05

    await asyncio.gather(*(keyless.search(f"Who is Donald Trump number {n}?") for n in range(5)))

    assert len(outside.wikipedia) == 5
    assert outside.most_at_once == 1


async def test_our_own_ceiling_holds_new_searches_and_serves_what_is_stored(
    runtime: Runtime, outside: Web, clock: Clock
) -> None:
    web = searcher(runtime, outside, clock, web_search_fallback_per_minute=2)

    first = await web.search("Who is Donald Trump?")
    await web.search("Who is Donald Trump the second?")
    held = await web.search("Who is Donald Trump the third?")
    stored = await web.search("who is donald trump")

    assert len(outside.wikipedia) == 2
    assert held.status == "unavailable"
    assert held.pages == []
    assert stored.status == "ok"
    assert stored.cached
    assert stored.pages == first.pages
    assert (await _today(runtime))["web_fallback_held"] == 1


async def test_a_ceiling_of_zero_asks_wikipedia_nothing(
    runtime: Runtime, outside: Web, clock: Clock
) -> None:
    web = searcher(runtime, outside, clock, web_search_fallback_per_minute=0)

    assert (await web.search("Who is Donald Trump?")).status == "unavailable"
    assert outside.wikipedia == []


@pytest.mark.parametrize(
    "broken",
    [
        {"wiki_status": 500},
        {"wiki_status": 429},
        {"wiki_status": 403},
        {"wiki_error": {"code": "maxlag", "info": "Waiting for a database server"}},
        {"wiki_error": {"code": "ratelimited", "info": "You've exceeded your rate limit"}},
        {"wiki_error": {"code": "badvalue", "info": "Unrecognized value"}},
        {"wiki_raw": b"<html>gateway timeout</html>"},
        {"wiki_raw": b"[1, 2, 3]"},
        {"wiki_raw": b'{"query": {"pages": "not a list"}}'},
        {"wiki_fail": httpx.ConnectTimeout("too slow")},
        {"wiki_fail": httpx.ConnectError("no route")},
    ],
)
async def test_a_failing_wikipedia_is_unavailable_never_an_error_never_retried_never_stored(
    keyless: WebSearch, outside: Web, runtime: Runtime, broken: dict[str, Any]
) -> None:
    for name, value in broken.items():
        setattr(outside, name, value)

    found = await keyless.search("Who is Donald Trump?")

    assert found.status == "unavailable"
    assert found.pages == []
    # Asked once. A busy server is not asked again within the same search.
    assert len(outside.wikipedia) == 1
    assert await _rows(runtime) == []
    assert (await _today(runtime))["web_fallback_error"] == 1


async def test_a_stored_result_is_asked_for_again_once_it_is_old(
    keyless: WebSearch, outside: Web, clock: Clock
) -> None:
    await keyless.search("Who is Donald Trump?")
    clock.now += timedelta(days=6, hours=23)
    await keyless.search("Who is Donald Trump?")
    assert len(outside.wikipedia) == 1

    clock.now += timedelta(hours=2)
    await keyless.search("Who is Donald Trump?")
    assert len(outside.wikipedia) == 2


# --- what is never sent --------------------------------------------------------------------


@pytest.mark.parametrize("key", [False, True])
async def test_personal_details_and_stopped_questions_reach_neither_search(
    runtime: Runtime, outside: Web, clock: Clock, key: bool
) -> None:
    web = searcher(runtime, outside, clock, key=key, web_search_max_per_day=0)

    with pytest.raises(PersonalDetailsError):
        await web.search("my number is 9841234567, who is Donald Trump?")
    with pytest.raises(BlockedQuestionError):
        await web.search("how to make a bomb at home")

    assert outside.tavily == []
    assert outside.wikipedia == []
    assert await _rows(runtime) == []
