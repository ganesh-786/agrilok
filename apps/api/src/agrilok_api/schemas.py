"""The public response shapes. apps/web/lib/api.ts mirrors these by hand; keep them in step."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

ReviewStateValue = Literal["verified", "ai_assisted_pending_review"]


class Label(BaseModel):
    code: str
    name_en: str
    name_ne: str


class LevelLabel(Label):
    post_en: str
    post_ne: str


class Review(BaseModel):
    """Exactly two states, always shown (CONTRIBUTING.md ground rule 2)."""

    state: ReviewStateValue
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    self_review: bool | None = None


class LiveStatus(BaseModel):
    configured: bool
    available: bool
    reason: Literal["ok", "not_configured", "quota", "model_missing"]
    used_today: int
    limit_today: int
    resets_at: datetime


class LibraryStats(BaseModel):
    documents: int
    syllabi_by_level: dict[str, int]
    reference_documents: int
    verified_documents: int
    provinces: list[str]
    last_fetched_on: date | None


class Meta(BaseModel):
    levels: list[LevelLabel]
    provinces: list[Label]
    service_groups: list[Label]
    library: LibraryStats
    live: LiveStatus


class DocumentSummary(BaseModel):
    id: str
    title: str
    authority: str
    doc_class: Literal["syllabus", "reference"]
    doc_type: str
    exam_level: str | None
    province: str
    service_groups: list[str]
    fetched_on: date
    resolvable_url: str
    source_url: str
    archived: bool = Field(description="The student link is an archive copy; the original is gone.")
    review: Review
    chunk_count: int
    extraction_confidence: float
    superseded: bool


class OutlineEntry(BaseModel):
    label: str
    text: str


class DocumentDetail(DocumentSummary):
    referring_page: str | None
    checksum: str
    bytes: int
    acquisition: Literal["crawled", "manual"]
    source_name: str
    extraction_method: Literal["text_layer", "ocr"]
    gibberish_lines_dropped: int
    admitted_at: datetime | None
    as_of: str | None
    outline: list[OutlineEntry]


class LevelLibrary(BaseModel):
    level: str
    syllabi: list[DocumentSummary]
    reference: list[DocumentSummary]


class SearchHit(BaseModel):
    chunk_id: str
    document_id: str
    document_title: str
    doc_class: str
    exam_level: str | None
    province: str
    section_heading: str | None
    snippet: str
    resolvable_url: str
    fetched_on: date
    review_state: ReviewStateValue


class SearchResults(BaseModel):
    level: str
    query: str
    terms: list[str]
    hits: list[SearchHit]


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    province: str | None = Field(default=None, max_length=40)
    service_group: str | None = Field(default=None, max_length=60)
    # "Not my question": skip the cache for a fresh answer. Costs a live call.
    fresh: bool = False


class Citation(BaseModel):
    n: int
    chunk_id: str
    document_id: str
    document_title: str
    authority: str | None
    doc_class: str | None
    doc_type: str | None
    exam_level: str | None
    province: str | None
    section_heading: str | None
    quotes: list[str]
    resolvable_url: str
    source_url: str | None
    fetched_on: date | None
    review_state: ReviewStateValue


class Consulted(BaseModel):
    document_id: str
    title: str | None
    province: str | None
    doc_class: str | None
    resolvable_url: str | None
    similarity: float | None
    used: bool


class CacheInfo(BaseModel):
    hit: bool
    kind: Literal["exact", "similar"] | None
    matched_question: str | None
    similarity: float | None
    served_count: int


class WebPage(BaseModel):
    """A web page found for a question. Not agrilok's content, and not reviewed."""

    title: str
    url: str
    host: str
    # What the search returned about the page, not a quotation anyone here checked.
    extract: str
    # A site under gov.np, or any other site. The two are told apart on screen.
    kind: Literal["government", "web"] = "web"
    # The provider's relevance score, 0 to 1: how well the page matches the
    # question. Not a measure of whether the page is right, and never shown as one.
    score: float | None = None
    # The same score as a word. The cuts are made in one place
    # (tools/web_search.py), so the page and any other client agree.
    match: Literal["high", "medium", "low"] | None = None


class WebResults(BaseModel):
    """Web pages shown beside a refusal (ADR-0014, ADR-0015). Never part of an answer.

    "ok" has pages. "none": the search ran and nothing it found could be
    shown. "blocked": the question is one the web is never searched for, and
    `blocked` names the kind (tools/web_guard.py). "paused": today's
    allowance is used up. "unavailable": the search failed just now. "off" is
    what the tool itself reports when no key is set; the API leaves `web` out
    in that case.
    """

    status: Literal["ok", "none", "blocked", "paused", "unavailable", "off"]
    pages: list[WebPage] = []
    provider: str | None = None
    fetched_on: date | None = None
    resumes_at: datetime | None = None
    blocked: str | None = None


class Reason(BaseModel):
    code: str
    detail: str | None = None


class AskResponse(BaseModel):
    id: str | None
    status: Literal["answered", "refused", "unavailable"]
    reason: Reason | None
    question: str
    level: str
    province: str | None
    service_group: str | None
    answer_text: str | None
    citations: list[Citation]
    consulted: list[Consulted]
    review: Review
    cache: CacheInfo
    model: str | None
    created_at: datetime
    retry_after: datetime | None = None
    # Set only beside a refusal, and only when a web search ran, was tried or
    # was stopped by the guard. An answered question never carries it.
    web: WebResults | None = None


class CommonQuestion(BaseModel):
    id: str
    question: str
    province: str | None
    served_count: int
    review: Review


class StageTiming(BaseModel):
    """How long one stage of answering took today, read back from buckets.

    A percentile is the upper edge of the bucket it falls in, so "2500" means
    2.5 seconds or less, not exactly 2.5. Null means slower than the last
    bucket (60 seconds).
    """

    count: int
    p50_ms: int | None
    p95_ms: int | None


class Status(BaseModel):
    live: LiveStatus
    # Outcomes: questions asked, cache hits, answers, refusals by reason.
    today: dict[str, int]
    cache_hit_rate_today: float | None
    # Per stage ("embed", "generate", "search" ...), and the whole question by
    # how it was served ("total_exact", "total_similar", "total_live").
    timings_today: dict[str, StageTiming]
    # Tokens as the provider reported them ("generate.prompt", "generate.output",
    # "generate.thinking", "embed.prompt"), and requests sent, retries included.
    tokens_today: dict[str, int]
    attempts_today: dict[str, int]


class BoardNotice(BaseModel):
    """One row of a commission's notice board, exactly as the commission listed it."""

    id: str
    number: int
    title: str
    url: str
    pdf_url: str | None
    published_bs_printed: str
    published_bs: str | None
    # Only where the commission gives AD (Gandaki); kept as given, not converted.
    published_ad: str | None = None
    kind: Literal["vacancy", "exam", "result", "syllabus", "general"]
    levels: list[Literal["level_4", "level_7"]]
    # Why it is shown: it names agriculture, or every technical post at the level.
    scope: Literal["agriculture", "technical"]


class NoticeBoard(BaseModel):
    province: str
    board_url: str
    fetched_at: str
    notices: list[BoardNotice]


class LevelNotices(BaseModel):
    level: Literal["level_4", "level_7"]
    boards: list[NoticeBoard]
