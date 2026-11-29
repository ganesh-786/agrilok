"""F1 of the 2026-11-28 probe: a body is refused by size before anything reads it.

The probe sent 300 MB with no token; FastAPI read and parsed it before the
token check, and memory went from 89 MB to 989 MB. These tests pin both ways a
body arrives (declared length and streamed) and the order of checks.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

import httpx
import pytest
from starlette.types import Message, Receive, Scope, Send

from agrilok_api.body_limit import BodyLimit
from agrilok_api.routes import ASK_LIMITS
from agrilok_core.runtime import Runtime
from agrilok_core.settings import Settings

ASK = "/v1/levels/level_4/ask"
CAP = 1_048_576  # the default


@pytest.fixture(autouse=True)
def _clear_limits() -> None:
    ASK_LIMITS._windows.clear()


def test_the_default_cap_is_one_mebibyte(settings: Settings) -> None:
    # Three times the biggest real body (a progress sync, capped at 300 KB by
    # the web server). A change here should be a decision, not an accident.
    assert settings.max_request_bytes == CAP


async def test_a_declared_body_over_the_cap_is_refused_before_the_token_check(
    client: httpx.AsyncClient, runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    # In production a request without the token is a 403. A 413 here shows the
    # size is judged first, so the body was never read or parsed.
    monkeypatch.setattr(runtime.settings, "app_env", "production")
    response = await client.post(
        ASK, content=b"x" * (CAP + 1), headers={"content-type": "application/json"}
    )
    assert response.status_code == 413
    assert response.json() == {"error": {"status": 413, "message": "request body too large"}}
    assert response.headers["x-content-type-options"] == "nosniff"


async def test_a_streamed_body_over_the_cap_is_refused(client: httpx.AsyncClient) -> None:
    # A generator body goes out chunked, with no Content-Length to judge by.
    async def chunks() -> AsyncIterator[bytes]:
        for _ in range(40):
            yield b" " * 65_536  # 2.5 MiB in all

    response = await client.post(
        ASK, content=chunks(), headers={"content-type": "application/json"}
    )
    assert "content-length" not in response.request.headers
    assert response.status_code == 413
    assert response.json()["error"]["message"] == "request body too large"


async def test_a_body_at_the_cap_is_read_normally(client: httpx.AsyncClient) -> None:
    body = json.dumps({"question": "what is soil texture"})
    padded = body[:-1] + " " * (CAP - len(body)) + "}"
    assert len(padded.encode()) == CAP
    response = await client.post(ASK, content=padded, headers={"content-type": "application/json"})
    assert response.status_code == 200


async def test_an_ordinary_question_is_untouched(client: httpx.AsyncClient) -> None:
    response = await client.post(ASK, json={"question": "what is soil texture"})
    assert response.status_code == 200


# --- The middleware on its own, with requests httpx would not send ----------


async def _run(
    max_bytes: int, headers: list[tuple[bytes, bytes]], chunks: list[bytes]
) -> tuple[int, int]:
    """Send `chunks` through BodyLimit to an app that reads the whole body.

    Returns the status and how many body bytes the app managed to read.
    """
    read = 0

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        nonlocal read
        more = True
        while more:
            message = await receive()
            read += len(message.get("body", b""))
            more = message.get("more_body", False)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    queue = [
        {"type": "http.request", "body": c, "more_body": i < len(chunks) - 1}
        for i, c in enumerate(chunks)
    ]

    async def receive() -> Message:
        return queue.pop(0)

    sent: list[Message] = []

    async def send(message: Message) -> None:
        sent.append(message)

    scope: Scope = {"type": "http", "method": "POST", "path": "/", "headers": headers}
    await BodyLimit(app, max_bytes)(scope, receive, send)
    return sent[0]["status"], read


async def test_a_length_that_is_not_a_number_is_a_bad_request() -> None:
    status, read = await _run(100, [(b"content-length", b"lots")], [b"x"])
    assert (status, read) == (400, 0)


async def test_a_negative_length_is_a_bad_request() -> None:
    status, read = await _run(100, [(b"content-length", b"-1")], [b"x"])
    assert (status, read) == (400, 0)


async def test_a_length_that_lies_low_is_still_stopped_at_the_cap() -> None:
    # Declares 10 bytes, sends 300 in 30-byte pieces. Reading stops in the
    # piece that crosses 100: no more than one piece past the cap is held.
    status, read = await _run(100, [(b"content-length", b"10")], [b"y" * 30] * 10)
    assert status == 413
    assert read <= 90


async def test_a_body_without_a_length_under_the_cap_reaches_the_app() -> None:
    status, read = await _run(100, [], [b"z" * 40, b"z" * 60])
    assert (status, read) == (200, 100)
