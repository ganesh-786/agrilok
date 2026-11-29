"""Student accounts end to end: token checks, progress and mock tests (ADR-0017).

Tokens are signed here the way Supabase signs them, with the legacy shared
secret or with an ES256 key published as JWKS. The database is real, so the
isolation tests go through row-level security, not a mock of it.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import time
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID, uuid4

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from pydantic import SecretStr

from agrilok_api.accounts import Student
from agrilok_api.main import create_app
from agrilok_api.students import STUDENT_LIMITS, as_student
from agrilok_core.runtime import Runtime
from agrilok_core.settings import Settings

PROJECT = "https://project.supabase.test"
SECRET = "test-jwt-secret-at-least-32-bytes-long"  # noqa: S105 - a test signing key
A = UUID("00000000-0000-4000-8000-00000000000a")
B = UUID("00000000-0000-4000-8000-00000000000b")
L4 = "/v1/me/levels/level_4"
L7 = "/v1/me/levels/level_7"


def token(
    sub: UUID | str = A,
    *,
    key: Any = SECRET,
    alg: str = "HS256",
    kid: str | None = None,
    **claims: Any,
) -> str:
    now = int(time.time())
    body = {
        "sub": str(sub),
        "aud": "authenticated",
        "iss": f"{PROJECT}/auth/v1",
        "role": "authenticated",
        "is_anonymous": True,
        "iat": now,
        "exp": now + 3600,
        **claims,
    }
    return jwt.encode(body, key, algorithm=alg, headers={"kid": kid} if kid else None)


def _segment(obj: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")


def auth(sub: UUID | str = A, **kw: Any) -> dict[str, str]:
    return {"authorization": f"Bearer {token(sub, **kw)}"}


@pytest.fixture(autouse=True)
def _clear_limits() -> None:
    STUDENT_LIMITS._windows.clear()


@pytest.fixture
async def accounts(settings: Settings, runtime: Runtime) -> AsyncIterator[httpx.AsyncClient]:
    configured = settings.model_copy(
        update={"supabase_url": PROJECT, "supabase_jwt_secret": SecretStr(SECRET)}
    )
    app = create_app(configured, runtime=runtime)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http,
    ):
        yield http


def progress(**answers: str) -> dict[str, Any]:
    return {
        "data": {
            "answers": {
                qid: {
                    "attempts": 1,
                    "correct": 0,
                    "lastChoice": choice,
                    "lastCorrect": False,
                    "lastAt": "2026-11-28T07:00:00.000Z",
                    "stage": 1,
                    "due": "2026-11-29",
                }
                for qid, choice in answers.items()
            },
            "studied": {"u1-1.1": "2026-11-27T10:00:00Z"},
            "lastTopicId": "u1-1.1",
            "saved": ["q-2"],
            "savedAt": "2026-11-27T10:00:00Z",
        }
    }


def attempt(**overrides: Any) -> dict[str, Any]:
    body = {
        "id": str(uuid4()),
        "syllabus_id": "lumbini-level-4",
        "started_at": "2026-11-28T06:00:00Z",
        "submitted_at": "2026-11-28T06:12:30Z",
        "minutes_allowed": 15,
        "seconds_used": 750,
        "question_count": 10,
        "real_question_count": 50,
        "correct": 6,
        "wrong": 3,
        "skipped": 1,
        "net": 5.4,
        "out_of": 10,
        "timed_out": False,
        "by_subject": [{"subject_id": "s1", "right": 4, "total": 6}],
    }
    return body | overrides


# --- The token -------------------------------------------------------------------


async def test_without_a_token_the_student_is_asked_to_sign_in(
    accounts: httpx.AsyncClient,
) -> None:
    response = await accounts.get(f"{L4}/progress/lumbini-level-4")
    assert response.status_code == 401
    assert response.headers["www-authenticate"].startswith("Bearer")


@pytest.mark.parametrize(
    "bad",
    [
        {"key": "another-secret-that-is-also-32-bytes-long"},
        {"exp": int(time.time()) - 3600},
        {"aud": "anon"},
        {"iss": "https://elsewhere.supabase.test/auth/v1"},
        {"sub": "not-a-uuid"},
    ],
    ids=["wrong-signature", "expired", "wrong-audience", "wrong-issuer", "subject-not-uuid"],
)
async def test_a_token_supabase_did_not_issue_for_this_project_is_refused(
    accounts: httpx.AsyncClient, bad: dict[str, Any]
) -> None:
    sub = bad.pop("sub", A)
    response = await accounts.get(f"{L4}/progress/lumbini-level-4", headers=auth(sub, **bad))
    assert response.status_code == 401


async def test_an_unsigned_token_is_refused(accounts: httpx.AsyncClient) -> None:
    unsigned = jwt.encode(
        {"sub": str(A), "aud": "authenticated", "exp": int(time.time()) + 60},
        # PyJWT's "none" algorithm takes "" as no key; None is not in its type.
        key="",
        algorithm="none",
    )
    response = await accounts.get(
        f"{L4}/progress/lumbini-level-4", headers={"authorization": f"Bearer {unsigned}"}
    )
    assert response.status_code == 401


async def test_without_accounts_set_up_the_routes_say_so(client: httpx.AsyncClient) -> None:
    response = await client.get(f"{L4}/progress/lumbini-level-4", headers=auth())
    assert response.status_code == 503


async def test_in_production_an_account_route_needs_the_internal_token(
    accounts: httpx.AsyncClient, runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runtime.settings, "app_env", "production")
    path = f"{L4}/progress/lumbini-level-4"
    assert (await accounts.get(path, headers=auth())).status_code == 403
    inside = auth() | {"x-agrilok-internal": "internal-secret"}
    assert (await accounts.get(path, headers=inside)).status_code == 200


# --- Progress ------------------------------------------------------------------------


async def test_progress_saved_is_progress_read_back(accounts: httpx.AsyncClient) -> None:
    path = f"{L4}/progress/lumbini-level-4"
    empty = (await accounts.get(path, headers=auth())).json()
    assert empty["data"] is None

    saved = await accounts.put(path, json=progress(**{"q-1": "b"}), headers=auth())
    assert saved.status_code == 200
    back = (await accounts.get(path, headers=auth())).json()
    assert back["data"]["answers"]["q-1"]["lastChoice"] == "b"
    assert back["data"]["saved"] == ["q-2"]
    assert back["updated_at"] is not None


async def test_one_students_progress_is_never_anothers(accounts: httpx.AsyncClient) -> None:
    path = f"{L4}/progress/lumbini-level-4"
    await accounts.put(path, json=progress(**{"q-1": "a"}), headers=auth(A))
    await accounts.put(path, json=progress(**{"q-9": "d"}), headers=auth(B))

    seen_by_a = (await accounts.get(path, headers=auth(A))).json()["data"]["answers"]
    seen_by_b = (await accounts.get(path, headers=auth(B))).json()["data"]["answers"]
    assert list(seen_by_a) == ["q-1"]
    assert list(seen_by_b) == ["q-9"]


async def test_a_level_4_syllabus_cannot_be_saved_or_read_as_level_7(
    accounts: httpx.AsyncClient,
) -> None:
    await accounts.put(f"{L4}/progress/lumbini-level-4", json=progress(q="a"), headers=auth())
    crossed = await accounts.put(
        f"{L7}/progress/lumbini-level-4", json=progress(q="b"), headers=auth()
    )
    assert crossed.status_code == 409
    read_as_7 = (await accounts.get(f"{L7}/progress/lumbini-level-4", headers=auth())).json()
    assert read_as_7["data"] is None
    kept = (await accounts.get(f"{L4}/progress/lumbini-level-4", headers=auth())).json()
    assert kept["data"]["answers"]["q"]["lastChoice"] == "a"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda b: b["data"].update(extra="field"),
        lambda b: b["data"]["answers"]["q"].update(lastChoice="e"),
        lambda b: b["data"]["answers"]["q"].update(stage=9),
        lambda b: b["data"].update(saved=["../x"]),
        lambda b: b["data"].update(
            answers={f"q{i}": b["data"]["answers"]["q"] for i in range(5001)}
        ),
    ],
    ids=["unknown-field", "option-outside-a-d", "stage-out-of-range", "bad-id", "too-many"],
)
async def test_progress_that_is_not_the_devices_shape_is_refused(
    accounts: httpx.AsyncClient, mutate: Any
) -> None:
    body = progress(q="a")
    mutate(body)
    response = await accounts.put(f"{L4}/progress/lumbini-level-4", json=body, headers=auth())
    assert response.status_code == 422


async def test_a_bad_syllabus_id_never_reaches_the_database(accounts: httpx.AsyncClient) -> None:
    response = await accounts.get(f"{L4}/progress/a%00b", headers=auth())
    assert response.status_code == 422


# --- Mock tests --------------------------------------------------------------------


async def test_a_finished_mock_is_kept_once_even_when_sent_twice(
    accounts: httpx.AsyncClient,
) -> None:
    body = attempt()
    first = await accounts.post(f"{L4}/mocks", json=body, headers=auth())
    again = await accounts.post(f"{L4}/mocks", json=body, headers=auth())
    assert (first.status_code, again.status_code) == (201, 200)
    listed = (await accounts.get(f"{L4}/mocks/lumbini-level-4", headers=auth())).json()
    assert [m["id"] for m in listed] == [body["id"]]
    assert listed[0]["net"] == 5.4
    assert listed[0]["by_subject"] == [{"subject_id": "s1", "right": 4, "total": 6}]


async def test_mock_history_is_newest_first_and_private(accounts: httpx.AsyncClient) -> None:
    older = attempt(submitted_at="2026-11-27T06:12:00Z", started_at="2026-11-27T06:00:00Z")
    newer = attempt()
    for body in (older, newer):
        await accounts.post(f"{L4}/mocks", json=body, headers=auth(A))
    mine = (await accounts.get(f"{L4}/mocks/lumbini-level-4", headers=auth(A))).json()
    theirs = (await accounts.get(f"{L4}/mocks/lumbini-level-4", headers=auth(B))).json()
    assert [m["id"] for m in mine] == [newer["id"], older["id"]]
    assert theirs == []


async def test_a_mock_with_the_same_id_under_another_level_is_refused(
    accounts: httpx.AsyncClient,
) -> None:
    body = attempt()
    await accounts.post(f"{L4}/mocks", json=body, headers=auth())
    assert (await accounts.post(f"{L7}/mocks", json=body, headers=auth())).status_code == 409
    assert (await accounts.get(f"{L7}/mocks/lumbini-level-4", headers=auth())).json() == []


@pytest.mark.parametrize(
    "overrides",
    [
        {"correct": 9},
        {"real_question_count": 5},
        {"submitted_at": "2026-11-28T05:00:00Z"},
        {"net": 11},
        {"unknown": True},
    ],
    ids=[
        "counts-do-not-add-up",
        "real-paper-smaller",
        "ends-before-start",
        "net-over-marks",
        "unknown-field",
    ],
)
async def test_an_impossible_mock_result_is_refused(
    accounts: httpx.AsyncClient, overrides: dict[str, Any]
) -> None:
    response = await accounts.post(f"{L4}/mocks", json=attempt(**overrides), headers=auth())
    assert response.status_code == 422


# --- Deleting, and limits ------------------------------------------------------------


async def test_deleting_my_data_removes_mine_and_nobody_elses(accounts: httpx.AsyncClient) -> None:
    for student in (A, B):
        await accounts.put(
            f"{L4}/progress/lumbini-level-4", json=progress(q="a"), headers=auth(student)
        )
        await accounts.post(f"{L4}/mocks", json=attempt(), headers=auth(student))

    deleted = (await accounts.delete("/v1/me/data", headers=auth(A))).json()
    assert deleted == {"progress": 1, "mock_attempts": 1}
    gone = (await accounts.get(f"{L4}/progress/lumbini-level-4", headers=auth(A))).json()
    kept = (await accounts.get(f"{L4}/progress/lumbini-level-4", headers=auth(B))).json()
    assert gone["data"] is None
    assert kept["data"] is not None


async def test_saving_too_often_is_limited_per_student(accounts: httpx.AsyncClient) -> None:
    path = f"{L4}/progress/lumbini-level-4"
    statuses = [(await accounts.get(path, headers=auth(A))).status_code for _ in range(61)]
    assert statuses[:60] == [200] * 60
    assert statuses[60] == 429
    assert (await accounts.get(path, headers=auth(B))).status_code == 200


# --- Asymmetric keys (new Supabase projects) -------------------------------------------


@pytest.fixture
def signing_key() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP256R1())


async def _jwks_client(
    settings: Settings,
    runtime: Runtime,
    keys: list[tuple[str, ec.EllipticCurvePrivateKey]],
    fetches: list[str],
) -> tuple[Any, httpx.AsyncClient]:
    def handler(request: httpx.Request) -> httpx.Response:
        fetches.append(str(request.url))
        published = []
        for kid, private in keys:
            jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(private.public_key()))
            published.append(jwk | {"kid": kid, "alg": "ES256", "use": "sig"})
        return httpx.Response(200, json={"keys": published})

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    configured = settings.model_copy(update={"supabase_url": PROJECT, "supabase_jwt_secret": None})
    return create_app(configured, runtime=runtime, accounts_http=http), http


async def test_a_token_signed_with_the_projects_published_key_is_accepted(
    settings: Settings, runtime: Runtime, signing_key: ec.EllipticCurvePrivateKey
) -> None:
    fetches: list[str] = []
    app, http = await _jwks_client(settings, runtime, [("k1", signing_key)], fetches)
    path = f"{L4}/progress/lumbini-level-4"
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c,
    ):
        good = auth(key=signing_key, alg="ES256", kid="k1")
        assert (await c.get(path, headers=good)).status_code == 200
        assert (await c.get(path, headers=good)).status_code == 200
        # With no shared secret configured, an HS256 token has nothing to check against.
        assert (await c.get(path, headers=auth())).status_code == 401
        other = ec.generate_private_key(ec.SECP256R1())
        forged = auth(key=other, alg="ES256", kid="k1")
        assert (await c.get(path, headers=forged)).status_code == 401
    await http.aclose()
    assert fetches == [f"{PROJECT}/auth/v1/.well-known/jwks.json"], "keys are cached"


async def test_a_rotated_key_is_picked_up_without_signing_anyone_out(
    settings: Settings, runtime: Runtime, signing_key: ec.EllipticCurvePrivateKey
) -> None:
    keys = [("k1", signing_key)]
    fetches: list[str] = []
    app, http = await _jwks_client(settings, runtime, keys, fetches)
    path = f"{L4}/progress/lumbini-level-4"
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c,
    ):
        assert (await c.get(path, headers=auth(key=signing_key, alg="ES256", kid="k1"))).is_success
        rotated = ec.generate_private_key(ec.SECP256R1())
        keys.append(("k2", rotated))
        # The new kid is unknown to the cache; it refetches once it is allowed to.
        await asyncio.sleep(1.05)
        response = await c.get(path, headers=auth(key=rotated, alg="ES256", kid="k2"))
        assert response.status_code == 200
    await http.aclose()
    assert len(fetches) == 2


async def test_days_practised_are_kept_and_bounded(accounts: httpx.AsyncClient) -> None:
    path = f"{L4}/progress/lumbini-level-4"
    body = progress(q="a")
    body["data"]["days"] = ["2026-11-26", "2026-11-27"]
    assert (await accounts.put(path, json=body, headers=auth())).status_code == 200
    back = (await accounts.get(path, headers=auth())).json()
    assert back["data"]["days"] == ["2026-11-26", "2026-11-27"]

    body["data"]["days"] = ["2026-02-30"]
    assert (await accounts.put(path, json=body, headers=auth())).status_code == 422
    body["data"]["days"] = ["2026-01-01"] * 401
    assert (await accounts.put(path, json=body, headers=auth())).status_code == 422


async def test_a_project_on_signing_keys_that_keeps_its_legacy_secret_accepts_its_tokens(
    settings: Settings, runtime: Runtime, signing_key: ec.EllipticCurvePrivateKey
) -> None:
    # The real project, measured 2026-11-28: tokens are ES256 and the legacy
    # secret is still configured. The first verifier refused every student.
    from cryptography.hazmat.primitives import serialization

    fetches: list[str] = []
    app, http = await _jwks_client(settings, runtime, [("k1", signing_key)], fetches)
    app = create_app(
        settings.model_copy(
            update={"supabase_url": PROJECT, "supabase_jwt_secret": SecretStr(SECRET)}
        ),
        runtime=runtime,
        accounts_http=http,
    )
    public_pem = signing_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    path = f"{L4}/progress/lumbini-level-4"
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c,
    ):
        es256 = auth(key=signing_key, alg="ES256", kid="k1")
        assert (await c.get(path, headers=es256)).status_code == 200
        # A legacy HS256 token signed with the real secret still works.
        assert (await c.get(path, headers=auth())).status_code == 200
        # Algorithm confusion: HS256 with the published public key as the
        # HMAC secret. PyJWT refuses to make one, so it is signed by hand.
        head = _segment({"alg": "HS256", "typ": "JWT", "kid": "k1"})
        body = _segment(
            {
                "sub": str(A),
                "aud": "authenticated",
                "iss": f"{PROJECT}/auth/v1",
                "exp": int(time.time()) + 600,
            }
        )
        mac = hmac.new(public_pem, f"{head}.{body}".encode(), hashlib.sha256).digest()
        confused = f"{head}.{body}.{base64.urlsafe_b64encode(mac).decode().rstrip('=')}"
        refused = await c.get(path, headers={"authorization": f"Bearer {confused}"})
        assert refused.status_code == 401
        wrong_secret = auth(key="not-the-project-secret-but-32-bytes!!")
        assert (await c.get(path, headers=wrong_secret)).status_code == 401
    await http.aclose()


# --- A deleted account stays deleted (migration 0012) ------------------------------


async def _rows(runtime: Runtime, student: UUID) -> int:
    async with runtime.pool.connection() as conn:
        cur = await conn.execute(
            "select (select count(*) from student_progress where student_id = %(s)s) + "
            "(select count(*) from mock_attempts where student_id = %(s)s) as n",
            {"s": student},
        )
        row = await cur.fetchone()
    assert row is not None
    return int(row["n"])


async def test_a_save_that_arrives_after_the_delete_is_refused(
    accounts: httpx.AsyncClient, runtime: Runtime
) -> None:
    # The token is still valid, as a real one is until it expires.
    path = f"{L4}/progress/lumbini-level-4"
    await accounts.put(path, json=progress(q1="a"), headers=auth())
    deleted = await accounts.delete("/v1/me/data", headers=auth())
    assert deleted.status_code == 200

    late = await accounts.put(path, json=progress(q1="a"), headers=auth())
    late_mock = await accounts.post(f"{L4}/mocks", json=attempt(), headers=auth())

    assert (late.status_code, late_mock.status_code) == (410, 410)
    assert await _rows(runtime, A) == 0


async def test_deleting_twice_is_fine_and_touches_nobody_else(
    accounts: httpx.AsyncClient,
) -> None:
    for _ in range(2):
        deleted = await accounts.delete("/v1/me/data", headers=auth())
        assert deleted.status_code == 200
    saved = await accounts.put(
        f"{L4}/progress/lumbini-level-4", json=progress(q1="a"), headers=auth(B)
    )
    assert saved.status_code == 200


async def test_a_delete_waits_for_a_save_in_progress_and_removes_it(
    accounts: httpx.AsyncClient, runtime: Runtime
) -> None:
    # The save has written its row and not committed when delete is pressed.
    async with as_student(runtime.pool, Student(A, True)) as conn:
        await conn.execute(
            "insert into student_progress (student_id, level, syllabus_id, data) "
            "values (student_id(), 'level_4', 'lumbini-level-4', '{}')"
        )
        deleting = asyncio.create_task(accounts.delete("/v1/me/data", headers=auth()))
        await asyncio.sleep(0.5)
        assert not deleting.done()
    response = await deleting
    assert response.json() == {"progress": 1, "mock_attempts": 0}
    assert await _rows(runtime, A) == 0


async def test_a_save_waits_for_a_delete_in_progress_and_is_refused(
    accounts: httpx.AsyncClient, runtime: Runtime
) -> None:
    async with as_student(runtime.pool, Student(A, True)) as conn:
        await conn.execute("insert into student_deletions (student_id) values (student_id())")
        saving = asyncio.create_task(
            accounts.put(f"{L4}/progress/lumbini-level-4", json=progress(q1="a"), headers=auth())
        )
        await asyncio.sleep(0.5)
        assert not saving.done()
    assert (await saving).status_code == 410
    assert await _rows(runtime, A) == 0
