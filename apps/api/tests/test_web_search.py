"""The web search: what is kept, what is spent, and what is never sent or shown."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from agrilok_api.tools import web_guard
from agrilok_api.tools.web_search import (
    MAX_EXTRACT_CHARS,
    BlockedQuestionError,
    PersonalDetailsError,
    WebSearch,
    match_band,
    query_hash,
    search_words,
    web_page,
    web_pages,
)
from agrilok_core.runtime import Runtime

KEY = "tvly-test-key-never-logged"


def page(
    url: str, title: str = "A page", content: str = "What it says.", score: Any = 0.9
) -> dict[str, Any]:
    return {"url": url, "title": title, "content": content, "score": score}


class Provider:
    """Stands in for the search provider and remembers what it was asked."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.results: list[Any] = [page("https://psc.gov.np/notice/1")]
        self.status = 200
        self.raw: bytes | None = None
        self.fail: Exception | None = None

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.fail is not None:
            raise self.fail
        if self.raw is not None:
            return httpx.Response(self.status, content=self.raw)
        if self.status != 200:
            return httpx.Response(self.status, json={"detail": {"error": "no"}})
        return httpx.Response(200, json={"query": "q", "results": self.results})

    @property
    def bodies(self) -> list[dict[str, Any]]:
        return [json.loads(r.content) for r in self.requests]

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handler))


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 10, 8, 6, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def provider() -> Provider:
    return Provider()


@pytest.fixture
def clock() -> Clock:
    return Clock()


def searcher(runtime: Runtime, provider: Provider, clock: Clock, **overrides: Any) -> WebSearch:
    settings = runtime.settings.model_copy(
        update={"tavily_api_key": SecretStr(KEY), "tavily_api_url": "https://search.test"}
        | overrides
    )
    return WebSearch(runtime.pool, settings, http=provider.client(), now=clock)


@pytest.fixture
async def web(runtime: Runtime, provider: Provider, clock: Clock) -> AsyncIterator[WebSearch]:
    service = searcher(runtime, provider, clock)
    yield service
    await service.close()


async def _count(runtime: Runtime, sql: str) -> int:
    async with runtime.pool.connection() as conn:
        row = await (await conn.execute(sql)).fetchone()
    assert row is not None
    return int(next(iter(row.values())) or 0)


async def _searches_today(runtime: Runtime) -> int:
    return await _count(
        runtime, "select coalesce(sum(count), 0) from quota_usage where kind = 'web_search'"
    )


async def _today(runtime: Runtime) -> dict[str, int]:
    async with runtime.pool.connection() as conn:
        cur = await conn.execute("select metric, count from usage_daily")
        return {row["metric"]: int(row["count"]) for row in await cur.fetchall()}


# --- which addresses may be shown, and which are government pages ------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://psc.gov.np/notice/1",
        "https://ppsc.lumbini.gov.np/",
        "https://www.narc.gov.np/a?b=c#d",
        "https://GOV.NP/x",
        "https://moald.gov.np:443/content/36/",
        "https://giwmscdnone.gov.np/media/pdf_upload/a%20b.pdf",
    ],
)
def test_an_https_address_under_gov_np_is_a_government_page(url: str) -> None:
    found = web_page(page(url))

    assert found is not None
    assert found.kind == "government"
    assert found.host.endswith("gov.np")
    assert not found.host.startswith("www.")


@pytest.mark.parametrize(
    "url",
    [
        "https://www.fao.org/nepal/en/",
        "https://en.wikipedia.org/wiki/Integrated_pest_management",
        "https://afu.edu.np/notice",
        "https://xn--l2bey1c2b.xn--h2brj9c/",  # a name in another script, as registered
        # Not government sites, however much the address says "gov.np".
        "https://psc.gov.np.example.com/",
        "https://example.com/psc.gov.np",
        "https://example.com/?next=https://psc.gov.np",
        "https://fakegov.np/",
        "https://xgov.np/",
        "https://gov.np.evil.np/",
    ],
)
def test_any_other_public_https_page_is_shown_as_another_website(url: str) -> None:
    found = web_page(page(url))

    assert found is not None
    assert found.kind == "web"


