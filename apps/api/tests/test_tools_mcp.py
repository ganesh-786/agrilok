"""The tools as an MCP client sees them: over the protocol, in process and over stdio."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import threading
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from mcp.server.fastmcp import FastMCP
from pydantic import SecretStr

from agrilok_api import library
from agrilok_api.routes import to_response
from agrilok_api.schemas import AskResponse
from agrilok_api.tools.host import ToolError, ToolHost
from agrilok_api.tools.server import TOOLS, build_server
from agrilok_api.tools.web_search import WebSearch
from agrilok_core.runtime import Runtime
from agrilok_core.testing import FakeGemini, add_chunk, add_document, generation_response, unit

SOIL = unit((0, 1.0))


def _web_results(request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "results": [
                {
                    "url": "https://blog.example.com/ipm",
                    "title": "A blog",
                    "content": "On IPM.",
                    "score": 0.74,
                },
                {
                    "url": "https://narc.gov.np/ipm",
                    "title": "IPM",
                    "content": "About IPM.",
                    "score": 0.71,
                },
                {"url": "http://insecure.example.com/ipm", "title": "No", "content": "No."},
            ]
        },
    )


@pytest.fixture
async def host(runtime: Runtime) -> AsyncIterator[ToolHost]:
    settings = runtime.settings.model_copy(update={"tavily_api_key": SecretStr("tvly-test")})
    web = WebSearch(
        runtime.pool,
        settings,
        http=httpx.AsyncClient(transport=httpx.MockTransport(_web_results)),
    )
    async with runtime.pool.connection() as conn:
        codes = await library.reference_codes(conn)
    tools = ToolHost(
        build_server(runtime=runtime, web=web, render=to_response, codes=codes),
        web_timeout_seconds=5,
    )
    await tools.start()
    yield tools
    await tools.close()
    await web.close()


async def test_the_server_offers_every_tool_with_a_schema_for_what_goes_in_and_comes_out(
    host: ToolHost,
) -> None:
    listed = (await host._connected().list_tools()).tools
    by_name = {tool.name: tool for tool in listed}

    assert sorted(by_name) == sorted(TOOLS)
    hints = {}
    for tool in listed:
        assert tool.description
        assert tool.inputSchema["type"] == "object"
        assert tool.outputSchema is not None, tool.name
        assert tool.annotations is not None, tool.name
        hints[tool.name] = (tool.annotations.readOnlyHint, tool.annotations.openWorldHint)
    # A client is told which tools only compute and which spend and reach outside.
    assert hints == {
        "calculate": (True, False),
        "exam_score": (True, False),
        "time_per_question": (True, False),
        "ask_sources": (False, True),
        "search_web": (False, True),
    }
    assert by_name["ask_sources"].inputSchema["properties"]["level"]["enum"] == [
        "level_4",
        "level_7",
    ]
    assert set(by_name["ask_sources"].inputSchema["required"]) == {"question", "level"}


async def test_a_draft_the_support_check_withheld_never_leaves_through_the_library_tool(
    host: ToolHost, runtime: Runtime, fake: FakeGemini, excerpts: dict[str, str]
) -> None:
    # A stopped draft is for reviewers only. An MCP client is not a reviewer.
    async with runtime.pool.connection() as conn:
        await add_document(conn, "LUM-01", level="level_7", title="Officer Level 7 syllabus")
        await add_chunk(conn, "LUM-01-000", "LUM-01", excerpts["LUM-01-000"], SOIL)
    question = "How many marks is the written examination?"
    fake.embeddings[question] = SOIL
    fake.generations.append(
        generation_response(
            {
                "sufficient": True,
                "answer": "The written examination carries 987 marks [LUM-01-000].",
                "claims": [
                    {
                        "claim": "The written examination carries 987 marks.",
                        "source_id": "LUM-01-000",
                        "quote": "Written Examination carries 987 marks in total",
                    }
                ],
            }
        )
    )

    raw = await host.call(
        "ask_sources", {"question": question, "level": "level_7"}, timeout_seconds=30
    )

    assert raw["status"] == "refused"
    assert raw["reason"]["code"] == "support_check"
    assert raw["answer_text"] is None
    # The draft was kept for a reviewer, and none of it is in what the tool returned.
    async with runtime.pool.connection() as conn:
        kept = await (await conn.execute("select withheld_answer from answers")).fetchone()
    assert kept is not None
    assert "987" in kept["withheld_answer"]
    assert "987" not in json.dumps(raw)
    # Exactly the API's response and nothing beside it.
    assert set(raw) == set(AskResponse.model_fields)
    assert not {"withheld_answer", "support_check"} & set(raw)


async def test_the_calculators_answer_over_the_protocol(host: ToolHost) -> None:
    sum_ = await host.call("calculate", {"expression": "२ × ३ + 0.1"}, timeout_seconds=5)
    score = await host.call(
        "exam_score",
        {"correct": 30, "wrong": 10, "unanswered": 10, "marks_per_question": 2,
         "negative_percent": 20},
        timeout_seconds=5,
    )  # fmt: skip
    pace = await host.call("time_per_question", {"minutes": 45, "questions": 50}, timeout_seconds=5)

    assert sum_ == {"expression": "2 * 3 + 0.1", "result": "6.1"}
    assert score == {
        "maximum": "100",
        "gained": "60",
        "deducted": "4",
        "score": "56",
        "percent": "56",
    }
    assert pace == {"seconds_per_question": "54", "as_minutes": "0:54"}


@pytest.mark.parametrize(
    ("tool", "arguments", "says"),
    [
        ("calculate", {"expression": "__import__('os')"}, "only numbers"),
        ("calculate", {"expression": "1 / 0"}, "division by zero"),
        ("exam_score", {"correct": 1, "wrong": 0, "marks_per_question": 0}, ""),
        ("exam_score", {"correct": -1, "wrong": 0, "marks_per_question": 2}, ""),
        ("time_per_question", {"minutes": 45}, ""),
        ("calculate", {}, ""),
        ("no_such_tool", {}, ""),
    ],
)
async def test_a_tool_that_cannot_do_what_was_asked_reports_an_error_not_a_result(
    host: ToolHost, tool: str, arguments: dict[str, Any], says: str
) -> None:
    with pytest.raises(ToolError) as caught:
        await host.call(tool, arguments, timeout_seconds=5)

    assert caught.value.tool == tool
    assert says in caught.value.message


async def test_the_library_tool_returns_what_the_api_returns(
    host: ToolHost, runtime: Runtime, fake: FakeGemini, excerpts: dict[str, str]
) -> None:
    async with runtime.pool.connection() as conn:
        await add_document(conn, "LUM-01", level="level_7", title="Officer Level 7 syllabus")
        await add_chunk(conn, "LUM-01-000", "LUM-01", excerpts["LUM-01-000"], SOIL)
    question = "How many marks is the written examination?"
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
                        "quote": "नलम्खत परीक्षा (Written Examination) प\n\nू\n\nणागङ्क :- 200",
                    }
                ],
            }
        )
    )

    answered = await host.ask_sources(
        question=question, level="level_7", province=None, service_group=None, fresh=False
    )

    assert answered.status == "answered"
    assert answered.answer_text is not None
    assert answered.answer_text.endswith("[1].")
    assert answered.citations[0].document_id == "LUM-01"
    assert answered.review.state == "ai_assisted_pending_review"
    assert answered.web is None


async def test_the_library_tool_refuses_what_the_library_does_not_hold_and_never_mixes_levels(
    host: ToolHost, runtime: Runtime, fake: FakeGemini
) -> None:
    async with runtime.pool.connection() as conn:
        await add_document(conn, "LUM-03", level="level_4", title="Assistant Level 4 syllabus")
        await add_chunk(conn, "LUM-03-000", "LUM-03", "3.1.1 Definition of soil", SOIL)
    fake.default_embedding = SOIL

    # The only document is Level 4, so a Level 7 question has nothing to draw on.
    refused = await host.ask_sources(
        question="What is the definition of soil?",
        level="level_7",
        province=None,
        service_group=None,
        fresh=False,
    )

    assert refused.status == "refused"
    assert refused.reason is not None
    assert refused.reason.code == "no_sources"
    assert refused.answer_text is None
    assert fake.calls["generate"] == 0


@pytest.mark.parametrize(
    "arguments",
    [
        {"question": "What is soil?", "level": "level_5"},
        {"question": "What is soil?", "level": "level_7", "province": "atlantis"},
        {"question": "What is soil?", "level": "level_7", "service_group": "astrology"},
        {"question": "??", "level": "level_7"},
        {"level": "level_7"},
    ],
)
async def test_the_library_tool_rejects_an_exam_that_does_not_exist(
    host: ToolHost, fake: FakeGemini, arguments: dict[str, Any]
) -> None:
    with pytest.raises(ToolError):
        await host.call("ask_sources", arguments, timeout_seconds=10)

    assert sum(fake.calls.values()) == 0


async def test_the_web_tool_returns_pages_to_read_and_refuses_personal_details(
    host: ToolHost,
) -> None:
    found = await host.search_web("What is integrated pest management?")

    assert found.status == "ok"
    # Both are high matches, so the government page leads. Each says what it is.
    assert [(p.host, p.title, p.kind, p.score, p.match) for p in found.pages] == [
        ("narc.gov.np", "IPM", "government", 0.71, "high"),
        ("blog.example.com", "A blog", "web", 0.74, "high"),
    ]
    assert found.provider == "tavily"
    assert found.fetched_on is not None
    with pytest.raises(ToolError, match="personal details"):
        await host.search_web("my number is 9841234567, what is IPM?")


async def test_the_web_tool_says_plainly_when_it_will_not_search(host: ToolHost) -> None:
    # A client that is not the API has no orchestrator in front of it. The
    # tool itself refuses, and says so as a result, not as a failure to retry.
    stopped = await host.search_web("how to make a bomb at home")

    assert stopped.status == "blocked"
    assert stopped.blocked == "weapons"
    assert stopped.pages == []


async def test_many_calls_at_once_share_one_session_and_each_gets_its_own_answer(
    host: ToolHost,
) -> None:
    async def one(n: int) -> tuple[int, str]:
        done = await host.call("calculate", {"expression": f"{n} * {n}"}, timeout_seconds=10)
        return n, done["result"]

    squares, pages = await asyncio.gather(
        asyncio.gather(*(one(n) for n in range(40))),
        asyncio.gather(
            host.search_web("integrated pest management"),
            host.search_web("green manure"),
        ),
    )

    assert squares == [(n, str(n * n)) for n in range(40)]
    assert [found.status for found in pages] == ["ok", "ok"]


async def test_the_host_refuses_to_start_against_a_server_that_lacks_a_tool() -> None:
    bare = FastMCP("bare")

    @bare.tool(name="calculate")
    def calculate(expression: str) -> str:
        return expression

    tools = ToolHost(bare, web_timeout_seconds=5)

    with pytest.raises(RuntimeError, match="missing: ask_sources"):
        await tools.start()
    with pytest.raises(RuntimeError, match="not connected"):
        await tools.tool_names()


async def test_the_session_can_be_closed_by_a_different_task_than_the_one_that_opened_it(
    runtime: Runtime,
) -> None:
    # A framework's shutdown hook and a test fixture's teardown both do this.
    web = WebSearch(runtime.pool, runtime.settings)
    async with runtime.pool.connection() as conn:
        codes = await library.reference_codes(conn)
    tools = ToolHost(
        build_server(runtime=runtime, web=web, render=to_response, codes=codes),
        web_timeout_seconds=5,
    )

    await asyncio.create_task(tools.start())
    assert sorted(await tools.tool_names()) == sorted(TOOLS)
    await asyncio.create_task(tools.close())

    with pytest.raises(RuntimeError, match="not connected"):
        await tools.tool_names()
    await tools.close()  # closing twice is harmless


# --- the same server by itself, over stdio ------------------------------------------------


class _StdioClient:
    """Speaks MCP's stdio transport by hand: one JSON-RPC message per line.

    Written without the SDK's client on purpose. It is the check that the
    server is usable by a client that shares no code with it, and that nothing
    but protocol messages is ever written to stdout.
    """

    def __init__(self, process: subprocess.Popen[str]) -> None:
        self.process = process
        self.lines: list[str] = []
        self._next = 0
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._arrived = threading.Condition()
        self._reader.start()

    def _read(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            with self._arrived:
                self.lines.append(line.rstrip("\n"))
                self._arrived.notify_all()

    def send(self, message: dict[str, Any]) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self._next += 1
        wanted = self._next
        self.send({"jsonrpc": "2.0", "id": wanted, "method": method, "params": params})
        with self._arrived:
            for _ in range(600):
                for line in self.lines:
                    message = json.loads(line)
                    if message.get("id") == wanted:
                        return message  # type: ignore[no-any-return]
                if self.process.poll() is not None:
                    break
                self._arrived.wait(timeout=0.1)
        raise AssertionError(f"no reply to {method}; the server said: {self.lines!r}")


def test_the_server_runs_by_itself_over_stdio_and_writes_only_protocol_to_stdout(
    db_url: str,
) -> None:
    env = {
        **os.environ,
        "DATABASE_URL": db_url,
        # No key of any kind, and the search that needs none switched off:
        # this run must not be able to reach a provider.
        "GEMINI_API_KEY": "",
        "TAVILY_API_KEY": "",
        "WEB_SEARCH_FALLBACK": "off",
        "AGRILOK_ENV_FILE": os.devnull,
        "LOG_LEVEL": "debug",
        "PYTHONIOENCODING": "utf-8",
    }
    process = subprocess.Popen(
        [sys.executable, "-m", "agrilok_api.tools"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        env=env,
    )
    try:
        client = _StdioClient(process)
        hello = client.request(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "by-hand", "version": "0"},
            },
        )
        client.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        listed = client.request("tools/list", {})
        sum_ = client.request(
            "tools/call", {"name": "calculate", "arguments": {"expression": "0.1 + 0.2"}}
        )
        off = client.request(
            "tools/call",
            {"name": "search_web", "arguments": {"question": "seed act"}},
        )
        bad = client.request(
            "tools/call", {"name": "calculate", "arguments": {"expression": "open('x')"}}
        )
    finally:
        assert process.stdin is not None
        process.stdin.close()
        try:
            process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)
        errors = process.stderr.read() if process.stderr is not None else ""

    assert hello["result"]["serverInfo"]["name"] == "agrilok", errors
    assert "tools" in hello["result"]["capabilities"]
    assert sorted(t["name"] for t in listed["result"]["tools"]) == sorted(TOOLS)
    assert sum_["result"]["structuredContent"] == {"expression": "0.1 + 0.2", "result": "0.3"}
    assert sum_["result"]["isError"] is False
    # With no search switched on, the tool says it is off. It does not pretend
    # to have searched.
    assert off["result"]["structuredContent"]["status"] == "off"
    assert off["result"]["structuredContent"]["pages"] == []
    assert bad["result"]["isError"] is True
    # Every line on stdout is a protocol message. Logging went to stderr.
    for line in client.lines:
        assert json.loads(line)["jsonrpc"] == "2.0"
    # Closing stdin is how a client says goodbye, and the server leaves cleanly.
    assert process.returncode == 0, errors
