"""Refuse an oversized request body before anything reads it.

Starlette reads a whole body into memory the moment a route asks for it, and
FastAPI asks while it parses the route's arguments, which happens before the
token check and before validation. One 300 MB body with no token took the
process from 89 MB to 989 MB in 1.9 s (probe of 2026-11-28); a small host runs
out of memory on that alone.

Two ways a body arrives, and both are capped here, outside every route:

- with Content-Length: refused at once, without reading a byte of it;
- streamed (chunked, or a Content-Length that lies low): counted as it is
  received, and refused the moment it passes the cap, so at most one cap's
  worth is ever held.
"""

from __future__ import annotations

import json

from fastapi import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MESSAGE = "request body too large"


class BodyTooLarge(HTTPException):
    """Raised from `receive` when a streamed body passes the cap.

    An HTTPException on purpose: FastAPI re-raises one met while reading a body
    instead of turning it into a 400, so it reaches the app's own error handler
    and gets the usual error shape and security headers.
    """

    def __init__(self) -> None:
        super().__init__(status_code=413, detail=MESSAGE)


class BodyLimit:
    """Pure ASGI, so it sees the request before routing and before any body read."""

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        try:
            declared = _content_length(scope)
        except ValueError:
            await _refuse(send, 400, "invalid content-length")
            return
        if declared is not None and declared > self.max_bytes:
            await _refuse(send, 413, MESSAGE)
            return

        received = 0
        started = False

        async def counted_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise BodyTooLarge()
            return message

        async def tracked_send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, counted_receive, tracked_send)
        except BodyTooLarge:
            # Reached here only when no handler turned it into a response, for
            # example a body read outside a route. Answer if we still can.
            if started:
                raise
            await _refuse(send, 413, MESSAGE)


def _content_length(scope: Scope) -> int | None:
    """The declared length, or None when there is none. ValueError if it is not one."""
    for name, value in scope.get("headers", []):
        if name == b"content-length":
            length = int(value)
            if length < 0:
                raise ValueError("negative content-length")
            return length
    return None


async def _refuse(send: Send, status: int, message: str) -> None:
    body = json.dumps({"error": {"status": status, "message": message}}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"cache-control", b"no-store"),
                (b"x-content-type-options", b"nosniff"),
                # The rest of the body is never read; tell the client the
                # connection will not be reused for another request.
                (b"connection", b"close"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})
