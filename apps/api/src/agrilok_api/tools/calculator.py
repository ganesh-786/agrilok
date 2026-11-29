"""Arithmetic done by code, not by a model (ADR-0014).

A language model gets sums wrong, and a wrong sum reads as confidently as a
right one. So where a number has to be worked out, it is worked out here,
exactly, and the working is the caller's own figures.

This is arithmetic only. There is no agronomy formula and no conversion
factor in this file, on purpose: a fertiliser dose or the size of a ropani is
a study fact, and a study fact needs a cited official source before a student
sees it (docs/data-governance.md). Add one only with its source.

Numbers are decimal, not binary, so 0.1 + 0.2 is 0.3. Rounding is half up, the
way it is taught, not the banker's rounding Python uses by default.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from decimal import (
    ROUND_FLOOR,
    ROUND_HALF_UP,
    Context,
    Decimal,
    DecimalException,
    DivisionByZero,
    InvalidOperation,
    Overflow,
    localcontext,
)

from agrilok_core.text import to_ascii_digits

MAX_EXPRESSION_CHARS = 200
MAX_NODES = 100
MAX_DIGITS = 30
MAX_EXPONENT = 100
MAX_ROUND_PLACES = 12
# Past this a result is not exam arithmetic, and it is cheaper to refuse than
# to let a tower of powers eat memory.
_LIMIT = Decimal(10) ** 60
_SHOWN_DIGITS = 12

# Signs a student types that Python does not read as arithmetic.
_SYMBOLS = str.maketrans({"×": "*", "÷": "/", "−": "-", "–": "-", "^": "**"})


class CalculationError(ValueError):
    """The expression cannot be worked out. The message is safe to show."""


def _checked(value: Decimal) -> Decimal:
    if not value.is_finite() or abs(value) > _LIMIT:
        raise CalculationError("the result is too large")
    return value


def _number(node: ast.Constant) -> Decimal:
    value = node.value
    # bool is an int in Python; True + 1 is not arithmetic a student meant.
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise CalculationError("only numbers can be calculated")
    text = repr(value)
    # A float prints with an exponent when it was typed with one, or is very
    # large or very small. Either way the digits typed are not the digits kept.
    if "e" in text.lower() or "inf" in text or "nan" in text:
        raise CalculationError("write the number out in full, without an exponent")
    if len(text.replace(".", "")) > MAX_DIGITS:
        raise CalculationError("a number is too long")
    return Decimal(text)


def _power(base: Decimal, exponent: Decimal) -> Decimal:
    if exponent != exponent.to_integral_value():
        raise CalculationError("a power must be a whole number; use sqrt() for a square root")
    if abs(exponent) > MAX_EXPONENT:
        raise CalculationError("the power is too large")
    if base == 0 and exponent < 0:
        raise CalculationError("division by zero")
    return base ** int(exponent)


def _sqrt(value: Decimal) -> Decimal:
    if value < 0:
        raise CalculationError("the square root of a negative number is not a real number")
    return value.sqrt()


def _round(value: Decimal, places: Decimal = Decimal(0)) -> Decimal:
    if places != places.to_integral_value() or not 0 <= places <= MAX_ROUND_PLACES:
        raise CalculationError(f"round to between 0 and {MAX_ROUND_PLACES} decimal places")
    return value.quantize(Decimal(1).scaleb(-int(places)), rounding=ROUND_HALF_UP)


# name -> (function, fewest arguments, most arguments)
_FUNCTIONS = {
    "sqrt": (_sqrt, 1, 1),
    "abs": (abs, 1, 1),
    "round": (_round, 1, 2),
    "min": (min, 1, 20),
    "max": (max, 1, 20),
}


def _evaluate(node: ast.AST) -> Decimal:
    if isinstance(node, ast.Constant):
        return _number(node)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd | ast.USub):
        operand = _evaluate(node.operand)
        return operand if isinstance(node.op, ast.UAdd) else -operand
    if isinstance(node, ast.BinOp):
        left, right = _evaluate(node.left), _evaluate(node.right)
        if isinstance(node.op, ast.Add):
            return _checked(left + right)
        if isinstance(node.op, ast.Sub):
            return _checked(left - right)
        if isinstance(node.op, ast.Mult):
            return _checked(left * right)
        if isinstance(node.op, ast.Pow):
            return _checked(_power(left, right))
        if isinstance(node.op, ast.Div | ast.FloorDiv | ast.Mod):
            if right == 0:
                raise CalculationError("division by zero")
            if isinstance(node.op, ast.Div):
                return _checked(left / right)
            # Decimal's own // and % round towards zero. These round down, as
            # whole-number division is taught and as Python does for integers.
            floor = (left / right).to_integral_value(rounding=ROUND_FLOOR)
            if isinstance(node.op, ast.FloorDiv):
                return _checked(floor)
            return _checked(left - floor * right)
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in _FUNCTIONS
        and not node.keywords
    ):
        function, fewest, most = _FUNCTIONS[node.func.id]
        if not fewest <= len(node.args) <= most:
            raise CalculationError(f"{node.func.id}() was given the wrong number of values")
        result: Decimal = function(*(_evaluate(arg) for arg in node.args))  # type: ignore[operator]
        return _checked(result)
    # Names, attributes, strings, comparisons, lambdas: none of it is arithmetic,
    # and none of it is ever run.
    raise CalculationError(
        "only numbers, + - * / // % ** and sqrt, abs, round, min, max are allowed"
    )


def shown(value: Decimal) -> str:
    """A number as a student would write it: no exponent, no trailing zeros."""
    with localcontext(Context(prec=_SHOWN_DIGITS, rounding=ROUND_HALF_UP)):
        rounded = +value
    text = format(rounded, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in {"", "-0"} else text


@dataclass(frozen=True)
class Calculation:
    expression: str  # as it was worked out, after signs and digits were normalised
    result: str


def calculate(expression: str) -> Calculation:
    """Work out an arithmetic expression. Nothing but arithmetic is ever executed.

    The text is parsed, never evaluated by Python: each part of the parsed
    expression is checked against a short list and computed here.
    """
    text = to_ascii_digits(str(expression)).translate(_SYMBOLS).strip()
    if not text:
        raise CalculationError("there is nothing to calculate")
    if len(text) > MAX_EXPRESSION_CHARS:
        raise CalculationError(f"keep the calculation under {MAX_EXPRESSION_CHARS} characters")
    try:
        tree = ast.parse(text, mode="eval")
    except (SyntaxError, ValueError, MemoryError, RecursionError) as exc:
        raise CalculationError("the calculation could not be read") from exc
    if sum(1 for _ in ast.walk(tree)) > MAX_NODES:
        raise CalculationError("the calculation is too long")
    try:
        with localcontext(Context(prec=34, traps=[InvalidOperation, DivisionByZero, Overflow])):
            value = _evaluate(tree.body)
    except CalculationError:
        raise
    except (DecimalException, ArithmeticError, RecursionError) as exc:
        raise CalculationError("the calculation could not be worked out") from exc
    return Calculation(expression=text, result=shown(value))


@dataclass(frozen=True)
class ExamScore:
    maximum: str  # every question right
    gained: str  # marks for the right answers
    deducted: str  # marks lost to wrong answers
    score: str  # gained less deducted; can be below zero
    percent: str  # score as a share of the maximum


def exam_score(
    *,
    correct: int,
    wrong: int,
    unanswered: int = 0,
    marks_per_question: Decimal | int | str,
    negative_percent: Decimal | int | str = 0,
) -> ExamScore:
    """The score of an objective paper from counts and a marking scheme.

    The scheme is the caller's: this does not know any exam's marks or its
    negative marking. Read both from the official syllabus.
    """
    counts = {"correct": correct, "wrong": wrong, "unanswered": unanswered}
    for name, count in counts.items():
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise CalculationError(f"{name} must be a whole number, zero or more")
    questions = correct + wrong + unanswered
    if questions == 0:
        raise CalculationError("there are no questions to score")
    if questions > 10_000:
        raise CalculationError("that is too many questions for one paper")
    try:
        marks = Decimal(str(marks_per_question))
        penalty = Decimal(str(negative_percent))
    except DecimalException as exc:
        raise CalculationError("marks and negative marking must be numbers") from exc
    if not marks.is_finite() or not 0 < marks <= 1000:
        raise CalculationError("marks per question must be more than 0")
    if not penalty.is_finite() or not 0 <= penalty <= 100:
        raise CalculationError("negative marking is a percentage from 0 to 100")
    maximum = marks * questions
    gained = marks * correct
    deducted = marks * wrong * penalty / 100
    score = gained - deducted
    return ExamScore(
        maximum=shown(maximum),
        gained=shown(gained),
        deducted=shown(deducted),
        score=shown(score),
        percent=shown(_round(score * 100 / maximum, Decimal(2))),
    )


@dataclass(frozen=True)
class Pace:
    seconds_per_question: str
    as_minutes: str  # the same, as minutes and seconds


def time_per_question(*, minutes: Decimal | int | str, questions: int) -> Pace:
    """How long each question may take when the paper's time is shared equally."""
    if isinstance(questions, bool) or not isinstance(questions, int) or not 0 < questions <= 10_000:
        raise CalculationError("questions must be a whole number, one or more")
    try:
        total = Decimal(str(minutes))
    except DecimalException as exc:
        raise CalculationError("minutes must be a number") from exc
    if not total.is_finite() or not 0 < total <= 1440:
        raise CalculationError("minutes must be more than 0 and no more than a day")
    seconds = total * 60 / questions
    whole = int(seconds // 60)
    rest = _round(seconds - whole * 60, Decimal(0))
    if rest == 60:
        whole, rest = whole + 1, Decimal(0)
    return Pace(
        seconds_per_question=shown(_round(seconds, Decimal(1))),
        as_minutes=f"{whole}:{int(rest):02d}",
    )
