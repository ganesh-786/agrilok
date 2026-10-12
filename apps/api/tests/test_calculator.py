"""Arithmetic a student can rely on, and nothing that is not arithmetic."""

from __future__ import annotations

import pytest

from agrilok_api.tools.calculator import (
    CalculationError,
    calculate,
    exam_score,
    time_per_question,
)


@pytest.mark.parametrize(
    ("expression", "result"),
    [
        ("0.1 + 0.2", "0.3"),  # decimal, not binary: a float gives 0.30000000000000004
        ("2 + 3 * 4", "14"),
        ("(2 + 3) * 4", "20"),
        ("100 * 20 / 100", "20"),
        ("1 / 3", "0.333333333333"),
        ("2 ** 10", "1024"),
        ("2 ** -2", "0.25"),
        ("-7 // 2", "-4"),  # rounds down, as taught
        ("-7 % 2", "1"),
        ("7.5 // 2", "3"),
        ("sqrt(2.25)", "1.5"),
        ("abs(-4.50)", "4.5"),
        ("round(2.5)", "3"),  # half up, not banker's rounding
        ("round(0.125, 2)", "0.13"),
        ("round(-2.5)", "-3"),
        ("min(3, 1.5, 2)", "1.5"),
        ("max(3, 1.5, 2)", "3"),
        ("+5 - -5", "10"),
        ("1000000 * 1000000", "1000000000000"),
        ("0 * 5", "0"),
    ],
)
def test_arithmetic_is_exact_and_reads_as_a_student_writes_it(expression: str, result: str) -> None:
    assert calculate(expression).result == result


def test_devanagari_digits_and_the_signs_students_type_are_read() -> None:
    done = calculate("२५ × ४ ÷ १० − १ + 2^3")

    assert done.expression == "25 * 4 / 10 - 1 + 2**3"
    assert done.result == "17"


@pytest.mark.parametrize(
    "expression",
    [
        "__import__('os').system('echo hi')",
        "open('/etc/passwd')",
        "().__class__",
        "x + 1",
        "'a' * 3",
        "1 if 2 else 3",
        "1 < 2",
        "[1, 2]",
        "lambda: 1",
        "round(2.5, ndigits=0)",
        "True + 1",
        "sqrt",
        "pow(2, 3)",
        "1; 2",
        "2 +",
        "",
        "   ",
    ],
)
def test_anything_that_is_not_arithmetic_is_refused_and_never_run(expression: str) -> None:
    with pytest.raises(CalculationError):
        calculate(expression)


@pytest.mark.parametrize(
    ("expression", "why"),
    [
        ("1 / 0", "division by zero"),
        ("5 % 0", "division by zero"),
        ("0 ** -1", "division by zero"),
        ("9 ** 999", "the power is too large"),
        ("10 ** 100", "too large"),
        ("2 ** 0.5", "whole number"),
        ("sqrt(-1)", "negative"),
        ("1e308 * 10", "without an exponent"),
        ("round(1.5, 99)", "decimal places"),
        ("sqrt(1, 2)", "wrong number of values"),
        ("1" * 40, "too long"),
        ("1 + " * 80 + "1", "under 200 characters"),
        ("(" * 150 + "1" + ")" * 150, "under 200 characters"),
    ],
)
def test_a_sum_that_cannot_be_done_says_why_in_words(expression: str, why: str) -> None:
    with pytest.raises(CalculationError, match=why):
        calculate(expression)


def test_a_deeply_nested_or_very_long_sum_is_stopped_before_it_costs_anything() -> None:
    nested = "-" * 190 + "1"

    with pytest.raises(CalculationError, match="too long"):
        calculate(nested)


def test_an_objective_paper_is_scored_with_its_negative_marking() -> None:
    # 50 questions of 2 marks, 20 percent of a question's marks lost per wrong answer.
    score = exam_score(
        correct=30, wrong=10, unanswered=10, marks_per_question=2, negative_percent=20
    )

    assert (score.maximum, score.gained, score.deducted, score.score, score.percent) == (
        "100",
        "60",
        "4",
        "56",
        "56",
    )


def test_a_score_can_fall_below_zero_and_fractions_of_a_mark_are_kept() -> None:
    score = exam_score(correct=1, wrong=9, marks_per_question="2.5", negative_percent=50)

    assert (score.gained, score.deducted, score.score, score.percent) == (
        "2.5",
        "11.25",
        "-8.75",
        "-35",
    )


def test_no_negative_marking_is_the_default() -> None:
    assert exam_score(correct=7, wrong=3, marks_per_question=1).score == "7"


@pytest.mark.parametrize(
    "arguments",
    [
        {"correct": -1, "wrong": 0, "marks_per_question": 2},
        {"correct": 0, "wrong": 0, "marks_per_question": 2},
        {"correct": 1, "wrong": 0, "marks_per_question": 0},
        {"correct": 1, "wrong": 0, "marks_per_question": 2, "negative_percent": 101},
        {"correct": 1, "wrong": 0, "marks_per_question": "two"},
        {"correct": True, "wrong": 0, "marks_per_question": 2},
        {"correct": 1.5, "wrong": 0, "marks_per_question": 2},
    ],
)
def test_a_marking_scheme_that_makes_no_sense_is_refused(arguments: dict[str, object]) -> None:
    with pytest.raises(CalculationError):
        exam_score(**arguments)  # type: ignore[arg-type]


def test_the_time_for_each_question_is_given_in_seconds_and_as_minutes() -> None:
    assert time_per_question(minutes=45, questions=50).seconds_per_question == "54"
    assert time_per_question(minutes=45, questions=50).as_minutes == "0:54"
    assert time_per_question(minutes=135, questions=16).as_minutes == "8:26"
    assert time_per_question(minutes="2.5", questions=1).as_minutes == "2:30"
    # 59.6 seconds rounds up to the next whole minute, not to "0:60".
    assert time_per_question(minutes="29.8", questions=30).as_minutes == "1:00"


@pytest.mark.parametrize(
    "arguments",
    [
        {"minutes": 0, "questions": 10},
        {"minutes": 45, "questions": 0},
        {"minutes": "soon", "questions": 10},
        {"minutes": 45, "questions": 2.5},
        {"minutes": 2000, "questions": 10},
    ],
)
def test_a_paper_with_no_time_or_no_questions_is_refused(arguments: dict[str, object]) -> None:
    with pytest.raises(CalculationError):
        time_per_question(**arguments)  # type: ignore[arg-type]