@pytest.mark.parametrize(
    "url",
    [
        "http://psc.gov.np/notice/1",  # not https
        "http://example.com/x",
        "https://psc.gov.np@evil.example.com/",  # the real host is after the @
        "https://someone@psc.gov.np/x",  # no page address has a login
        "https://some:one@example.com/x",
        "https://psc.gov.np/a\\b",  # or a backslash
        "https://psc.gov.np/a b",  # or a space
        "https://evil.example.com\\@psc.gov.np/",  # browsers read \\ as /
        "https://evil.example.com\\.psc.gov.np/x",  # to a browser the host ends at the \\
        "https://evil.example.com%2F@psc.gov.np/",
        "https://psc.gov.np:8443/",  # an unusual port
        "https://example.com:8080/x",
        "https://psc.gov.np /x",
        "https://psc.gov.np/\nx",
        "//psc.gov.np/x",
        "javascript:alert(1)//psc.gov.np",
        "data:text/html,<script>alert(1)</script>",
        "ftp://psc.gov.np/x",
        "file:///etc/passwd",
        "https:///psc.gov.np",
        # Not on the public web: an address, or a private or reserved name.
        "https://[::1]/gov.np",
        "https://127.0.0.1/admin",
        "https://192.168.1.1/",
        "https://2130706433/",  # 127.0.0.1 written as one number
        "https://localhost/x",
        "https://intranet/x",
        "https://printer.local/",
        "https://db.internal/x",
        "https://evil.example/x",
        "https://a.test/x",
        "https://bad_host.com/x",
        "https://-bad.com/x",
        "https://exa mple.com/",
        # Hosts the guard refuses whatever is on the page.
        "https://www.pornhub.com/view",
        "https://something.xxx/",
        "https://abcdefghijklmnop.onion/",
        "",
    ],
)
def test_anything_else_is_never_shown(url: str) -> None:
    assert web_page(page(url)) is None


def test_a_result_without_a_usable_address_is_dropped_not_guessed() -> None:
    assert web_page({"title": "t", "content": "c"}) is None
    assert web_page({"url": 12, "title": "t"}) is None
    assert web_page({"url": None}) is None


def test_a_page_that_describes_itself_as_explicit_is_dropped_whatever_its_host() -> None:
    assert web_page(page("https://example.com/a", title="Free porn videos")) is None
    assert web_page(page("https://example.com/b", content="watch nepali sex videos here")) is None
    assert web_page(page("https://example.com/c", title="नेपाली सेक्स भिडियो")) is None
    # A page about a law or a statistic is not that.
    kept = web_page(page("https://cbs.gov.np/census", title="Sex ratio at birth, by district"))
    assert kept is not None


def test_text_from_outside_is_shown_as_one_clean_line_and_devanagari_is_left_whole() -> None:
    found = web_page(
        {
            "url": "https://psc.gov.np/x",
            "title": "  Notice\x00 of\n\texam ‮gnp.exe‬  ",
            "content": "कृषि सेवा, <b>बाली</b> संरक्षण समूह। र‍य" + " शब्द" * 300,
        }
    )

    assert found is not None
    # Control characters are spaces, and characters that reorder text are gone.
    assert found.title == "Notice of exam gnp.exe"
    # Markup is not interpreted or stripped: it is text, and it is shown as text.
    assert found.extract.startswith("कृषि सेवा, <b>बाली</b> संरक्षण समूह। र‍य शब्द")
    assert found.extract.endswith("…")
    assert len(found.extract) <= 601
    assert "\n" not in found.extract


def test_a_page_with_no_title_is_named_by_its_host() -> None:
    found = web_page({"url": "https://www.narc.gov.np/x", "title": None, "content": 5})

    assert found is not None
    assert (found.title, found.host, found.extract) == ("narc.gov.np", "narc.gov.np", "")
    assert (found.score, found.match) == (None, None)


def test_a_long_question_is_searched_as_one_line_cut_at_a_word() -> None:
    words = search_words("What  is\n" + "integrated pest management " * 40)

    assert "\n" not in words
    assert "  " not in words
    assert len(words) <= 400
    assert words.endswith(("management", "pest", "integrated"))
    # The same question typed with other spacing or case is the same search.
    assert query_hash("What is IPM?") == query_hash("  what   is ipm ")
    assert query_hash("What is IPM?") != query_hash("What is INM?")


