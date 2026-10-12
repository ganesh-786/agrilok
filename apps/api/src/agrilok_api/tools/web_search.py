"""Web pages for a question the library could not answer (ADR-0014, ADR-0015, ADR-0016).

What this returns is a list of pages to read, never an answer. Each page
carries the extract the search returned for it and, where the search gives
one, a score for how well it matches the question, and is shown to the
student as something agrilok has not reviewed. No model is given any of it.

Two searches can be asked, in this order:

- The whole web, with government sites preferred (ADR-0015). It needs a key
  and spends a daily allowance.
- Wikipedia's own search (ADR-0016). It needs no key. It is asked when the
  first has no key, has used up its day or has failed, so that a refused
  student is not left with nothing. It finds pages about things a question
  names, and little else.

Four promises are kept here and nowhere else, so that every caller gets them,
including an MCP client that is not the API:

- A question with personal details is refused before anything is sent.
- A question the guard stops (tools/web_guard.py) is refused before anything
  is sent, and the caller is told which kind of request it was.
- A result is kept only if its address is a plain https page on a public
  host that the guard allows, and its title and extract pass the guard too.
  A search is asked to filter where it can, and is not trusted to have.
- A search is spent only when no stored result is still fresh and its ceiling
  has room. Otherwise the caller is told so, not kept waiting.

The first search's terms let it keep what it is sent and learn from it (read
2026-10-08), which is why the first promise comes first.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import re
import time
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx
from psycopg.types.json import Jsonb

from agrilok_api.clients import RateLimiter
from agrilok_api.tools import web_guard
from agrilok_core import quota
from agrilok_core.connections import client_limits
from agrilok_core.db import Pool
from agrilok_core.pii import find_personal_data
from agrilok_core.quota import QuotaExceededError
from agrilok_core.settings import Settings
from agrilok_core.text import is_devanagari, question_key, search_terms

log = logging.getLogger(__name__)

PROVIDER = "tavily"
FALLBACK = "wikipedia"
GOVERNMENT_DOMAIN = "gov.np"
# Part of the cache key, so a change of scope, filter or provider never serves
# rows that were fetched under the old one, and what one search found is never
# served as the other's. For the first search "2" is the open web behind the
# guard; "1" was gov.np only (ADR-0014). For the second, "2" asks a second way
# before it says nothing was named; under "1", "what is agronomy on this
# phase" was stored as having no page (2026-10-12).
_SCOPES = {PROVIDER: f"{PROVIDER}|web|safe|2", FALLBACK: f"{FALLBACK}|named|2"}

# The provider advises short queries (its limit is 1,500 characters). A pasted
# multiple-choice question with its options runs longer than is useful.
MAX_QUERY_CHARS = 400
MAX_TITLE_CHARS = 200
# Two or three lines in the Ask panel: enough to tell what a page is about.
# It was 600, a paragraph a page. The provider's extracts ran to 1,500
# characters in 60 results sampled on 2026-10-12, and five of them under a
# refusal was more than a student could take in.
MAX_EXTRACT_CHARS = 220
# Rows are useless long before this; it only stops the table growing for ever.
_FORGET_AFTER = timedelta(days=30)
# How often one process clears those rows out. Done with every search it was a
# trip to the database that every student waited for and almost none needed.
_FORGET_EVERY = timedelta(hours=1)
# The least time worth starting a second request to Wikipedia in. Its search
# answered in 0.4 to 1.1 seconds on a connection already open (2026-10-12).
_SECOND_ASK_NEEDS_SECONDS = 1.5
# Unicode's embedding, override and isolate controls (U+202A to U+202E and
# U+2066 to U+2069), and the two direction marks.
_REORDERING = frozenset(
    [chr(c) for c in range(0x202A, 0x202F)] + [chr(c) for c in range(0x2066, 0x206A)] + ["‎", "‏"]
)
# What a search writes where it left words out of an extract: "...", "…" or
# "[...]", at the start, the end or between two passages.
_ELISION = re.compile(r"\s*(?:\[\s*(?:\.{3}|…)\s*\]|\.{3,}|…)\s*")
# The end of a sentence, in English or Nepali, with more text after it.
_SENTENCE_END = re.compile(r"[.!?।](?=\s)")
# One label of a host name as it is registered: letters, digits and hyphens,
# which also covers the "xn--" form of a name in another script.
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
# Endings that are not on the public web: reserved names (RFC 2606, RFC 6761,
# RFC 6762) and the ones private networks commonly use.
_PRIVATE_ENDINGS = frozenset(
    {"localhost", "local", "internal", "intranet", "lan", "home", "corp", "test", "invalid"}
    | {"example"}
)
# A word as a person types it: letters, digits and the Devanagari block with
# its vowel signs (the same class the guard reads with).
_WORD = re.compile("(?:[^\\W_]|[ऀ-ॣ०-ॿ])+")
# The two Wikipedias that are asked: English, and Nepali for a question
# written in Devanagari. Fixed, so a question can never choose where a
# request goes.
WIKIPEDIA_HOSTS: Mapping[str, str] = {"en": "en.wikipedia.org", "ne": "ne.wikipedia.org"}

Status = Literal["ok", "none", "blocked", "paused", "unavailable", "off"]
Kind = Literal["government", "web"]
Match = Literal["high", "medium", "low"]

# Where the provider's 0 to 1 relevance score is cut into the three words a
# student sees. 0.7 is the provider's own example of a cut for keeping only
# relevant results (its search best practices, read 2026-10-09). 0.4 is this
# project's choice and has not been measured against real results: see
# ADR-0015, "Verification".
HIGH_MATCH = 0.7
MEDIUM_MATCH = 0.4
_BAND_ORDER: dict[Match | None, int] = {"high": 0, "medium": 1, "low": 2, None: 3}


class PersonalDetailsError(ValueError):
    """The question looks as if it carries a phone number or an email. Nothing was sent."""


class BlockedQuestionError(ValueError):
    """The guard stopped the question (tools/web_guard.py). Nothing was sent."""

    def __init__(self, category: web_guard.Category) -> None:
        super().__init__(f"this question is not searched for on the web ({category})")
        self.category = category


class WebSearchError(RuntimeError):
    """The provider could not be reached or did not answer usably."""


class WebSearchLimitError(WebSearchError):
    """The provider says the plan's allowance, or its rate limit, is used up."""


