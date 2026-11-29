"""The entry file Vercel looks for: a module with the application in `app`.

Everything else starts the API through `agrilok-api` or the factory,
`agrilok_api.main:create_app`.
"""

from __future__ import annotations

import os

from agrilok_api.main import create_app

if os.environ.get("VERCEL") == "1":
    # A forgotten variable must not leave a public deployment in development
    # mode, where Ask needs no token. A value set in the project still wins.
    os.environ.setdefault("APP_ENV", "production")
    # Vercel runs as many instances as it needs, each with its own pool, against
    # a database that allows 60 connections (measured 2026-11-29).
    os.environ.setdefault("DATABASE_POOL_SIZE", "2")

app = create_app()
