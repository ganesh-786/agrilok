"""Export the golden set's real past-paper questions for students to practise.

    uv run python -m evaluation.past_papers          # rewrite the web app's copy
    uv run python -m evaluation.past_papers --check  # fail if the copy is stale

The golden set records each real question's stem, the answer the paper keys
as correct, and where the paper came from. It does not record the other three
options. They are never written in here: a made-up distractor would be study
content the commission never set. So the web app shows these as question and
answer cards, not as multiple choice.

A question whose answer only makes sense next to its options ("all of the
above") is left out, with the reason written into the export.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml

from evaluation.golden import DEFAULT_PATH, REAL, REPO

OUT = REPO / "apps" / "web" / "content" / "past-papers.json"

# Paper ids the owner has agreed to show to students. A paper not listed here is
# left out whole: nearly every question of one paper is close to republishing a
# government document (CONTRIBUTING.md), so each is its own decision. None yet.
PUBLISHED: frozenset[str] = frozenset()

# Answers that point at the other options instead of stating a fact.
_NEEDS_OPTIONS = re.compile(r"माथिका सबै|all of the above|none of the above|माथिका कुनै", re.I)
# "Koshi PSC, ..., Level 4, 2082/01/27 BS, Q12. ..." -> the paper and the question number.
_SOURCE = re.compile(r"^(?P<paper>.+?, \d{4}/\d{2}/\d{2} BS), Q(?P<number>\d+)\b")
# The commission page the owner checked the answer key against, recorded in the source note.
_CHECKED_AGAINST = re.compile(r"Corroborated against (?P<url>\S+?)\.?$")
_LEVELS = {4: "level_4", 7: "level_7"}


def export(entries: list[dict[str, Any]], published: frozenset[str] = PUBLISHED) -> dict[str, Any]:
    papers: dict[str, dict[str, Any]] = {}
    left_out = []
    for entry in entries:
        if entry.get("type") != REAL:
            continue
        source = str(entry.get("source") or "")
        match = _SOURCE.match(source)
        level = _LEVELS.get(int(entry.get("exam_level") or 0))
        if not match or level is None or not entry.get("verified_on"):
            left_out.append({"id": entry["id"], "reason": "no paper, level or check date recorded"})
            continue
        answer = str(entry.get("reference_answer") or "").strip()
        if not answer or _NEEDS_OPTIONS.search(answer):
            left_out.append({"id": entry["id"], "reason": "the answer needs the paper's options"})
            continue
        paper = papers.setdefault(
            match["paper"],
            {
                "id": re.sub(r"[^a-z0-9]+", "-", match["paper"].lower()).strip("-"),
                "title": match["paper"],
                "level": level,
                "province": entry.get("province"),
                "checked_against": None,
                "questions": [],
            },
        )
        checked = _CHECKED_AGAINST.search(source)
        if checked and paper["checked_against"] is None:
            url = checked["url"]
            paper["checked_against"] = url if url.startswith("https://") else f"https://{url}"
        paper["questions"].append(
            {
                "id": entry["id"],
                "number": int(match["number"]),
                "question": str(entry["question"]).strip(),
                "answer": answer,
                "group": entry.get("service_group"),
                "checked_on": str(entry["verified_on"]),
            }
        )
    held = sorted(p["id"] for p in papers.values() if p["id"] not in published)
    papers = {title: p for title, p in papers.items() if p["id"] in published}
    for paper in papers.values():
        paper["questions"].sort(key=lambda q: q["number"])
    return {
        "generated_from": "data/golden-set/questions.yaml",
        "papers": list(papers.values()),
        "not_published": held,
        "left_out": left_out,
    }


def render(path: Path = DEFAULT_PATH) -> str:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return json.dumps(export(data.get("questions") or []), ensure_ascii=False, indent=2) + "\n"


def main(argv: list[str]) -> int:
    text = render()
    if "--check" in argv:
        current = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        if current != text:
            print(f"{OUT} is out of date; run: uv run python -m evaluation.past_papers")
            return 1
        return 0
    # LF on every OS, so the committed file is the same bytes everywhere.
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