class WebSearchRejectedError(WebSearchError):
    """The provider refused the request itself: a parameter it does not accept, or the key."""


class _HeldError(Exception):
    """Our own ceiling on requests to Wikipedia has no room for another just now."""


@dataclass(frozen=True)
class WebPage:
    title: str
    url: str
    host: str
    # What the search returned about the page. Not a quotation anyone here checked.
    extract: str
    # A government site (a host under gov.np) or any other site.
    kind: Kind = "web"
    # The provider's relevance score, 0 to 1: how well the page matches the
    # question. It says nothing about whether the page is right.
    score: float | None = None

    @property
    def match(self) -> Match | None:
        return match_band(self.score)


@dataclass(frozen=True)
class WebPages:
    """The outcome of one search.

    "ok" has pages. "none" means the search ran and nothing it found could be
    shown. "blocked" means the guard stopped the question and `blocked` names
    why. "paused" means today's ceiling is used up, or the provider's is.
    "off" means no search is switched on. "unavailable" is a failure of the
    moment.
    """

    status: Status
    pages: list[WebPage] = field(default_factory=list)
    provider: str | None = None
    fetched_at: datetime | None = None
    cached: bool = False
    resumes_at: datetime | None = None
    blocked: web_guard.Category | None = None


def _plain(value: Any, limit: int) -> str:
    """Text from outside as one clean line, cut at a word. Never markup: it is shown as text."""
    if not isinstance(value, str):
        return ""
    text = unicodedata.normalize("NFC", value)
    # Control characters become spaces. Characters that reorder text on screen
    # are removed, since they can make a line read as something it is not. The
    # joiners Devanagari needs for its conjuncts (U+200C, U+200D) are kept.
    text = "".join(
        " " if unicodedata.category(ch) == "Cc" else ch for ch in text if ch not in _REORDERING
    )
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0] or text[:limit]
    return cut.rstrip(" ,;:.।") + "…"


def _extract(value: Any) -> str:
    """The search's extract as a line or two: what a page is about, not the page.

    Cut at the end of a sentence where one ends in the second half of the
    room there is, otherwise at a word. Reading back what this returned
    gives the same text, so a stored page reads as it did when it arrived.
    """
    # A gap between two passages is kept, as one mark with room around it.
    text = _ELISION.sub(" … ", _plain(value, 20 * MAX_EXTRACT_CHARS)).strip()
    # An extract that opens in the middle of something says so with nothing,
    # and one that was cut short carries its mark on the last word.
    text = text.lstrip("… ")
    if text.endswith(" …"):
        text = text[:-2] + "…"
    if len(text) <= MAX_EXTRACT_CHARS:
        return text
    head = text[:MAX_EXTRACT_CHARS]
    ends = [found.end() for found in _SENTENCE_END.finditer(head)]
    if ends and ends[-1] >= MAX_EXTRACT_CHARS // 2:
        return head[: ends[-1]]
    cut = head.rsplit(" ", 1)[0] or head
    return cut.rstrip(" ,;:.।…") + "…"


