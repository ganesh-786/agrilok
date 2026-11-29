"""The API's side of MCP: one client session to the tool server in this process.

The server and this client talk real MCP (initialise, list tools, call a
tool, structured results) over the SDK's in-memory transport, so there is
still one process to deploy and no socket to secure. Swapping that transport
for stdio or HTTP later changes this file and nothing that calls it.

The session lives in a task of its own. MCP sessions are built on task groups
that must be closed by the task that opened them, and neither a web
framework's startup hook nor a test fixture promises that. Owning the task
here makes that somebody else's problem never.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from mcp import ClientSession
from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session
from mcp.types import TextContent

from agrilok_api.schemas import AskResponse, WebResults
from agrilok_api.tools.server import ASK_SOURCES, SEARCH_WEB, TOOLS

log = logging.getLogger(__name__)

# The pipeline bounds its own model calls. This only stops a call that has
# stopped answering from holding a request for ever, and it sits above the
# 180 seconds the web server waits (apps/web/lib/api.ts).
ASK_TIMEOUT_SECONDS = 240.0


class ToolError(RuntimeError):
    """A tool reported an error, or returned something that is not its declared result."""

    def __init__(self, tool: str, message: str) -> None:
        super().__init__(f"{tool}: {message}")
        self.tool = tool
        self.message = message


class ToolHost:
    def __init__(self, server: FastMCP, *, web_timeout_seconds: float) -> None:
        self._server = server
        self._web_timeout = web_timeout_seconds
        self._session: ClientSession | None = None
        self._task: asyncio.Task[None] | None = None
        self._stop = asyncio.Event()
        self._ready = asyncio.Event()
        self._failure: BaseException | None = None

    async def start(self) -> None:
        """Connect, and fail loudly if the server does not offer every tool this code calls."""
        if self._task is not None:
            raise RuntimeError("the tool host is already started")
        # The SDK logs a line at info for every request it handles. In process
        # that is one line per tool call, saying nothing the request log does not.
        logging.getLogger("mcp.server.lowlevel.server").setLevel(logging.WARNING)
        self._task = asyncio.create_task(self._serve(), name="agrilok-tool-host")
        await self._ready.wait()
        if self._failure is not None:
            await self.close()
            raise RuntimeError("the tool server did not start") from self._failure
        offered = set(await self.tool_names())
        missing = sorted(set(TOOLS) - offered)
        if missing:
            await self.close()
            raise RuntimeError(f"the tool server is missing: {', '.join(missing)}")

    async def _serve(self) -> None:
        try:
            async with create_connected_server_and_client_session(self._server) as session:
                self._session = session
                self._ready.set()
                await self._stop.wait()
        except BaseException as exc:
            self._failure = exc
            raise
        finally:
            self._session = None
            self._ready.set()

    async def close(self) -> None:
        self._stop.set()
        task, self._task = self._task, None
        if task is None:
            return
        try:
            await task
        except asyncio.CancelledError:
            raise
        except Exception:
            # Already reported by start(); a failed session has nothing left to close.
            log.warning("the tool session ended with an error", exc_info=True)

    def _connected(self) -> ClientSession:
        if self._session is None:
            raise RuntimeError("the tool host is not connected")
        return self._session

    async def tool_names(self) -> list[str]:
        listed = await self._connected().list_tools()
        return [tool.name for tool in listed.tools]

    async def call(
        self, tool: str, arguments: dict[str, Any], *, timeout_seconds: float
    ) -> dict[str, Any]:
        """Call a tool and return its structured result. Raises ToolError if it reports one."""
        result = await self._connected().call_tool(
            tool, arguments, read_timeout_seconds=timedelta(seconds=timeout_seconds)
        )
        if result.isError:
            said = " ".join(c.text for c in result.content if isinstance(c, TextContent))
            raise ToolError(tool, said or "the tool reported an error")
        if result.structuredContent is None:
            raise ToolError(tool, "the tool returned no structured result")
        return result.structuredContent

    async def ask_sources(
        self,
        *,
        question: str,
        level: str,
        province: str | None,
        service_group: str | None,
        fresh: bool,
    ) -> AskResponse:
        raw = await self.call(
            ASK_SOURCES,
            {
                "question": question,
                "level": level,
                "province": province,
                "service_group": service_group,
                "fresh": fresh,
            },
            timeout_seconds=ASK_TIMEOUT_SECONDS,
        )
        return AskResponse.model_validate(raw)

    async def search_web(self, question: str) -> WebResults:
        raw = await self.call(
            SEARCH_WEB,
            {"question": question},
            # The search has its own, shorter limit. This is a margin above it
            # for the two database round trips around the request.
            timeout_seconds=self._web_timeout + 10,
        )
        return WebResults.model_validate(raw)