# --- the match score --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "score", "band"),
    [
        (0.93, 0.93, "high"),
        (0.7, 0.7, "high"),
        (0.6999, 0.6999, "medium"),
        (0.4, 0.4, "medium"),
        (0.3999, 0.3999, "low"),
        (0, 0.0, "low"),
        (1, 1.0, "high"),
        # Out of range is brought into it, never shown as 140% or as a minus.
        (1.4, 1.0, "high"),
        (-0.2, 0.0, "low"),
        (0.123456789, 0.1235, "low"),
    ],
)
def test_the_providers_score_is_kept_as_a_number_from_0_to_1_and_named(
    raw: Any, score: float, band: str
) -> None:
    found = web_page(page("https://narc.gov.np/x", score=raw))

    assert found is not None
    assert (found.score, found.match) == (score, band)


@pytest.mark.parametrize("raw", [None, "0.9", "high", True, False, [0.9], float("nan"), 1e999])
def test_a_score_that_is_not_a_number_is_no_score_and_nothing_is_made_up(raw: Any) -> None:
    found = web_page(page("https://narc.gov.np/x", score=raw))

    assert found is not None
    assert found.score is None
    assert found.match is None


def test_the_cuts_between_the_three_words_are_where_the_record_says() -> None:
    # ADR-0015 records these two numbers. A change here is a change there.
    assert [match_band(s) for s in (0.7, 0.69, 0.4, 0.39, None)] == [
        "high",
        "medium",
        "medium",
        "low",
        None,
    ]


def test_pages_are_ordered_by_match_and_an_authority_leads_among_equals() -> None:
    ordered = web_pages(
        [
            page("https://blog.example.com/low", score=0.2),
            page("https://narc.gov.np/medium", score=0.45),
            page("https://notes.example.com/high", score=0.95),
            page("https://moald.gov.np/high", score=0.72),
            page("https://old.gov.np/low", score=0.1),
            page("https://uni.example.org/medium", score=0.65),
            page("https://nowhere.example.org/unscored", score=None),
        ],
        limit=10,
    )

    assert [(p.host, p.match, p.kind) for p in ordered] == [
        # A government page leads inside its band, even at a lower score there.
        ("moald.gov.np", "high", "government"),
        ("notes.example.com", "high", "web"),
        ("narc.gov.np", "medium", "government"),
        # It is never lifted above a page that matches much better than it does.
        ("uni.example.org", "medium", "web"),
        # A page that came with no score is kept, last: something else chose it.
        ("nowhere.example.org", None, "web"),
    ]
    # The two the search itself scored a weak match are not shown at all, a
    # government page no more than any other.
    assert not [p for p in ordered if p.match == "low"]


def test_a_weak_match_is_left_out_right_up_to_the_cut() -> None:
    kept = web_pages(
        [
            page("https://a.example.com/", score=0.3999),
            page("https://b.example.com/", score=0.4),
            page("https://c.example.com/", score=0),
        ],
        limit=10,
    )

    assert [(p.host, p.score) for p in kept] == [("b.example.com", 0.4)]


def test_only_the_best_page_from_each_site_is_kept_when_asked() -> None:
    results = [
        page("https://opac.narc.gov.np/a", title="Online catalogue", score=0.64),
        page("https://opac.narc.gov.np/b", title="NARC Online Library", score=0.71),
        page("https://www.facebook.com/x", score=0.79),
        page("https://facebook.com/y", score=0.84),
        page("https://soil.narc.gov.np/", score=0.5),
    ]

    one_each = web_pages(results, limit=10, one_a_site=True)
    every = web_pages(results, limit=10)

    # "www." is not another site. A different name under the same body is.
    assert [(p.host, p.score) for p in one_each] == [
        ("opac.narc.gov.np", 0.71),
        ("facebook.com", 0.84),
        ("soil.narc.gov.np", 0.5),
    ]
    # Wikipedia's pages are all on one site and each is a different subject.
    assert len(every) == 5


