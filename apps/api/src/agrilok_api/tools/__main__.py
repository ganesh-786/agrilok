"""The tool server by itself, over stdio.

    python -m agrilok_api.tools

For an MCP client other than the API: a desktop assistant, an editor, or the
SDK's own inspector. It reads the same `.env` as the API and uses the same
database, the same quota ceilings and the same web-search allowance.

stdout belongs to the protocol. Every log line goes to stderr, because one
stray line on stdout is a broken message to the client.
"""

from __future__ import annotations

import logging
import sys

from agrilok_api import library
from agrilok_api.tools.server import build_server
from agrilok_api.tools.web_search import WebSearch
from agrilok_core.db import run_sync
from agrilok_core.runtime import open_runtime
from agrilok_core.settings import get_settings


async def _serve() -> int:
    # Imported here, not at the top: the routes import the orchestrator, which
    # imports this package.
    from agrilok_api.routes import to_response

    settings = get_settings()
    runtime = await open_runtime(settings)
    web = WebSearch(runtime.pool, settings)
    try:
        async with runtime.pool.connection() as conn:
            codes = await library.reference_codes(conn)
        server = build_server(runtime=runtime, web=web, render=to_response, codes=codes)
        await server.run_stdio_async()
    finally:
        await web.close()
        await runtime.close()
    return 0


def main() -> int:
    logging.basicConfig(
        stream=sys.stderr,
        level=get_settings().log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    # httpx logs each request line at info, and there is nothing in it worth keeping.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    return run_sync(_serve)


if __name__ == "__main__":
    raise SystemExit(main())
