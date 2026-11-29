"""Configuration, read once from the environment and the repository .env.

Every secret is a SecretStr so it cannot end up in a log line or an error
report by accident (CONTRIBUTING.md ground rule 5). Nothing here is ever sent to the
browser; the web app has its own, public-only configuration.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# packages/core/src/agrilok_core/settings.py -> the repository root. Inside a
# container the file does not exist and only real environment variables count.
_HERE = Path(__file__).resolve()
# The checkout this file is in, found by its lockfile. Installed into a container
# or a serverless function there is none, and counting folders upwards crashed
# the import when the function's path was one folder shorter (2026-11-29).
_REPO_ROOT = next((p for p in _HERE.parents if (p / "uv.lock").is_file()), _HERE.parent)


def _env_file() -> Path:
    override = os.environ.get("AGRILOK_ENV_FILE")
    return Path(override) if override else _REPO_ROOT / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_env_file(),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["development", "staging", "production"] = "development"
    log_level: Literal["debug", "info", "warning", "error"] = "info"

    # --- Gemini ------------------------------------------------------------
    gemini_api_key: SecretStr | None = None
    # ADR-0008: the live path runs on the Lite tier behind the support check.
    gemini_generation_model: str = "gemini-3.1-flash-lite"
    # Tried in order on overload or quota errors only. Keep these Lite-tier.
    gemini_generation_fallbacks: str = "gemini-3.5-flash-lite"
    # ADR-0008: pre-generated answers use the strongest model available, with
    # no fallback, because they are served to everyone.
    gemini_pregeneration_model: str = "gemini-3.5-flash"
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_embedding_dimensions: int = 768
    # Our ceilings, set below the published quota so we degrade on our own
    # terms (ADR-0004). Observed free-tier limits on 2026-09-18: 500 requests
    # a day for Lite models, 1,000 for embeddings. Dated observations, not
    # constants: check https://ai.google.dev/gemini-api/docs/rate-limits.
    # Request starts in any 60 seconds, counted per kind: generation and
    # embedding each have their own window, because the provider counts each
    # model against its own allowance. Requests are not spaced out; a
    # question's embedding and generation start as soon as there is room.
    # The embedding ceiling is the generation one unless it is set.
    gemini_max_requests_per_minute: int = Field(default=10, ge=1)
    gemini_max_embed_requests_per_minute: int | None = Field(default=None, ge=1)
    gemini_max_requests_per_day: int = Field(default=400, ge=0)
    gemini_max_embed_requests_per_day: int = Field(default=900, ge=0)
    # Answers carry a verbatim quote per claim and Devanagari is token-heavy;
    # at 30 seconds long answers were cut off and retried from scratch.
    gemini_request_timeout_seconds: float = Field(default=90, gt=0)
    # The whole budget for one question: waiting for a request slot, every
    # attempt and every retry. It must stay below the web server's own limit
    # for Ask (180 seconds, apps/web/lib/api.ts), so the API answers
    # "unavailable" itself instead of working on after the student was told
    # so. It leaves room for one full generation attempt after the embedding.
    ask_deadline_seconds: float = Field(default=150, gt=0)

    # --- Database ----------------------------------------------------------
    database_url: str = "postgresql://postgres@127.0.0.1:54329/agrilok"
    database_pool_size: int = Field(default=5, ge=1)

    # --- Retrieval and cache -------------------------------------------------
    # The golden set baseline (35 of 37) was measured with top 6 and 0.55.
    retrieval_top_k: int = Field(default=6, ge=1, le=20)
    retrieval_min_score: float = Field(default=0.55, ge=0, le=1)
    # A strong keyword hit may pass with a weaker vector score (ADR-0013).
    retrieval_keyword_min_score: float = Field(default=0.45, ge=0, le=1)
    semantic_cache_similarity_threshold: float = Field(default=0.92, ge=0, le=1)
    chunk_target_tokens: int = Field(default=400, ge=50)
    chunk_overlap_ratio: float = Field(default=0.15, ge=0, lt=1)

    # --- Web search (ADR-0014, ADR-0015, ADR-0016) -----------------------------
    # Server-only, like the Gemini key. Without it the whole-web search is off
    # and only the keyless fallback below is asked.
    tavily_api_key: SecretStr | None = None
    tavily_api_url: str = "https://api.tavily.com"
    # Tavily's free plan is 1,000 credits a month and a basic search costs one
    # (docs.tavily.com, read 2026-10-08). 30 a day stays under that in any
    # month. A dated observation, like the Gemini figures above: check it.
    web_search_max_per_day: int = Field(default=30, ge=0)
    # How long a stored result is reused before the question is searched again.
    web_search_cache_days: int = Field(default=7, ge=1)
    web_search_max_results: int = Field(default=5, ge=1, le=10)
    # Short on purpose: web results are an extra beside a refusal, and a
    # student should never wait long for an extra.
    web_search_timeout_seconds: float = Field(default=8, gt=0)
    # A second search that needs no key, asked when the first has no key, has
    # used up its day or has failed: Wikipedia's own search API (ADR-0016).
    # "off" asks nobody, and then no key means no web results at all.
    web_search_fallback: Literal["wikipedia", "off"] = "wikipedia"
    # How this server names itself to Wikipedia, which asks every program for
    # a name and a way to reach whoever runs it, and may block one that gives
    # neither (Wikimedia Foundation User-Agent Policy, read 2026-10-09). The
    # same contact the crawler gives (docs/crawl-policy.md).
    web_search_user_agent: str = (
        "agrilok/0.1 (+https://github.com/ganesh-786/agrilok; "
        "contact: ganeshchaudhary4400@gmail.com)"
    )
    # Wikipedia sets no hard limit on reading and asks clients to "be
    # considerate". This is our own ceiling on new fallback searches.
    web_search_fallback_per_minute: int = Field(default=30, ge=0)

    # --- Review --------------------------------------------------------------
    # Below this, admission needs a recorded comparison against the PDF.
    ocr_min_confidence: float = Field(default=0.80, ge=0, le=1)

    # --- API -------------------------------------------------------------------
    # Shared secret between the web server and the API. Only a request that
    # carries it may speak for a browser (forwarded client id for rate limits).
    api_internal_token: SecretStr | None = None
    # The largest request body the API reads. The biggest real body is a
    # progress sync, which the web server already caps at 300 KB. Without a
    # cap, a 300 MB body with no token was read and parsed before any check,
    # and the process grew from 89 MB to 989 MB (probe of 2026-11-28).
    max_request_bytes: int = Field(default=1_048_576, ge=1024)
    cors_allow_origins: str = "http://localhost:3000"
    sentry_dsn: SecretStr | None = None

    # --- Student accounts (ADR-0017) -------------------------------------------
    # Supabase Auth issues the student's token; the API only verifies it. With
    # SUPABASE_URL alone the signing keys come from the project's JWKS
    # endpoint (asymmetric keys, the default for new projects). SUPABASE_JWT_SECRET
    # adds the legacy shared secret, for HS256 tokens only; a token is checked
    # by the kind of key its header names, so keeping the secret set beside
    # signing keys is harmless. Neither set: the /v1/me routes answer 503 and
    # progress stays on the device.
    supabase_url: str | None = None
    supabase_jwt_secret: SecretStr | None = None
    supabase_jwt_audience: str = "authenticated"

    @property
    def accounts_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_url.strip()) or bool(
            self.supabase_jwt_secret and self.supabase_jwt_secret.get_secret_value().strip()
        )

    @property
    def generation_models(self) -> list[str]:
        fallbacks = [m.strip() for m in self.gemini_generation_fallbacks.split(",") if m.strip()]
        return [self.gemini_generation_model, *fallbacks]

    @property
    def gemini_configured(self) -> bool:
        return self.gemini_api_key is not None and bool(self.gemini_api_key.get_secret_value())

    @property
    def web_search_configured(self) -> bool:
        # `TAVILY_API_KEY=` copied from .env.example arrives as an empty string.
        return self.tavily_api_key is not None and bool(
            self.tavily_api_key.get_secret_value().strip()
        )

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.cors_allow_origins.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
