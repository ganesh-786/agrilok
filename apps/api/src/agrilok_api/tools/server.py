"""The MCP server: every tool the product has, in one place (ADR-0014).

A tool is a function here and nowhere else. The API reaches these over MCP
from inside its own process (agrilok_api.tools.host), and any other MCP client
reaches the same functions by starting this server over stdio
(`python -m agrilok_api.tools`).

Nothing in this file decides which tool runs for a question. That is fixed
code in agrilok_api.orchestrator, not a model's choice.

What each tool promises is kept inside the tool, because a client that is not
the API gets no orchestrator in front of it:

- `ask_sources` is the reviewed library and only that. It is pipeline.ask,
  unchanged, and it returns exactly what the API returns: an answer with its
  citations, or a refusal. A draft the support check withheld is never in it.
- `search_web` returns pages to read, never an answer. It refuses a question
  that carries personal details, and one the guard stops (tools/web_guard.py).
- The calculators do arithmetic on the caller's own figures and know no
  study fact.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from decimal import Decimal
from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from agrilok_api.schemas import AskResponse, WebPage, WebResults
from agrilok_api.tools import calculator
from agrilok_api.tools.web_search import (
    BlockedQuestionError,
    PersonalDetailsError,
    WebPages,
    WebSearch,
)
from agrilok_core.dates import nepal_date
from agrilok_core.levels import ExamLevel
from agrilok_core.pipeline import AskResult, ask
from agrilok_core.runtime import Runtime

SERVER_NAME = "agrilok"

ASK_SOURCES = "ask_sources"
SEARCH_WEB = "search_web"
CALCULATE = "calculate"
EXAM_SCORE = "exam_score"
TIME_PER_QUESTION = "time_per_question"
TOOLS = (ASK_SOURCES, SEARCH_WEB, CALCULATE, EXAM_SCORE, TIME_PER_QUESTION)

_INSTRUCTIONS = (
    "Tools of agrilok, a study aid for Nepal's Loksewa agriculture exams. "
    "ask_sources answers only from official documents a person has admitted, and refuses "
    "when they do not say. search_web lists web pages that nobody at agrilok has "
    "reviewed, government sites first: show them as pages to read, never as an "
    "answer, and never write an answer from them. Level 4 and Level 7 are different "
    "exams; never mix them."
)

# The two tools that return records return them as plain JSON objects, not as
# a declared output schema. With a schema the size of an answer's, the SDK
# checks the schema itself against the JSON Schema specification on every
# call, once in the server and once in the client. Measured on 2026-10-08,
# that added about 110 ms to an answer that otherwise takes 2 ms from the
# cache. The host validates each object against the API's own model instead
# (tools/host.py), which is stricter and costs microseconds. The calculators
# keep their declared schemas: they are a few fields and cost nothing.

_PURE = ToolAnnotations(
    readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
)
# These store what they find, spend a daily allowance and call a provider.
_SPENDS = ToolAnnotations(
    readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True
)


class Calculated(BaseModel):
    expression: str
    result: str


class Scored(BaseModel):
    maximum: str
    gained: str
    deducted: str
    score: str
    percent: str


class Paced(BaseModel):
    seconds_per_question: str
    as_minutes: str


def web_results(found: WebPages) -> WebResults:
    """A search outcome in the shape the API and the tool both return."""
    return WebResults(
        status=found.status,
        pages=[
            WebPage(
                title=p.title,
                url=p.url,
                host=p.host,
                extract=p.extract,
                kind=p.kind,
                score=p.score,
                match=p.match,
            )
            for p in found.pages
        ],
        provider=found.provider,
        fetched_on=nepal_date(found.fetched_at),
        resumes_at=found.resumes_at,
        blocked=found.blocked,
    )


def build_server(
    *,
    runtime: Runtime,
    web: WebSearch,
    render: Callable[[AskResult], AskResponse],
    codes: Mapping[str, set[str]],
) -> FastMCP:
    """The server with its tools bound to one runtime.

    `render` turns a pipeline result into the API's response. It is passed in
    because it lives with the routes, which must not be imported from here.
    `codes` are the province and service-group codes the database knows.
    """
    server = FastMCP(SERVER_NAME, instructions=_INSTRUCTIONS)

    @server.tool(
        name=ASK_SOURCES,
        title="Ask the reviewed library",
        description=(
            "Answer a Loksewa agriculture study question only from official documents "
            "that a person has admitted to the library. Returns the answer with numbered "
            "citations and each source's review state, or a refusal with its reason when "
            "the documents do not say. Never answers from general knowledge."
        ),
        annotations=_SPENDS,
    )
    async def ask_sources(
        question: Annotated[str, Field(min_length=3, max_length=1000)],
        level: Literal["level_4", "level_7"],
        province: str | None = None,
        service_group: str | None = None,
        fresh: bool = False,
    ) -> dict[str, Any]:
        if province is not None and province not in codes["provinces"]:
            raise ValueError(f"unknown province {province!r}")
        if service_group is not None and service_group not in codes["service_groups"]:
            raise ValueError(f"unknown service group {service_group!r}")
        result = await ask(
            runtime,
            question=question,
            level=ExamLevel(level),
            province=province,
            service_group=service_group,
            use_cache=not fresh,
        )
        return render(result).model_dump(mode="json")

    @server.tool(
        name=SEARCH_WEB,
        title="Search the web",
        description=(
            "Find web pages for a question, with Nepal's government sites (gov.np) "
            "preferred. Returns pages to read, each with its address, whether it is a "
            "government site, the extract the search returned and a relevance score "
            "from 0 to 1 (how well the page matches the question, not whether it is "
            "right). Nobody at agrilok has reviewed them: they are not an answer and "
            "must not be presented as one. Refuses a question that contains a phone "
            "number or email, and one that asks for explicit, violent or illegal "
            "material or for a way to cheat in an exam. Without a search key, or "
            "when the day's searches are used up, it returns Wikipedia pages about "
            "things the question names, with no score."
        ),
        annotations=_SPENDS,
    )
    async def search_web(
        question: Annotated[str, Field(min_length=3, max_length=1000)],
    ) -> dict[str, Any]:
        try:
            return web_results(await web.search(question)).model_dump(mode="json")
        except BlockedQuestionError as exc:
            # A result, not an error: the caller is told plainly that nothing
            # was searched and why, and has nothing to retry.
            stopped = WebResults(status="blocked", blocked=exc.category)
            return stopped.model_dump(mode="json")
        except PersonalDetailsError as exc:
            raise ValueError(str(exc)) from exc

    @server.tool(
        name=CALCULATE,
        title="Calculate",
        description=(
            "Work out an arithmetic expression exactly: + - * / // % **, brackets, and "
            "sqrt, abs, round, min, max. Devanagari digits are read. Arithmetic only: it "
            "knows no formula, unit or conversion factor."
        ),
        annotations=_PURE,
    )
    def calculate(expression: Annotated[str, Field(max_length=400)]) -> Calculated:
        done = calculator.calculate(expression)
        return Calculated(expression=done.expression, result=done.result)

    @server.tool(
        name=EXAM_SCORE,
        title="Score an objective paper",
        description=(
            "The score of a multiple-choice paper from the number of right, wrong and "
            "unanswered questions, the marks per question and the negative marking as a "
            "percentage of a question's marks. It does not know any exam's marking "
            "scheme: read both figures from the official syllabus."
        ),
        annotations=_PURE,
    )
    def exam_score(
        correct: Annotated[int, Field(ge=0)],
        wrong: Annotated[int, Field(ge=0)],
        marks_per_question: Annotated[Decimal, Field(gt=0)],
        negative_percent: Annotated[Decimal, Field(ge=0, le=100)] = Decimal(0),
        unanswered: Annotated[int, Field(ge=0)] = 0,
    ) -> Scored:
        score = calculator.exam_score(
            correct=correct,
            wrong=wrong,
            unanswered=unanswered,
            marks_per_question=marks_per_question,
            negative_percent=negative_percent,
        )
        return Scored(
            maximum=score.maximum,
            gained=score.gained,
            deducted=score.deducted,
            score=score.score,
            percent=score.percent,
        )

    @server.tool(
        name=TIME_PER_QUESTION,
        title="Time per question",
        description=(
            "How long each question may take when a paper's time is shared equally "
            "among its questions."
        ),
        annotations=_PURE,
    )
    def time_per_question(
        minutes: Annotated[Decimal, Field(gt=0)],
        questions: Annotated[int, Field(gt=0)],
    ) -> Paced:
        pace = calculator.time_per_question(minutes=minutes, questions=questions)
        return Paced(seconds_per_question=pace.seconds_per_question, as_minutes=pace.as_minutes)

    return server
