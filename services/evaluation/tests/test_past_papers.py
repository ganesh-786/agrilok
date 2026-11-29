"""The practice export of real past-paper questions."""

from __future__ import annotations

from typing import Any

from evaluation import past_papers


def _entry(n: int, answer: str = "B. Codex", **extra: Any) -> dict[str, Any]:
    return {
        "id": f"PP-{n:02d}",
        "type": "real_past_paper",
        "question": f"प्रश्न {n}?",
        "reference_answer": answer,
        "source": f"Koshi PSC, Local Agriculture Service, Level 4, 2082/01/27 BS, Q{n}.",
        "exam_level": 4,
        "province": "koshi",
        "service_group": "agri_extension",
        "verified_on": "2026-09-18",
        **extra,
    }


PAPER = frozenset({"koshi-psc-local-agriculture-service-level-4-2082-01-27-bs"})


def test_a_paper_nobody_agreed_to_publish_is_left_out_whole() -> None:
    out = past_papers.export([_entry(1), _entry(2)])
    assert out["papers"] == []
    assert out["not_published"] == sorted(PAPER)


def test_real_questions_are_grouped_by_paper_in_question_order() -> None:
    out = past_papers.export([_entry(9), _entry(2), _entry(5, type="pipeline_smoke_test")], PAPER)
    (paper,) = out["papers"]
    assert paper["title"] == "Koshi PSC, Local Agriculture Service, Level 4, 2082/01/27 BS"
    assert paper["level"] == "level_4"
    assert [q["number"] for q in paper["questions"]] == [2, 9]
    assert paper["questions"][0]["answer"] == "B. Codex"


def test_an_answer_that_needs_its_options_is_left_out_with_a_reason() -> None:
    out = past_papers.export([_entry(19, answer="D. माथिका सबै (All of the above)")])
    assert out["papers"] == []
    assert out["left_out"] == [{"id": "PP-19", "reason": "the answer needs the paper's options"}]


def test_a_question_nobody_checked_is_left_out() -> None:
    out = past_papers.export([_entry(1, verified_on=None)])
    assert out["papers"] == []
    assert out["left_out"][0]["id"] == "PP-01"


def test_the_page_the_key_was_checked_against_is_kept_as_https() -> None:
    source = (
        "Koshi PSC, Local Agriculture Service, Level 4, 2082/01/27 BS, Q1. "
        "Corroborated against psc.koshi.gov.np/content/1297/mnmn/."
    )
    (paper,) = past_papers.export([_entry(1, source=source)], PAPER)["papers"]
    assert paper["checked_against"] == "https://psc.koshi.gov.np/content/1297/mnmn/"


def test_no_option_other_than_the_keyed_answer_is_ever_written() -> None:
    (paper,) = past_papers.export([_entry(1)], PAPER)["papers"]
    assert set(paper["questions"][0]) == {
        "id",
        "number",
        "question",
        "answer",
        "group",
        "checked_on",
    }


def test_the_web_copy_matches_the_golden_set() -> None:
    # Fails when questions.yaml changes without re-running the export.
    assert past_papers.OUT.read_text(encoding="utf-8") == past_papers.render()
