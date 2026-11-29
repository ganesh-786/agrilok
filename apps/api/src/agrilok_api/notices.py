"""Notices read from a commission's own notice board, for one exam level.

The crawler writes one board file per commission (services/crawler,
crawler.notices). This module only filters them: a notice is shown to a level
when its title names that level and agriculture. A notice whose title names no
level is never shown as a Level 4 or Level 7 notice, so the exams cannot mix
through a guess. Titles and links are passed through exactly as published.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agrilok_core.levels import ExamLevel

_HERE = Path(__file__).resolve()
# The notices that ship with the API, for a host that has only the repository:
# data/derived is never committed. Made by scripts/bundle_notices.py, and only
# the notices this module could ever show.
BUNDLED_DIR = _HERE.parent / "boards"


def _crawled_dir() -> Path | None:
    """What the crawler last wrote, in a checkout that has run it."""
    repo = next((p for p in _HERE.parents if (p / "uv.lock").is_file()), None)
    found = repo / "data" / "derived" / "notices" if repo else None
    return found if found and any(found.glob("*.json")) else None


# Which commission each board belongs to. A board not listed here is not served,
# so a new source needs a deliberate line here as well as a whitelist approval.
BOARD_PROVINCE: dict[str, str] = {
    "ppsc-lumbini": "lumbini",
    "ppsc-madhesh": "madhesh",
    "ppsc-gandaki": "gandaki",
    "ppsc-karnali": "karnali",
    "psc-sudurpashchim": "sudurpaschim",
}

# Only links back to the commission that published the board are passed on.
BOARD_HOST: dict[str, str] = {
    "ppsc-lumbini": "ppsc.lumbini.gov.np",
    "ppsc-madhesh": "ppsc.madhesh.gov.np",
    "ppsc-gandaki": "ppsc.gandaki.gov.np",
    "ppsc-karnali": "ppsc.karnali.gov.np",
    "psc-sudurpashchim": "psc.sudurpashchim.gov.np",
}


@dataclass(frozen=True)
class Board:
    source_id: str
    province: str
    board_url: str
    fetched_at: str
    notices: list[dict[str, Any]]


def notice_dir() -> Path:
    configured = os.environ.get("AGRILOK_NOTICE_DIR", "").strip()
    return Path(configured) if configured else _crawled_dir() or BUNDLED_DIR


def _same_host(url: object, host: str) -> bool:
    if not isinstance(url, str) or not url.startswith("https://"):
        return False
    rest = url.removeprefix("https://")
    return rest.split("/", 1)[0].lower().removeprefix("www.") == host


def load_board(source_id: str, directory: Path | None = None) -> Board | None:
    province = BOARD_PROVINCE.get(source_id)
    host = BOARD_HOST.get(source_id)
    if province is None or host is None:
        return None
    path = (directory or notice_dir()) / f"{source_id}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if data.get("source_id") != source_id or not _same_host(data.get("board_url"), host):
        return None
    notices = [
        n
        for n in data.get("notices") or []
        if isinstance(n, dict) and _same_host(n.get("url"), host) and n.get("title")
    ]
    for n in notices:
        if not _same_host(n.get("pdf_url"), host):
            n["pdf_url"] = None
    return Board(
        source_id=source_id,
        province=province,
        board_url=str(data["board_url"]),
        fetched_at=str(data.get("fetched_at") or ""),
        notices=notices,
    )


def boards_for(province: str | None, directory: Path | None = None) -> list[Board]:
    boards = []
    for source_id, board_province in BOARD_PROVINCE.items():
        if province is not None and board_province != province:
            continue
        board = load_board(source_id, directory)
        if board is not None:
            boards.append(board)
    return boards


def _sort_key(notice: dict[str, Any]) -> tuple[str, int]:
    # Dates as YYYY-MM-DD sort as text. A board uses one calendar throughout
    # (BS, or AD for Gandaki), so the two are never compared. Undated rows last.
    date = notice.get("published_bs") or notice.get("published_ad") or ""
    return (str(date), int(notice.get("number") or 0))


def _scope(notice: dict[str, Any]) -> str | None:
    # An agriculture notice first; failing that, one for every technical post
    # at the level (agriculture is a technical service), such as new exam dates.
    if notice.get("agriculture") is True:
        return "agriculture"
    if notice.get("technical") is True:
        return "technical"
    return None


def for_level(board: Board, level: ExamLevel) -> list[dict[str, Any]]:
    chosen = []
    for n in board.notices:
        scope = _scope(n)
        if scope and level.value in (n.get("levels") or []):
            chosen.append({**n, "scope": scope})
    return sorted(chosen, key=_sort_key, reverse=True)