def search_words(question: str) -> str:
    """The question as it is sent to the search: one line, cut at a word."""
    return _plain(question, MAX_QUERY_CHARS).rstrip("…").strip()


def query_hash(words: str, provider: str = PROVIDER) -> str:
    return hashlib.sha256(f"{_SCOPES[provider]}|{question_key(words)}".encode()).hexdigest()


def content_words(question: str) -> str:
    """The words of a question that say what it is about, as the student wrote them.

    "who is donald trump" searched as it stands finds pages that happen to
    contain "who" and "is"; searched as "donald trump" it finds the page.
    Which words carry nothing is decided by the same list retrieval uses
    (agrilok_core.text), for both languages. It also means fewer of a
    student's words leave the machine.
    """
    kept = [word for word in _WORD.findall(question) if search_terms(word)]
    return " ".join(kept)


def any_of(words: str) -> str | None:
    """`words` as a search for pages with any one of them, or None if that is no different.

    Wikipedia's search wants every word it is given to be in the page. One
    word that is not about the subject then hides the page the question
    names: "agronomy phase", from "what is agronomy on this phase", returned
    fifteen pages and "Agronomy" was not one of them, while "agronomy OR
    phase" returned it second (2026-10-12). Asked this way first it does
    worse: "capital OR France" did not return "France" in its fifteen, and
    "capital France" did. So it is the second way of asking, used only when
    the first named nothing.

    The words come from `content_words`, which keeps letters and digits only,
    so nothing in them can be read as part of the search's own syntax.
    """
    each = words.split()
    return " OR ".join(each) if len(each) > 1 else None


def named_in(question: str, title: str) -> bool:
    """Whether a page's title is something the question itself names.

    A search of an encyclopedia by the words of a question returns any page
    those words appear in. Asked for the dose of urea for rice, Wikipedia
    returned "Melamine" and "Caffeine" (2026-10-09). There is no score to
    tell a student those are poor matches, so they are not shown at all: a
    page is kept only when every word of its title is in the question. For
    "who is donald trump" that keeps "Donald Trump" and drops "Trump family".
    Words are compared the way retrieval compares them, so "pests" names
    "Pest" and a Nepali word with a case ending names the bare word.

    The words in brackets count too. "Capital (film)" came back for "what is
    the capital of France" (2026-10-09): the brackets are how Wikipedia says
    which of several things a page is about, and a question that does not
    say "film" is not asking about that one.
    """
    asked = set(search_terms(question))
    named = set(search_terms(title))
    return bool(named) and named <= asked


def _public_host(host: str) -> bool:
    """A registered name on the public web: not an address, not a private name."""
    if len(host) > 253 or "." not in host:
        return False
    labels = host.split(".")
    if not all(_LABEL.fullmatch(label) for label in labels):
        return False
    ending = labels[-1]
    # An ending of digits is an IP address written as a name.
    return not ending.isdigit() and ending not in _PRIVATE_ENDINGS


def _score(value: Any) -> float | None:
    """The provider's relevance score as a number from 0 to 1, or None if it sent none."""
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return round(min(1.0, max(0.0, float(value))), 4)


def match_band(score: float | None) -> Match | None:
    """The score as a word. None when the provider sent no score: nothing is made up."""
    if score is None:
        return None
    if score >= HIGH_MATCH:
        return "high"
    return "medium" if score >= MEDIUM_MATCH else "low"


