"""The notice endpoint. No database: boards are files the crawler wrote.

Rows here are synthetic, shaped like crawler.notices output, to test one rule
each. They are test inputs and never reach a student.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from agrilok_api import notices
from agrilok_api.routes import router
from agrilok_core.levels import ExamLevel

HOST = "https://ppsc.lumbini.gov.np"


def _row(number: int, levels: list[str], agriculture: bool = True, **extra: Any) -> dict[str, Any]:
    return {
        "id": f"ppsc-lumbini:{number}",
        "number": number,
        "title": f"सूचना {number}",
        "url": f"{HOST}/notice/{number}",
        "pdf_url": f"{HOST}/media/notices/{number}.pdf",
        "published_bs_printed": "मंसिर ४, २०८३",
        "published_bs": "2083-08-04",
        "levels": levels,
        "agriculture": agriculture,
        "kind": "exam",
        **extra,
    }


def _write(tmp_path: Path, rows: list[dict[str, Any]], **overrides: Any) -> Path:
    board = {
        "source_id": "ppsc-lumbini",
        "board_url": f"{HOST}/notices",
        "fetched_at": "2026-11-25T10:00:00+00:00",
        "notices": rows,
        **overrides,
    }
    (tmp_path / "ppsc-lumbini.json").write_text(json.dumps(board), encoding="utf-8")
    return tmp_path


def test_a_level_sees_only_its_own_agriculture_notices(tmp_path: Path) -> None:
    directory = _write(
        tmp_path,
        [
            _row(1, ["level_4"]),
            _row(2, ["level_7"]),
            _row(3, ["level_4", "level_7"]),
            _row(4, []),
            _row(5, ["level_4"], agriculture=False),
        ],
    )
    (board,) = notices.boards_for("lumbini", directory)
    assert [n["number"] for n in notices.for_level(board, ExamLevel.LEVEL_4)] == [3, 1]
    assert [n["number"] for n in notices.for_level(board, ExamLevel.LEVEL_7)] == [3, 2]


def test_newest_first_by_the_printed_bs_date(tmp_path: Path) -> None:
    directory = _write(
        tmp_path,
        [
            _row(10, ["level_4"], published_bs="2083-06-29"),
            _row(11, ["level_4"], published_bs="2083-08-04"),
            _row(12, ["level_4"], published_bs=None),
        ],
    )
    (board,) = notices.boards_for("lumbini", directory)
    assert [n["number"] for n in notices.for_level(board, ExamLevel.LEVEL_4)] == [11, 10, 12]


def test_a_link_to_another_host_is_dropped(tmp_path: Path) -> None:
    directory = _write(
        tmp_path,
        [
            _row(1, ["level_4"], url="https://evil.example/notice/1"),
            _row(2, ["level_4"], pdf_url="https://giwmscdnone.gov.np/x.pdf"),
            _row(3, ["level_4"], url="http://ppsc.lumbini.gov.np/notice/3"),
        ],
    )
    (board,) = notices.boards_for("lumbini", directory)
    shown = notices.for_level(board, ExamLevel.LEVEL_4)
    assert [n["number"] for n in shown] == [2]
    assert shown[0]["pdf_url"] is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"source_id": "someone-else"},
        {"board_url": "https://evil.example/notices"},
    ],
)
def test_a_board_that_is_not_what_it_claims_is_ignored(
    tmp_path: Path, overrides: dict[str, Any]
) -> None:
    directory = _write(tmp_path, [_row(1, ["level_4"])], **overrides)
    assert notices.boards_for("lumbini", directory) == []


def test_no_board_file_and_a_broken_one_both_mean_no_board(tmp_path: Path) -> None:
    assert notices.boards_for("lumbini", tmp_path) == []
    (tmp_path / "ppsc-lumbini.json").write_text("{not json", encoding="utf-8")
    assert notices.boards_for("lumbini", tmp_path) == []


def test_another_province_has_no_board(tmp_path: Path) -> None:
    directory = _write(tmp_path, [_row(1, ["level_4"])])
    assert notices.boards_for("koshi", directory) == []


# --- The route ------------------------------------------------------------------------------


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    _write(tmp_path, [_row(1, ["level_4"]), _row(2, ["level_7"]), _row(3, [])])
    monkeypatch.setenv("AGRILOK_NOTICE_DIR", str(tmp_path))
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_the_route_serves_one_level_with_its_board(client: TestClient) -> None:
    body = client.get("/v1/levels/level_4/notices", params={"province": "lumbini"}).json()
    (board,) = body["boards"]
    assert body["level"] == "level_4"
    assert board["province"] == "lumbini"
    assert board["board_url"] == f"{HOST}/notices"
    assert board["fetched_at"] == "2026-11-25T10:00:00+00:00"
    assert [n["number"] for n in board["notices"]] == [1]
    assert board["notices"][0]["url"] == f"{HOST}/notice/1"


def test_the_route_rejects_an_unknown_level(client: TestClient) -> None:
    assert client.get("/v1/levels/level_5/notices").status_code == 422


def test_a_province_without_a_board_gets_an_empty_list(client: TestClient) -> None:
    body = client.get("/v1/levels/level_7/notices", params={"province": "koshi"}).json()
    assert body == {"level": "level_7", "boards": []}


def test_a_notice_for_all_technical_posts_at_the_level_is_shown_and_says_so(
    tmp_path: Path,
) -> None:
    directory = _write(
        tmp_path,
        [
            _row(1, ["level_7"], agriculture=False, technical=True),
            _row(2, ["level_7"], agriculture=True),
            _row(3, ["level_7"], agriculture=False, technical=False),
            _row(4, ["level_4"], agriculture=False, technical=True),
        ],
    )
    (board,) = notices.boards_for("lumbini", directory)
    shown = notices.for_level(board, ExamLevel.LEVEL_7)
    assert [(n["number"], n["scope"]) for n in shown] == [(2, "agriculture"), (1, "technical")]


def test_a_board_written_before_the_technical_flag_still_reads(tmp_path: Path) -> None:
    row = _row(1, ["level_7"])
    del row["agriculture"]
    directory = _write(tmp_path, [row, _row(2, ["level_7"])])
    (board,) = notices.boards_for("lumbini", directory)
    assert [n["number"] for n in notices.for_level(board, ExamLevel.LEVEL_7)] == [2]


def test_a_board_dated_in_ad_sorts_and_passes_its_date_through(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = [
        {**_row(0, ["level_7"]), "id": "ppsc-gandaki:a", "published_bs": None,
         "published_bs_printed": "", "published_ad": "2026-10-01",
         "url": "https://ppsc.gandaki.gov.np/list/notice_bord/a", "pdf_url": None},
        {**_row(0, ["level_7"]), "id": "ppsc-gandaki:b", "published_bs": None,
         "published_bs_printed": "", "published_ad": "2026-10-14",
         "url": "https://ppsc.gandaki.gov.np/list/notice_bord/b", "pdf_url": None},
    ]  # fmt: skip
    board = {
        "source_id": "ppsc-gandaki",
        "board_url": "https://ppsc.gandaki.gov.np/list/notice_bord",
        "fetched_at": "2026-11-25T10:00:00+00:00",
        "notices": rows,
    }
    (tmp_path / "ppsc-gandaki.json").write_text(json.dumps(board), encoding="utf-8")
    monkeypatch.setenv("AGRILOK_NOTICE_DIR", str(tmp_path))
    app = FastAPI()
    app.include_router(router)
    body = TestClient(app).get("/v1/levels/level_7/notices", params={"province": "gandaki"}).json()
    (served,) = body["boards"]
    assert [n["published_ad"] for n in served["notices"]] == ["2026-10-14", "2026-10-01"]


# --- What ships with the API ---------------------------------------------------------


def test_without_crawled_files_the_bundled_boards_are_served(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("AGRILOK_NOTICE_DIR", raising=False)
    monkeypatch.setattr(notices, "_crawled_dir", lambda: None)
    boards = notices.boards_for("lumbini")
    assert [b.source_id for b in boards] == ["ppsc-lumbini"]
    assert boards[0].fetched_at


def test_only_notices_that_can_be_shown_are_bundled() -> None:
    files = list(notices.BUNDLED_DIR.glob("*.json"))
    assert files
    for path in files:
        board = notices.load_board(path.stem, notices.BUNDLED_DIR)
        assert board is not None, path.name
        raw = json.loads(path.read_text(encoding="utf-8"))["notices"]
        shown = {n["id"] for level in ExamLevel for n in notices.for_level(board, level)}
        assert {n["id"] for n in raw} == shown


def test_a_folder_of_crawled_files_wins_over_the_bundle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("AGRILOK_NOTICE_DIR", raising=False)
    monkeypatch.setattr(notices, "_crawled_dir", lambda: tmp_path)
    assert notices.notice_dir() == tmp_path
