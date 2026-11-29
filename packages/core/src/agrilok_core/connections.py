"""How long an idle connection to an outside service is kept open.

httpx closes a connection that has been idle for five seconds. A student
reads an answer for longer than that, so nearly every question opened new
connections: a name lookup, a TCP handshake and a TLS handshake to a server
on another continent, before a byte of the request was sent.

Measured from Kathmandu on 2026-10-12, by asking, waiting, and asking again,
and reading from the transport whether it had to connect:

    idle limit   idle for   Gemini                 Wikipedia
    5 seconds    8 s        600 ms, new            605 ms, new
                 30 s       415 ms, new            717 ms, new
                 55 s       562 ms, new            602 ms, new
    120 seconds  8 s        181 ms, reused         449 ms, reused
                 30 s       101 ms, reused         456 ms, reused
                 55 s       113 ms, reused         387 ms, reused

Reuse was seen up to 55 seconds idle and not tried beyond it, so the limit
is set to what was seen. If a server closes a connection sooner, the pool
notices when it takes the connection out and opens another: a shorter life
at the other end costs a handshake, never a request.
"""

from __future__ import annotations

import httpx

KEEPALIVE_SECONDS = 60.0


def client_limits() -> httpx.Limits:
    """httpx's own pool sizes, with idle connections kept for KEEPALIVE_SECONDS."""
    return httpx.Limits(
        max_connections=100, max_keepalive_connections=20, keepalive_expiry=KEEPALIVE_SECONDS
    )