def web_page(raw: Mapping[str, Any]) -> WebPage | None:
    """A provider result as a page to show, or None if it must not be shown.

    The address is taken apart and checked here, not matched as text:
    "psc.gov.np.example.com" and "example.com/psc.gov.np" are not government
    sites, and neither is anything that needs a browser to disagree with this
    parser about where the host ends.
    """
    url = raw.get("url")
    if not isinstance(url, str):
        return None
    url = url.strip()
    # A backslash, a space or a control character is how one parser is made to
    # see a different host than another. No real page address needs them.
    if not url or any(ch == "\\" or ch.isspace() or ord(ch) < 0x21 for ch in url):
        return None
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme != "https" or parts.username is not None or parts.password is not None:
        return None
    if port not in (None, 443):
        return None
    host = (parts.hostname or "").lower().rstrip(".")
    if not _public_host(host) or not web_guard.host_allowed(host):
        return None
    named = host.removeprefix("www.")
    title = _plain(raw.get("title"), MAX_TITLE_CHARS)
    extract = _extract(raw.get("content"))
    if not web_guard.text_allowed(title, extract):
        return None
    government = host == GOVERNMENT_DOMAIN or host.endswith(f".{GOVERNMENT_DOMAIN}")
    return WebPage(
        title=title or named,
        url=parts.geturl(),
        host=named,
        extract=extract,
        kind="government" if government else "web",
        score=_score(raw.get("score")),
    )


def web_pages(results: list[Any], limit: int, *, one_a_site: bool = False) -> list[WebPage]:
    """The pages among `results` that are worth showing, in the order they are shown.

    Best match first, by band. Inside a band a government page comes before
    any other, and then the higher score. So an authority is preferred among
    pages that match about equally, and never lifted above a page that
    matches the question much better than it does.

    A page the search itself scored a weak match is left out, so a short
    list is not padded with them. Of 60 results for six study questions on
    2026-10-12, 13 were under the medium cut: by their titles nine were
    catalogue records, reports or another subject, and four were on the
    subject. The cut gives those up (ADR-0015, "First run with a search
    key"). A page that came with no score is kept: something else chose it.

    `one_a_site` keeps only the best page from each site. The open search
    returned two pages from one site for six of the seven questions asked
    that day.
    """
    pages: list[WebPage] = []
    seen: set[str] = set()
    for raw in results:
        page = web_page(raw) if isinstance(raw, Mapping) else None
        if page is None or page.url in seen or page.match == "low":
            continue
        seen.add(page.url)
        pages.append(page)
    # The sort is stable: pages it cannot tell apart keep the provider's order,
    # which is also the order of pages that came with no score at all.
    pages.sort(
        key=lambda page: (
            _BAND_ORDER[page.match],
            0 if page.kind == "government" else 1,
            -(page.score or 0.0),
        )
    )
    if one_a_site:
        best: dict[str, WebPage] = {}
        for page in pages:
            # The first seen is the best: the pages are already in order.
            best.setdefault(page.host, page)
        pages = list(best.values())
    return pages[:limit]


class TavilyClient:
    """The one place that talks to the search provider. The key never leaves a header."""

    # Tavily's documented codes for "no more searches": rate limited, key or
    # plan limit exceeded, pay-as-you-go limit exceeded (API reference, read
    # 2026-10-08).
    _LIMIT_STATUS = frozenset({429, 432, 433})
    # Its codes for a request it will not run as written: invalid, bad or
    # missing key, failed validation.
    _REJECTED_STATUS = frozenset({400, 401, 422})

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        timeout_seconds: float,
        http: httpx.AsyncClient,
    ) -> None:
        self._api_key = api_key
        self._url = f"{base_url.rstrip('/')}/search"
        self._timeout = timeout_seconds
        self._http = http

    async def search(self, words: str, *, max_results: int) -> list[Any]:
        # Every field below is from the provider's API reference as read on
        # 2026-10-09. None of them has been run against the live service from
        # this repository yet: see ADR-0015, "Verification".
        body = {
            "query": words,
            "topic": "general",
            "search_depth": "basic",  # one credit
            # "Whether to filter out adult or unsafe content from results."
            # Supported at this depth. Never dropped to make a search succeed.
            "safe_search": True,
            # The whole web, with government sites first where they have the
            # answer: "prefer" also searches outside the listed domains.
            "include_domains": [GOVERNMENT_DOMAIN],
            "include_domains_mode": "prefer",
            "exclude_domains": list(web_guard.EXCLUDED_DOMAINS),
            # A boost, not a filter. Only offered for the general topic.
            "country": "nepal",
            # More than is shown, because many are dropped on arrival: weak
            # matches, a second page from one site, what the guard refuses.
            # The number asked for does not change what a search costs.
            "max_results": min(20, max(10, max_results * 2)),
            # The provider can write an answer of its own. It is never asked to.
            "include_answer": False,
            "include_raw_content": False,
            "include_images": False,
        }
        try:
            response = await self._http.post(
                self._url,
                headers={"authorization": f"Bearer {self._api_key}"},
                json=body,
                timeout=self._timeout,
            )
        except httpx.HTTPError as exc:
            raise WebSearchError(f"network error: {type(exc).__name__}") from None
        if response.status_code in self._LIMIT_STATUS:
            raise WebSearchLimitError(f"HTTP {response.status_code}")
        if response.status_code in self._REJECTED_STATUS:
            raise WebSearchRejectedError(f"HTTP {response.status_code}")
        if response.status_code >= 400:
            raise WebSearchError(f"HTTP {response.status_code}")
        try:
            payload = response.json()
        except ValueError:
            raise WebSearchError("the reply was not JSON") from None
        results = payload.get("results") if isinstance(payload, dict) else None
        if not isinstance(results, list):
            raise WebSearchError("the reply had no results list")
        return results