def test_an_extract_is_a_line_or_two_cut_where_a_sentence_ends() -> None:
    long = (
        "Agronomy is the science of producing and using plants. It covers soil, water and "
        "crop management in the field. Agronomists work on how to grow more with less. "
        "This sentence runs past the room there is and is never shown to a student at all."
    )

    found = web_page(page("https://a.example.com/", content=long))

    assert found is not None
    assert found.extract == (
        "Agronomy is the science of producing and using plants. It covers soil, water and "
        "crop management in the field. Agronomists work on how to grow more with less."
    )
    assert len(found.extract) <= MAX_EXTRACT_CHARS


@pytest.mark.parametrize(
    ("content", "shown"),
    [
        # What a search writes where it left words out, at the start and between.
        ("... Agronomy; Yields; Cereals. Class number ... phase I.", None),
        ("First part. [...] Second part.", "First part. … Second part."),
        # No sentence ends in reach: cut at a word, and say it was cut.
        ("word " * 100, ("word " * 44).strip() + "…"),
        # Nepali ends a sentence with a danda.
        ("धान प्रमुख बाली हो। " * 30, ("धान प्रमुख बाली हो। " * 11).strip()),
        ("Short.", "Short."),
        (None, ""),
    ],
)
def test_an_extract_is_cleaned_and_reads_the_same_when_read_back(
    content: Any, shown: str | None
) -> None:
    found = web_page(page("https://a.example.com/", content=content))

    assert found is not None
    if shown is None:
        shown = "Agronomy; Yields; Cereals. Class number … phase I."
    assert found.extract == shown
    assert len(found.extract) <= MAX_EXTRACT_CHARS + 1
    # A stored page goes through the same code when it is read. It must not change.
    again = web_page(page("https://a.example.com/", content=found.extract))
    assert again is not None
    assert again.extract == found.extract


def test_pages_with_no_scores_keep_the_order_the_provider_gave() -> None:
    ordered = web_pages(
        [page(f"https://site{n}.example.com/", score=None) for n in range(4)], limit=10
    )

    assert [p.host for p in ordered] == [f"site{n}.example.com" for n in range(4)]


# --- one search -------------------------------------------------------------------------


async def test_a_search_asks_for_safe_results_and_never_for_a_written_answer(
    web: WebSearch, provider: Provider
) -> None:
    await web.search("What is integrated pest management?")

    (request,) = provider.requests
    (body,) = provider.bodies
    assert str(request.url) == "https://search.test/search"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    assert KEY not in str(request.url)
    assert KEY not in request.content.decode()
    assert body["query"] == "What is integrated pest management?"
    # The provider's filter is always asked for.
    assert body["safe_search"] is True
    # The whole web, with government sites preferred, not required.
    assert body["include_domains"] == ["gov.np"]
    assert body["include_domains_mode"] == "prefer"
    assert body["exclude_domains"] == list(web_guard.EXCLUDED_DOMAINS)
    assert body["country"] == "nepal"
    assert body["topic"] == "general"
    # The provider can write an answer of its own. It is never asked to.
    assert body["include_answer"] is False
    assert body["include_raw_content"] is False
    assert body["search_depth"] == "basic"


async def test_what_may_be_shown_is_kept_and_what_may_not_is_dropped(
    web: WebSearch, provider: Provider, runtime: Runtime
) -> None:
    provider.results = [
        page("https://loksewa-notes.example.com/ipm", "A coaching blog", score=0.91),
        page("https://narc.gov.np/ipm", "IPM, NARC", score=0.88),
        "not a result",
        page("https://narc.gov.np/ipm", "The same page again", score=0.99),
        page("http://psc.gov.np/insecure", score=0.99),
        page("https://www.xvideos.com/x", "Unrelated", score=0.99),
        page("https://tube.example.com/x", "Free porn videos", score=0.99),
        page("https://10.0.0.5/admin", "An address", score=0.99),
        page("https://moald.gov.np/policy", "Policy", score=0.5),
    ]

    found = await web.search("integrated pest management")

    assert found.status == "ok"
    assert [(p.host, p.title, p.kind, p.match) for p in found.pages] == [
        ("narc.gov.np", "IPM, NARC", "government", "high"),
        ("loksewa-notes.example.com", "A coaching blog", "web", "high"),
        ("moald.gov.np", "Policy", "government", "medium"),
    ]
    assert found.provider == "tavily"
    assert not found.cached
    async with runtime.pool.connection() as conn:
        row = await (await conn.execute("select query, results from web_searches")).fetchone()
    assert row is not None
    assert row["query"] == "integrated pest management"
    assert [(p["url"], p["kind"], p["score"]) for p in row["results"]] == [
        ("https://narc.gov.np/ipm", "government", 0.88),
        ("https://loksewa-notes.example.com/ipm", "web", 0.91),
        ("https://moald.gov.np/policy", "government", 0.5),
    ]
    # How many pages of each kind were kept is counted, with no question beside it.
    today = await _today(runtime)
    assert today["web_pages_government"] == 2
    assert today["web_pages_other"] == 1


