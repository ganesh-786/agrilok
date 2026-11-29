"""Findings from the 2026-11-28 black-box probe, each pinned so it cannot come back.

F2: the shared quota could be spent by anyone who rotated X-Forwarded-For or
sent `fresh` on every question. F4: a NUL byte in a record id reached Postgres
and came back as a 500.
"""

from __future__ import annotations

import httpx
import pytest

from agrilok_api.routes import ASK_LIMITS, FRESH_LIMITS
from agrilok_core.runtime import Runtime

INTERNAL = {"x-agrilok-internal": "internal-secret"}


@pytest.fixture(autouse=True)
def _clear_limits() -> None:
    ASK_LIMITS._windows.clear()
    FRESH_LIMITS._windows.clear()


@pytest.fixture
def production(runtime: Runtime, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runtime.settings, "app_env", "production")


async def _ask(client: httpx.AsyncClient, headers: dict[str, str], **body: object) -> int:
    payload = {"question": "what is soil texture", **body}
    response = await client.post("/v1/levels/level_4/ask", json=payload, headers=headers)
    return response.status_code


@pytest.mark.usefixtures("production")
async def test_in_production_a_question_without_the_internal_token_is_refused(
    client: httpx.AsyncClient,
) -> None:
    assert await _ask(client, {}) == 403
    assert await _ask(client, {"x-agrilok-internal": "a guess"}) == 403
    assert await _ask(client, INTERNAL | {"x-agrilok-client": "one-browser"}) == 200


@pytest.mark.usefixtures("production")
async def test_in_production_rotating_forwarded_for_buys_no_questions(
    client: httpx.AsyncClient,
) -> None:
    # The probe's exact move: a new X-Forwarded-For per request, no token.
    statuses = [
        await _ask(client, {"x-forwarded-for": f"203.0.113.{i}"}, question=f"soil probe {i}")
        for i in range(10)
    ]
    assert set(statuses) == {403}


async def test_development_still_answers_without_a_token(client: httpx.AsyncClient) -> None:
    assert await _ask(client, {}) == 200


async def test_fresh_answers_have_their_own_smaller_limit(client: httpx.AsyncClient) -> None:
    headers = INTERNAL | {"x-agrilok-client": "one-browser"}
    fresh = [await _ask(client, headers, question=f"fresh {i} soil", fresh=True) for i in range(3)]
    assert fresh == [200, 200, 429]
    # The ordinary limit is untouched: cached and new questions still go through.
    assert await _ask(client, headers, question="an ordinary question") == 200


async def test_the_fresh_limit_is_per_client(client: httpx.AsyncClient) -> None:
    for i in range(2):
        await _ask(client, INTERNAL | {"x-agrilok-client": "a"}, question=f"f{i} soil", fresh=True)
    other = INTERNAL | {"x-agrilok-client": "b"}
    assert await _ask(client, other, question="f soil b", fresh=True) == 200


@pytest.mark.parametrize("path", ["/v1/documents/%00", "/v1/answers/%00"])
async def test_a_nul_byte_in_an_id_is_not_found_not_a_server_error(
    client: httpx.AsyncClient, path: str
) -> None:
    response = await client.get(path)
    assert response.status_code == 404


@pytest.mark.parametrize(
    "doc_id", ["a%00b", "..%2F..%2Fetc%2Fpasswd", "%E0%A4%95", "x" * 65, "LUM 03"]
)
async def test_a_document_id_outside_the_id_alphabet_is_not_found(
    client: httpx.AsyncClient, doc_id: str
) -> None:
    assert (await client.get(f"/v1/documents/{doc_id}")).status_code == 404


async def test_real_id_shapes_still_reach_the_database(client: httpx.AsyncClient) -> None:
    # token_urlsafe ids may start with "-" or "_"; slugs carry dots and dashes.
    # These are unknown ids, so 404 comes from the lookup, not the guard.
    for path in ["/v1/answers/-aB3_x9", "/v1/answers/_k2", "/v1/documents/LUM-03"]:
        response = await client.get(path)
        assert response.status_code == 404
        assert "no such" in response.json()["error"]["message"]
