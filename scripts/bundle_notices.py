"""Copy the notices the API can show into the API package, ready to commit.

    uv run python scripts/bundle_notices.py

The crawler writes every notice on a board to data/derived, which is never
committed. A host that deploys from the repository has only what is committed,
so this keeps the few that name an exam level and an agriculture or technical
post: the title, the date and the links to the commission's own page. Run it
after the crawler, then commit the change. Reads local files only.
"""

from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SOURCE = REPO / "data" / "derived" / "notices"
TARGET = REPO / "apps" / "api" / "src" / "agrilok_api" / "boards"


def shown(notice: dict[str, object]) -> bool:
    named = notice.get("agriculture") is True or notice.get("technical") is True
    return named and bool(notice.get("levels"))


def main() -> None:
    TARGET.mkdir(exist_ok=True)
    for path in sorted(SOURCE.glob("*.json")):
        board = json.loads(path.read_text(encoding="utf-8"))
        board["notices"] = [n for n in board["notices"] if shown(n)]
        text = json.dumps(board, ensure_ascii=False, indent=1) + "\n"
        (TARGET / path.name).write_bytes(text.encode("utf-8"))
        print(f"{path.name}: {len(board['notices'])} notice(s), read {board['fetched_at']}")


if __name__ == "__main__":
    main()