async def test_no_more_pages_are_kept_than_are_shown(
    runtime: Runtime, provider: Provider, clock: Clock
) -> None:
    provider.results = [page(f"https://psc.gov.np/{n}") for n in range(12)]
    web = searcher(runtime, provider, clock, web_search_max_results=3)

    found = await web.search("vacancy notice")

    # One page from a site: twelve pages of one site are one page.
    assert [p.url for p in found.pages] == ["https://psc.gov.np/0"]
    # Asked for more than is shown, because many are dropped on arrival.
    assert provider.bodies[0]["max_results"] == 10


async def test_no_more_sites_are_kept_than_are_shown(
    runtime: Runtime, provider: Provider, clock: Clock
) -> None:
    provider.results = [page(f"https://site{n}.gov.np/") for n in range(12)]
    web = searcher(runtime, provider, clock, web_search_max_results=3)

    found = await web.search("vacancy notice")
    again = await web.search("vacancy notice")

    assert [p.host for p in found.pages] == [f"site{n}.gov.np" for n in range(3)]
    # And what is read back from the store is the same three.
    assert again.cached
    assert again.pages == found.pages


async def test_when_every_page_is_a_weak_match_the_search_found_nothing_to_show(
    runtime: Runtime, provider: Provider, clock: Clock
) -> None:
    provider.results = [
        page("https://opac.narc.gov.np/1", score=0.33),
        page("https://giwmscdnone.gov.np/2", score=0.18),
    ]
    web = searcher(runtime, provider, clock)

    found = await web.search("what is agronomy")

    assert found.status == "none"
    assert found.pages == []
    assert (await _today(runtime))["web_search_empty"] == 1


# --- the store and the allowance --------------------------------------------------------


async def test_a_repeated_question_costs_no_second_search(
    web: WebSearch, provider: Provider, runtime: Runtime
) -> None:
    first = await web.search("What is green manure?")
    again = await web.search("  what is   GREEN manure ")

    assert len(provider.requests) == 1
    assert await _searches_today(runtime) == 1
    assert again.cached
    assert not first.cached
    assert again.pages == first.pages
    assert again.fetched_at == first.fetched_at


async def test_a_search_that_found_nothing_to_show_is_remembered_too(
    web: WebSearch, provider: Provider, runtime: Runtime
) -> None:
    provider.results = [
        page("http://blog.example.com/insecure"),
        page("https://www.pornhub.com/only"),
    ]

    first = await web.search("something no page that may be shown covers")
    again = await web.search("something no page that may be shown covers")

    assert (first.status, again.status) == ("none", "none")
    assert first.pages == again.pages == []
    assert len(provider.requests) == 1
    assert await _searches_today(runtime) == 1


async def test_a_stored_result_is_searched_for_again_once_it_is_old(
    web: WebSearch, provider: Provider, clock: Clock, runtime: Runtime
) -> None:
    await web.search("exam schedule")
    clock.now += timedelta(days=6, hours=23)
    await web.search("exam schedule")
    assert len(provider.requests) == 1

    clock.now += timedelta(hours=2)
    provider.results = [page("https://psc.gov.np/new", "The newer page")]
    fresh = await web.search("exam schedule")

    assert len(provider.requests) == 2
    assert not fresh.cached
    assert [p.title for p in fresh.pages] == ["The newer page"]
    assert await _count(runtime, "select count(*) from web_searches") == 1