class WikipediaClient:
    """Wikipedia's own search, asked the way Wikipedia asks programs to ask (ADR-0016).

    Its rules for programs, as read on 2026-10-09 (mediawiki.org, "API:Etiquette",
    and the Wikimedia Foundation User-Agent Policy):

    - Say who you are. Every request names this project and gives a contact;
      a program that does not "may be blocked without notice".
    - One request at a time. "Making your requests in series rather than in
      parallel ... should result in a safe request rate." A lock holds that
      for the whole process.
    - Step aside when the servers are busy (`maxlag`), and do not retry into
      them: a busy or limiting reply ends this search.
    - Keep what you were given. The caller stores every result for days.

    Wikipedia's robots.txt asks crawlers to stay out of `/w/`, where this API
    lives. That file speaks to programs that walk a site's pages. This is one
    question to the interface Wikipedia publishes for programs, under the
    rules it publishes for them, and it is recorded as such in ADR-0016.
    """

    # The search itself takes at most 300 characters.
    _MAX_WORDS = 300
    # What Wikipedia says when it will not answer just now.
    _BUSY = frozenset({"maxlag", "ratelimited", "readonly"})

    def __init__(self, *, user_agent: str, timeout_seconds: float, http: httpx.AsyncClient) -> None:
        self._user_agent = user_agent
        self._timeout = timeout_seconds
        self._http = http
        self._one_at_a_time = asyncio.Lock()

    async def search(
        self, words: str, *, max_results: int, timeout_seconds: float | None = None
    ) -> list[dict[str, Any]]:
        """Pages for `words`, best first, each with the opening of its article.

        `timeout_seconds` shortens the wait for this one request, for a caller
        that has already spent part of its time.
        """
        host = WIKIPEDIA_HOSTS["ne" if is_devanagari(words) else "en"]
        params: dict[str, str | int] = {
            "action": "query",
            "format": "json",
            "formatversion": 2,
            "utf8": 1,
            "maxlag": 5,
            # Search articles, and bring back each one's address and opening
            # sentences in the same request.
            "generator": "search",
            "gsrsearch": words[: self._MAX_WORDS],
            "gsrnamespace": 0,
            # More than is shown: most are dropped for not being named in the question.
            "gsrlimit": min(20, max_results * 3),
            "prop": "extracts|info|pageprops",
            "inprop": "url",
            # Whether a page is only a list of the things a word can mean.
            "ppprop": "disambiguation",
            # Plain text, never markup, and only the first sentences: a pointer
            # to the article, not a copy of it.
            "exintro": 1,
            "explaintext": 1,
            "exsentences": 2,
            "exlimit": "max",
        }
        async with self._one_at_a_time:
            try:
                response = await self._http.get(
                    f"https://{host}/w/api.php",
                    params=params,
                    headers={"user-agent": self._user_agent, "accept": "application/json"},
                    timeout=(
                        self._timeout
                        if timeout_seconds is None
                        else min(self._timeout, timeout_seconds)
                    ),
                )
            except httpx.HTTPError as exc:
                raise WebSearchError(f"network error: {type(exc).__name__}") from None
        if response.status_code == 429:
            raise WebSearchLimitError("HTTP 429")
        if response.status_code >= 400:
            raise WebSearchError(f"HTTP {response.status_code}")
        try:
            payload = response.json()
        except ValueError:
            raise WebSearchError("the reply was not JSON") from None
        if not isinstance(payload, dict):
            raise WebSearchError("the reply was not an object")
        error = payload.get("error")
        if isinstance(error, dict):
            code = str(error.get("code"))
            if code in self._BUSY:
                raise WebSearchLimitError(code)
            raise WebSearchError(f"the search reported {code}")
        query = payload.get("query")
        # No "query" at all is how the API says nothing was found.
        found = query.get("pages") if isinstance(query, dict) else []
        if not isinstance(found, list):
            raise WebSearchError("the reply had no list of pages")
        results: list[tuple[int, dict[str, Any]]] = []
        for page in found:
            if not isinstance(page, dict):
                continue
            # "Capital may refer to:" is a signpost, not a page to read.
            props = page.get("pageprops")
            if isinstance(props, dict) and "disambiguation" in props:
                continue
            address = page.get("fullurl")
            # Only a page on the Wikipedia that was asked: a reply that points
            # anywhere else is not what was asked for.
            if not isinstance(address, str) or urlsplit(address).hostname != host:
                continue
            rank = page.get("index")
            results.append(
                (
                    rank if isinstance(rank, int) else len(found),
                    {"url": address, "title": page.get("title"), "content": page.get("extract")},
                )
            )
        # The API lists pages by id. `index` is the place the search gave each.
        return [result for _, result in sorted(results, key=lambda pair: pair[0])]


