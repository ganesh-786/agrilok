"""What runs for a question, decided by code and not by a model.

ADR-0014 (tools behind MCP), ADR-0015 (the open web behind a guard) and
ADR-0016 (a second search that needs no key).

A new question goes to two tools at the same moment: the reviewed library and
a search of the web. Then one rule is applied:

    the library answered      ->  the answer; the web result is discarded
    the library did not       ->  the refusal, with the web pages beside it

The pages are never an answer and never reach the model. They are something
to read when the library has nothing.

A search is not free: each one is sent to a third party and spends a daily
allowance. So it is not started when its result could only be thrown away
(the exact question already has a stored answer) or must never be sent: the
question carries personal details, or it is one the guard stops
(tools/web_guard.py). In the rare case that the stored answer turns out to be
unusable and the library refuses after all, the search runs then, one after
the other instead of side by side. That is also how it runs when the only
search switched on is the keyless one: Wikipedia is asked after the library
has refused, never beside it.

A question the guard stops is still asked of the library, which holds only
reviewed documents. If the library refuses, the response says the web was not
searched and which kind of request it was, so that nothing downstream offers
to search for it either.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time

from agrilok_api.schemas import AskResponse, WebResults
from agrilok_api.tools import web_guard
from agrilok_api.tools.host import ToolError, ToolHost
from agrilok_api.tools.server import web_results
from agrilok_api.tools.web_search import WebSearch
from agrilok_core import cache, quota
from agrilok_core.db import Pool
from agrilok_core.levels import ExamLevel
from agrilok_core.pii import find_personal_data
from agrilok_core.pipeline import clean_question

log = logging.getLogger(__name__)

# Refusals a page to read can help with: the library does not hold the answer,
# could not confirm one, or cannot write one just now. Left out on purpose:
# "personal_data" (the question must not go anywhere) and "blocked" (the
# provider judged the question itself unsafe). The web app keeps the same list
# for its fallback link (apps/web/lib/official-search.ts).
WEB_FOLLOWS = frozenset(
    {"no_sources", "model_insufficient", "support_check", "quota", "unavailable", "model_error"}
)


def web_may_follow(response: AskResponse) -> bool:
    if response.status == "answered":
        return False
    # A refusal always records its stage; one without is treated as "no sources".
    return (response.reason.code if response.reason else "no_sources") in WEB_FOLLOWS


async def _has_stored_answer(
    pool: Pool, level: ExamLevel, province: str | None, group: str | None, question: str
) -> bool:
    """Whether this exact question already has an answer on file.

    A yes is not a promise that it will be served: the pipeline still checks
    that its sources are unchanged. It is only reason enough not to spend a
    search whose result would almost always be discarded.
    """
    async with pool.connection() as conn:
        cur = await conn.execute(
            "select 1 from answers where question_hash = %s and status = 'answered' "
            "and invalidated_at is null limit 1",
            (cache.question_hash(level.value, province, group, question),),
        )
        return await cur.fetchone() is not None


def _ms(since: float) -> int:
    return round((time.perf_counter() - since) * 1000)


async def _search(host: ToolHost, question: str, took: dict[str, int]) -> WebResults:
    """The search tool, leaving in `took` how long it ran, however it ended."""
    started = time.perf_counter()
    try:
        return await host.search_web(question)
    finally:
        took["web_ms"] = _ms(started)


async def _discard(task: asyncio.Task[WebResults] | None) -> None:
    if task is None:
        return
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError, Exception):
        await task


async def _settle(task: asyncio.Task[WebResults]) -> WebResults | None:
    """The search's outcome. A failed search is "unavailable", never a failed request."""
    try:
        found = await task
    except Exception as exc:
        # A tool that reports an error, one that times out and one that breaks
        # outright all end the same way for the student: the refusal, without
        # pages. What the tool said is not logged, because a tool's error can
        # quote its arguments, and the argument here is the question.
        if isinstance(exc, ToolError | TimeoutError):
            log.warning("web search tool failed: %s", type(exc).__name__)
        else:
            log.error("web search tool raised %s", type(exc).__name__)
        return WebResults(status="unavailable")
    # "off" means no key is configured: there is nothing to say about the web at all.
    return None if found.status == "off" else found


async def answer(
    host: ToolHost,
    web: WebSearch,
    pool: Pool,
    *,
    question: str,
    level: ExamLevel,
    province: str | None,
    service_group: str | None,
    fresh: bool = False,
) -> AskResponse:
    """Ask the library and search the web together, then apply the rule above.

    Raises InvalidQuestionError before any tool is called, so a question that
    cannot be asked is never searched for either.
    """
    cleaned = clean_question(question)
    personal = bool(find_personal_data(cleaned))
    # Judged here, before a search is started, and again inside the tool for
    # callers that are not this function.
    stopped = None if personal else web_guard.check_question(cleaned)
    searchable = web.enabled and not personal and stopped is None
    side_by_side = (
        searchable
        and web.side_by_side
        and (fresh or not await _has_stored_answer(pool, level, province, service_group, cleaned))
    )
    took: dict[str, int] = {}
    search = (
        asyncio.create_task(_search(host, cleaned, took), name="agrilok-web-search")
        if side_by_side
        else None
    )
    started = time.perf_counter()
    try:
        response = await host.ask_sources(
            question=question,
            level=level.value,
            province=province,
            service_group=service_group,
            fresh=fresh,
        )
    except BaseException:
        await _discard(search)
        raise
    took["library_ms"] = _ms(started)

    if stopped is not None and web_may_follow(response):
        # Said whether or not a search key is set. With no word about the web
        # the student would be offered a link that searches for the question
        # in their own browser, and this is a question nothing here offers to
        # search for.
        await web.count_blocked(stopped)
        response.web = WebResults(status="blocked", blocked=stopped)
        return response
    if not searchable or not web_may_follow(response):
        await _discard(search)
        return response
    if search is None:
        search = asyncio.create_task(_search(host, cleaned, took), name="agrilok-web-search")
    waiting = time.perf_counter()
    response.web = await _settle(search)
    # What the search added to the student's wait is only the part of it that
    # ran on after the library had its answer. Beside the library that is
    # close to nothing; after it, it is the whole search.
    took["web_after_library_ms"] = _ms(waiting)
    log.info(
        "ask web=%s library_ms=%d web_ms=%d web_after_library_ms=%d",
        response.web.status if response.web is not None else "off",
        took["library_ms"],
        took.get("web_ms", 0),
        took["web_after_library_ms"],
        extra={"fields": {"ask_tools_ms": took}},
    )
    if response.web is not None:
        async with pool.connection() as conn:
            await quota.bump(
                conn,
                "web_results_shown" if response.web.status == "ok" else "web_results_not_shown",
            )
    return response


async def stored_web(web: WebSearch, response: AskResponse) -> WebResults | None:
    """Web pages already on file for a stored refusal. Reading never searches."""
    if not web_may_follow(response):
        return None
    if find_personal_data(response.question):
        return None
    # A refusal stored before the guard knew this kind of request is judged
    # by the guard as it is now.
    stopped = web_guard.check_question(response.question)
    if stopped is not None:
        return WebResults(status="blocked", blocked=stopped)
    if not web.enabled:
        return None
    found = await web.stored(response.question)
    return web_results(found) if found is not None else None