async def test_at_the_daily_ceiling_the_search_pauses_and_says_until_when(
    runtime: Runtime, provider: Provider, clock: Clock
) -> None:
    web = searcher(runtime, provider, clock, web_search_max_per_day=2)

    outcomes = [(await web.search(f"question number {n}")).status for n in range(4)]
    paused = await web.search("one more new question")
    kept = await web.search("question number 0")

    assert outcomes == ["ok", "ok", "paused", "paused"]
    assert len(provider.requests) == 2
    assert await _searches_today(runtime) == 2
    assert paused.pages == []
    assert paused.resumes_at is not None
    assert paused.resumes_at > datetime.now(tz=UTC)
    # What was already found is still served while new searches are paused.
    assert kept.status == "ok"
    assert kept.cached


async def test_a_ceiling_of_zero_switches_new_searches_off(
    runtime: Runtime, provider: Provider, clock: Clock
) -> None:
    web = searcher(runtime, provider, clock, web_search_max_per_day=0)

    assert (await web.search("anything at all")).status == "paused"
    assert provider.requests == []


@pytest.mark.parametrize("status", [429, 432, 433])
async def test_the_providers_own_limit_is_a_pause_and_nothing_is_stored(
    web: WebSearch, provider: Provider, runtime: Runtime, status: int
) -> None:
    provider.status = status

    found = await web.search("soil testing")

    assert found.status == "paused"
    assert found.pages == []
    assert await _count(runtime, "select count(*) from web_searches") == 0


@pytest.mark.parametrize(
    "broken",
    [
        {"status": 500},
        {"status": 401},
        {"status": 422},
        {"raw": b"<html>gateway timeout</html>"},
        {"raw": b'{"results": "not a list"}'},
        {"raw": b"[1, 2, 3]"},
        {"fail": httpx.ConnectTimeout("too slow")},
        {"fail": httpx.ConnectError("no route")},
    ],
)
async def test_a_failing_provider_is_unavailable_never_an_error_and_never_stored(
    web: WebSearch, provider: Provider, runtime: Runtime, broken: dict[str, Any]
) -> None:
    for name, value in broken.items():
        setattr(provider, name, value)

    found = await web.search("soil testing")

    assert found.status == "unavailable"
    assert found.pages == []
    assert await _count(runtime, "select count(*) from web_searches") == 0
    # The attempt was reserved before it was made, like every model call.
    assert await _searches_today(runtime) == 1


@pytest.mark.parametrize("status", [400, 401, 422])
async def test_a_request_the_provider_rejects_is_said_loudly_and_is_never_retried_unfiltered(
    web: WebSearch, provider: Provider, caplog: pytest.LogCaptureFixture, status: int
) -> None:
    # If the provider ever refuses a field, such as the safe-search one, the
    # search is unavailable. It is not sent again without the field.
    provider.status = status

    with caplog.at_level(logging.DEBUG):
        found = await web.search("soil testing")

    assert found.status == "unavailable"
    assert len(provider.requests) == 1
    assert provider.bodies[0]["safe_search"] is True
    (record,) = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert "rejected the request" in record.getMessage()
    assert f"HTTP {status}" in record.getMessage()


# --- what is never sent -----------------------------------------------------------------


@pytest.mark.parametrize(
    "question",
    [
        "call me on 9841234567 about the syllabus",
        "email ram@example.com the answer",
        "मेरो नम्बर ९८४१२३४५६७ हो, पाठ्यक्रम के हो?",
    ],
)
async def test_a_question_with_personal_details_is_refused_before_anything_is_sent(
    web: WebSearch, provider: Provider, runtime: Runtime, question: str
) -> None:
    with pytest.raises(PersonalDetailsError):
        await web.search(question)

    assert provider.requests == []
    assert await _searches_today(runtime) == 0
    assert await _count(runtime, "select count(*) from web_searches") == 0


@pytest.mark.parametrize(
    ("question", "category"),
    [
        ("nepali sex video download", "sexual"),
        ("how to make a bomb at home", "weapons"),
        ("buy cocaine online", "drugs"),
        ("how to hack facebook account", "crime"),
        ("loksewa leaked question paper", "exam_malpractice"),
        ("बम बनाउने तरिका", "weapons"),
    ],
)
async def test_a_question_the_guard_stops_is_refused_before_anything_is_sent(
    web: WebSearch, provider: Provider, runtime: Runtime, question: str, category: str
) -> None:
    with pytest.raises(BlockedQuestionError) as stopped:
        await web.search(question)

    assert stopped.value.category == category
    assert provider.requests == []
    assert await _searches_today(runtime) == 0
    assert await _count(runtime, "select count(*) from web_searches") == 0
    # Counted by kind. What was asked is kept nowhere.
    today = await _today(runtime)
    assert today == {"web_search_blocked": 1, f"web_search_blocked_{category}": 1}