def _now() -> datetime:
    return datetime.now(tz=UTC)


class WebSearch:
    """Search the web for a question, behind a guard, a cache and a ceiling."""

    def __init__(
        self,
        pool: Pool,
        settings: Settings,
        *,
        http: httpx.AsyncClient | None = None,
        now: Callable[[], datetime] = _now,
    ) -> None:
        self._pool = pool
        self._settings = settings
        self._now = now
        self._owns_http = http is None
        self._http = http or httpx.AsyncClient(limits=client_limits())
        self._forgot_at: datetime | None = None
        self._client: TavilyClient | None = None
        if settings.web_search_configured and settings.tavily_api_key is not None:
            self._client = TavilyClient(
                api_key=settings.tavily_api_key.get_secret_value().strip(),
                base_url=settings.tavily_api_url,
                timeout_seconds=settings.web_search_timeout_seconds,
                http=self._http,
            )
        self._fallback: WikipediaClient | None = None
        if settings.web_search_fallback == FALLBACK:
            self._fallback = WikipediaClient(
                user_agent=settings.web_search_user_agent,
                timeout_seconds=settings.web_search_timeout_seconds,
                http=self._http,
            )
        # Our own ceiling on new fallback searches. Wikipedia sets none.
        self._fallback_rate = RateLimiter([(max(settings.web_search_fallback_per_minute, 1), 60.0)])

    @property
    def enabled(self) -> bool:
        return self._client is not None or self._fallback is not None

    @property
    def side_by_side(self) -> bool:
        """Whether a search is worth starting before the library has answered.

        The search that needs a key is slow enough to start early, and its
        allowance is ours to spend. Wikipedia is quick and is not ours: it
        is asked only once the library has refused, so a question the
        library answers never leaves for it.
        """
        return self._client is not None

    @property
    def providers(self) -> list[str]:
        """The searches that are switched on, in the order they are asked."""
        return [
            name
            for name, client in ((PROVIDER, self._client), (FALLBACK, self._fallback))
            if client is not None
        ]

    async def close(self) -> None:
        if self._owns_http:
            await self._http.aclose()

    async def _stored_from(self, words: str, provider: str) -> WebPages | None:
        async with self._pool.connection() as conn:
            cur = await conn.execute(
                "select provider, results, fetched_at from web_searches "
                "where query_hash = %s and expires_at > %s",
                (query_hash(words, provider), self._now()),
            )
            row = await cur.fetchone()
        if row is None:
            return None
        # Read back through the same check as on arrival: a row is never
        # trusted more than the provider was, and a guard that has been
        # tightened since applies to what was stored before.
        pages = web_pages(
            [
                {
                    "url": p.get("url"),
                    "title": p.get("title"),
                    "content": p.get("extract"),
                    "score": p.get("score"),
                }
                for p in row["results"]
                if isinstance(p, dict)
            ],
            self._settings.web_search_max_results,
            one_a_site=provider == PROVIDER,
        )
        return WebPages(
            status="ok" if pages else "none",
            pages=pages,
            provider=row["provider"],
            fetched_at=row["fetched_at"],
            cached=True,
        )

    async def stored(self, question: str) -> WebPages | None:
        """A result already stored and still fresh, or None. Never searches, never spends.

        What the first search found is preferred. What the second found is
        used when the first has nothing on file, or found no page to show.
        """
        words = search_words(question)
        if not words:
            return None
        best: WebPages | None = None
        for provider in self.providers:
            kept = await self._stored_from(words, provider)
            if kept is None:
                continue
            if kept.status == "ok":
                return kept
            best = best or kept
        return best

    async def _store(self, words: str, provider: str, pages: list[WebPage], at: datetime) -> None:
        async with self._pool.connection() as conn:
            await conn.execute(
                """
                insert into web_searches (query_hash, query, provider, results, fetched_at,
                                          expires_at)
                values (%(hash)s, %(query)s, %(provider)s, %(results)s, %(at)s, %(until)s)
                on conflict (query_hash) do update set
                    query = excluded.query, provider = excluded.provider,
                    results = excluded.results, fetched_at = excluded.fetched_at,
                    expires_at = excluded.expires_at
                """,
                {
                    "hash": query_hash(words, provider),
                    "query": words,
                    "provider": provider,
                    "results": Jsonb(
                        [
                            {
                                "title": p.title,
                                "url": p.url,
                                "host": p.host,
                                "extract": p.extract,
                                "kind": p.kind,
                                "score": p.score,
                            }
                            for p in pages
                        ]
                    ),
                    "at": at,
                    "until": at + timedelta(days=self._settings.web_search_cache_days),
                },
            )
            if self._forgot_at is None or at - self._forgot_at >= _FORGET_EVERY:
                self._forgot_at = at
                await conn.execute(
                    "delete from web_searches where expires_at < %s", (at - _FORGET_AFTER,)
                )

    async def search(self, question: str) -> WebPages:
        """Pages for `question`: from the store if fresh, else one search, or two.

        Never raises for a provider's sake. A failure is a status, because a
        caller showing a refusal should show it either way.
        """
        words = search_words(question)
        if not words:
            raise ValueError("there is nothing to search for")
        if find_personal_data(words):
            raise PersonalDetailsError("the question looks as if it contains personal details")
        # The whole question is judged, not only the words kept for the query:
        # what makes a request harmful can come after the cut.
        stopped = web_guard.check_question(question)
        if stopped is not None:
            await self.count_blocked(stopped)
            raise BlockedQuestionError(stopped)
        if not self.enabled:
            return WebPages(status="off")

        if self._client is None:
            return await self._search_wikipedia(words)
        found = await self._search_web(words)
        # The first search ran: what it found, or that it found nothing, stands.
        if found.status in ("ok", "none") or self._fallback is None:
            return found
        # It is paused or failed. Ask the keyless one, and if that has no page
        # either, say what stopped the first: that is the more useful thing to
        # tell a student who will look elsewhere.
        second = await self._search_wikipedia(words)
        return second if second.status == "ok" else found

    async def _search_web(self, words: str) -> WebPages:
        """The whole web, through the provider that needs a key."""
        if self._client is None:  # pragma: no cover - the caller has checked
            return WebPages(status="off")
        kept = await self._stored_from(words, PROVIDER)
        if kept is not None:
            await self._count("web_search_cache_hit")
            return kept

        # Reserved before the request, like every model call (ADR-0004): a
        # search that fails still used the provider's allowance.
        try:
            async with self._pool.connection() as conn:
                await quota.reserve(conn, "web_search", self._settings.web_search_max_per_day)
        except QuotaExceededError:
            await self._count("web_search_paused")
            return WebPages(status="paused", resumes_at=quota.next_reset())

        try:
            results = await self._client.search(
                words, max_results=self._settings.web_search_max_results
            )
        except WebSearchLimitError as exc:
            log.warning("web search paused by the provider: %s", exc)
            await self._count("web_search_paused")
            return WebPages(status="paused")
        except WebSearchRejectedError as exc:
            # Not a failure of the moment: every search will fail the same way
            # until the key or the request is put right.
            log.error(
                "the search provider rejected the request (%s): check TAVILY_API_KEY and the "
                "request fields in tools/web_search.py against its API reference",
                exc,
            )
            await self._count("web_search_error")
            return WebPages(status="unavailable")
        except WebSearchError as exc:
            # The words searched for are question text and are not logged.
            log.warning("web search unavailable: %s", exc)
            await self._count("web_search_error")
            return WebPages(status="unavailable")

        pages = web_pages(results, self._settings.web_search_max_results, one_a_site=True)
        log.info("web search kept %d of %d result(s)", len(pages), len(results))
        fetched_at = self._now()
        await self._store(words, PROVIDER, pages, fetched_at)
        await self._count_search("web_search", pages)
        return WebPages(
            status="ok" if pages else "none",
            pages=pages,
            provider=PROVIDER,
            fetched_at=fetched_at,
        )

    async def _search_wikipedia(self, words: str) -> WebPages:
        """Wikipedia, for pages about what the question names. Needs no key."""
        if self._fallback is None:  # pragma: no cover - the caller has checked
            return WebPages(status="off")
        kept = await self._stored_from(words, FALLBACK)
        if kept is not None:
            await self._count("web_fallback_cache_hit")
            return kept
        # Nothing left to look for once the words that carry nothing are gone
        # ("what is it?"): that is an answer, not a reason to ask anybody.
        asked = content_words(words)
        if not asked:
            return WebPages(status="none", provider=FALLBACK, fetched_at=self._now())
        if self._settings.web_search_fallback_per_minute <= 0 or (
            self._fallback_rate.hit(FALLBACK) is not None
        ):
            await self._count("web_fallback_held")
            return WebPages(status="unavailable")

        try:
            named = await self._named_by_wikipedia(words, asked)
        except _HeldError:
            await self._count("web_fallback_held")
            return WebPages(status="unavailable")
        except WebSearchLimitError as exc:
            log.warning("wikipedia search is busy: %s", exc)
            await self._count("web_fallback_error")
            return WebPages(status="unavailable")
        except WebSearchError as exc:
            log.warning("wikipedia search unavailable: %s", exc)
            await self._count("web_fallback_error")
            return WebPages(status="unavailable")

        pages = web_pages(named, self._settings.web_search_max_results)
        fetched_at = self._now()
        await self._store(words, FALLBACK, pages, fetched_at)
        await self._count_search("web_fallback", pages)
        return WebPages(
            status="ok" if pages else "none",
            pages=pages,
            provider=FALLBACK,
            fetched_at=fetched_at,
        )

    async def _named_by_wikipedia(self, words: str, asked: str) -> list[dict[str, Any]]:
        """The pages Wikipedia returns that the question names, asked one way, then another.

        First for pages with every word of `asked`. Only if that names nothing,
        for pages with any of them (see `any_of`). Both requests share the one
        wait a search is allowed, one after the other, so asking twice never
        keeps a student longer than asking once could.

        "Nothing is named" is only said when every way was asked. A second
        request that could not be made, or failed, leaves the search
        unfinished: it raises, so that nothing is stored as an answer.
        """
        if self._fallback is None:  # pragma: no cover - the caller has checked
            return []
        ways = [asked]
        second = any_of(asked)
        if second is not None:
            ways.append(second)
        allowed = self._settings.web_search_timeout_seconds
        # Half the wait at most, so a short wait still leaves room for a second request.
        needed = min(_SECOND_ASK_NEEDS_SECONDS, allowed / 2)
        started = time.monotonic()
        for n, way in enumerate(ways):
            left = allowed - (time.monotonic() - started)
            if n > 0:
                if left < needed:
                    raise WebSearchError("no time left to ask a second way")
                # A second request is a request: it counts against our own ceiling.
                if self._fallback_rate.hit(FALLBACK) is not None:
                    raise _HeldError
            try:
                # Around the whole request, the wait for its turn included:
                # httpx's own limit is for each step of a request, not for all of it.
                async with asyncio.timeout(left):
                    results = await self._fallback.search(
                        way,
                        max_results=self._settings.web_search_max_results,
                        timeout_seconds=left,
                    )
            except TimeoutError:
                raise WebSearchError("no reply in time") from None
            named = [r for r in results if named_in(words, str(r.get("title") or ""))]
            if named:
                return named
        return []

    async def _count_search(self, metric: str, pages: list[WebPage]) -> None:
        # One search, whether it found a page, and how many pages of each kind
        # were kept, so the share that comes from government sites can be
        # watched without storing a question.
        government = sum(1 for p in pages if p.kind == "government")
        counts = {metric: 1}
        if not pages:
            counts[f"{metric}_empty"] = 1
        if government:
            counts["web_pages_government"] = government
        if len(pages) > government:
            counts["web_pages_other"] = len(pages) - government
        # One statement, so one trip to the database however many counts.
        async with self._pool.connection() as conn:
            await conn.execute(*quota.bump_statement(counts))

    async def count_blocked(self, category: web_guard.Category) -> None:
        """Record that the guard stopped a question: how many, and of which kind.

        Counts only. What was asked is not stored anywhere (docs/privacy.md).
        """
        async with self._pool.connection() as conn:
            await conn.execute(
                *quota.bump_statement(
                    {"web_search_blocked": 1, f"web_search_blocked_{category}": 1}
                )
            )

    async def _count(self, metric: str) -> None:
        async with self._pool.connection() as conn:
            await quota.bump(conn, metric)