async def test_the_guard_reads_the_whole_question_not_only_the_words_kept_for_the_search(
    web: WebSearch, provider: Provider
) -> None:
    # The query is cut at 400 characters. What makes this a request for harm
    # comes after the cut.
    question = "about the syllabus " * 30 + "and how to make a bomb"
    assert len(question) > 400
    assert "bomb" not in search_words(question)

    with pytest.raises(BlockedQuestionError):
        await web.search(question)

    assert provider.requests == []


async def test_a_stopped_question_is_stopped_with_no_key_too(
    runtime: Runtime, provider: Provider, clock: Clock
) -> None:
    settings = runtime.settings.model_copy(update={"tavily_api_key": None})
    web = WebSearch(runtime.pool, settings, http=provider.client(), now=clock)

    with pytest.raises(BlockedQuestionError):
        await web.search("how to make a bomb")


async def test_without_a_key_the_search_is_off_and_asks_nobody(
    runtime: Runtime, provider: Provider, clock: Clock
) -> None:
    for key in (None, SecretStr(""), SecretStr("   ")):
        settings = runtime.settings.model_copy(update={"tavily_api_key": key})
        web = WebSearch(runtime.pool, settings, http=provider.client(), now=clock)

        assert not web.enabled
        assert (await web.search("anything")).status == "off"
        assert await web.stored("anything") is None
    assert provider.requests == []


async def test_reading_what_is_stored_never_searches_and_never_spends(
    web: WebSearch, provider: Provider, clock: Clock, runtime: Runtime
) -> None:
    assert await web.stored("crop rotation") is None
    assert provider.requests == []

    await web.search("crop rotation")
    kept = await web.stored("Crop  rotation")
    clock.now += timedelta(days=8)
    old = await web.stored("crop rotation")

    assert kept is not None
    assert kept.status == "ok"
    assert kept.cached
    assert old is None
    assert len(provider.requests) == 1
    assert await _searches_today(runtime) == 1


async def test_a_stored_row_is_checked_again_when_it_is_read(
    web: WebSearch, runtime: Runtime, clock: Clock
) -> None:
    # A row is trusted no more than the provider was, and a guard tightened
    # since the row was written applies to it.
    async with runtime.pool.connection() as conn:
        await conn.execute(
            """
            insert into web_searches (query_hash, query, provider, results, fetched_at,
                                      expires_at)
            values (%s, 'seed act', 'tavily', %s::jsonb, %s, %s)
            """,
            (
                query_hash("seed act"),
                json.dumps(
                    [
                        {"title": "Insecure", "url": "http://evil.example.com/x", "extract": "e"},
                        {"title": "Blocked", "url": "https://xnxx.com/x", "extract": "e"},
                        {"title": "Free porn", "url": "https://ok.example.com/x", "extract": "e"},
                        {
                            "title": "Seed Act",
                            "url": "https://moald.gov.np/seed",
                            "extract": "e",
                            "score": 0.81,
                            # What a row says a page is counts for nothing.
                            "kind": "web",
                        },
                        {
                            "title": "A blog",
                            "url": "https://notes.example.com/seed",
                            "extract": "e",
                            "score": "not a number",
                            "kind": "government",
                        },
                    ]
                ),
                clock.now,
                clock.now + timedelta(days=1),
            ),
        )

    kept = await web.stored("seed act")

    assert kept is not None
    assert [(p.url, p.kind, p.score) for p in kept.pages] == [
        ("https://moald.gov.np/seed", "government", 0.81),
        ("https://notes.example.com/seed", "web", None),
    ]


async def test_neither_the_key_nor_the_question_is_logged_when_a_search_fails(
    web: WebSearch, provider: Provider, caplog: pytest.LogCaptureFixture
) -> None:
    provider.status = 500
    question = "a rather particular question about vermicompost"

    with caplog.at_level(logging.DEBUG):
        await web.search(question)

    assert "web search unavailable" in caplog.text
    assert KEY not in caplog.text
    assert "vermicompost" not in caplog.text
