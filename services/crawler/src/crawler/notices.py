"""Read a commission's notice board into a list a student can be pointed at.

Only the listing is read: the title as published, the date as printed, and the
links to the commission's own notice page and PDF. Nothing is summarised or
rewritten, so the board file holds no claim the commission did not make, and a
student who taps a notice lands on the commission's page (NOTICE: link back,
never republish).

Level and agriculture tags come from words in the title and nothing else. A
title that does not name a level gets no level, so it is never shown to a
Level 4 or Level 7 student as theirs: guessing would let the exams mix.

Dates stay in Bikram Sambat. Converting to AD needs a published calendar table
for every month length, and a wrong table would move a deadline; the printed
date is what the student will check against anyway.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import parse_qsl, urljoin, urlsplit

from parsel import Selector, SelectorList

_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

# Spellings seen on commission sites, standard and colloquial.
_BS_MONTHS: dict[str, int] = {
    "बैशाख": 1, "वैशाख": 1,
    "जेठ": 2, "जेष्ठ": 2, "ज्येष्ठ": 2,
    "असार": 3, "आषाढ": 3, "असाढ": 3,
    "साउन": 4, "श्रावण": 4,
    "भदौ": 5, "भाद्र": 5,
    "असोज": 6, "आश्विन": 6,
    "कात्तिक": 7, "कार्तिक": 7,
    "मंसिर": 8, "मङ्सिर": 8, "मार्ग": 8,
    "पुस": 9, "पौष": 9, "पुष": 9,
    "माघ": 10,
    "फागुन": 11, "फाल्गुन": 11,
    "चैत": 12, "चैत्र": 12,
}  # fmt: skip

_TOKENS = re.compile(r"[^\s,:।]+")
_ONE_OR_TWO_DIGITS = re.compile(r"^[०-९0-9]{1,2}$")
_FOUR_DIGITS = re.compile(r"^[०-९0-9]{4}$")
_AD_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Ordinals, so "आठौं तह" (eighth) can never be read as a level we serve.
# "सहायकस्तर चौथो" and "अधिकृतस्तर सातौं" name a level without "तह" after it.
_LEVEL_4 = re.compile(r"चौथो\s*तह|स्तर\s*चौथो|level\s*4\b|4th\s*level", re.IGNORECASE)
# Seventh is also spelled "साँतौ" (Karnali), with or without the final nasal.
_SEVENTH = r"सा[ँं]?तौ[ंँ]?"
_LEVEL_7 = re.compile(rf"{_SEVENTH}\s*तह|स्तर\s*{_SEVENTH}|level\s*7\b|7th\s*level", re.IGNORECASE)

# Technical posts in general ("प्राविधिक"), which include agriculture; not the
# non-technical "अप्राविधिक". A notice for all technical posts at a level, such
# as a change of exam dates, matters to an agriculture candidate at that level.
_TECHNICAL = re.compile(r"(?<!अ)प्राविधिक")

_AGRICULTURE = re.compile(r"कृषि|agricultur|agri\b|बागवानी|horticultur|बाली\s*संरक्षण", re.I)

# Checked in this order: a vacancy number appears in result titles too, so
# "recommended" has to win over "advertisement".
_KINDS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("syllabus", re.compile(r"पाठ्यक्रम|syllabus|curriculum", re.I)),
    # Not "छनौट" (selection): "प्रारम्भिक छनौट परीक्षा" is a preliminary exam.
    ("result", re.compile(r"नतिजा|सिफारिस|result", re.I)),
    ("exam", re.compile(r"परीक्षा|परिक्षा|अन्तर्वार्ता|exam|interview", re.I)),
    # An advertisement number on its own ("वि.नं.", "विज्ञापन नं.") announces posts.
    ("vacancy", re.compile(r"दरखास्त|आह्वान|वि\.\s*नं|विज्ञापन\s*नं|vacanc", re.I)),
)


@dataclass(frozen=True)
class ListedNotice:
    id: str
    number: int
    title: str
    url: str
    pdf_url: str | None
    published_bs_printed: str
    published_bs: str | None
    levels: tuple[str, ...]
    agriculture: bool
    technical: bool
    kind: str
    # Only where the commission gives the date in AD and draws BS in the
    # browser (Gandaki). Kept as given, never converted.
    published_ad: str | None = None


def parse_bs_date(printed: str) -> str | None:
    """A printed Bikram Sambat date as "YYYY-MM-DD", still BS. None if unreadable.

    Commissions print the parts in different orders: "मंसिर ४, २०८३",
    "२६ कात्तिक, २०८३", "२०८३ साउन २३", sometimes followed by a weekday and a
    time. The day is the one- or two-digit number right after the month name,
    or right before it; a time's digits further along are never read as a day.
    """
    tokens = _TOKENS.findall(printed)
    at = next((i for i, token in enumerate(tokens) if token in _BS_MONTHS), None)
    year_token = next((t for t in tokens if _FOUR_DIGITS.match(t)), None)
    if at is None or year_token is None:
        return None
    neighbours = [tokens[at + 1] if at + 1 < len(tokens) else "", tokens[at - 1] if at else ""]
    day_token = next((t for t in neighbours if _ONE_OR_TWO_DIGITS.match(t)), None)
    if day_token is None:
        return None
    day = int(day_token.translate(_DIGITS))
    year = int(year_token.translate(_DIGITS))
    # BS months run 29 to 32 days; anything else is a misread, not a date.
    if not 1 <= day <= 32:
        return None
    return f"{year:04d}-{_BS_MONTHS[tokens[at]]:02d}-{day:02d}"


def classify_levels(title: str) -> tuple[str, ...]:
    levels = []
    if _LEVEL_4.search(title):
        levels.append("level_4")
    if _LEVEL_7.search(title):
        levels.append("level_7")
    return tuple(levels)


def is_agriculture(title: str) -> bool:
    return bool(_AGRICULTURE.search(title))


def is_technical(title: str) -> bool:
    return bool(_TECHNICAL.search(title))


def classify_kind(title: str) -> str:
    for kind, pattern in _KINDS:
        if pattern.search(title):
            return kind
    return "general"


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def _text(selector: Selector | SelectorList[Selector]) -> str:
    return " ".join(" ".join(selector.css("::text").getall()).split())


@dataclass(frozen=True)
class _Row:
    """One listing entry as found on the page, before any of it is trusted."""

    href: str
    title: str
    printed: str = ""
    published_ad: str | None = None
    pdf_hrefs: tuple[str, ...] = ()


def _rows_lumbini(doc: Selector) -> list[_Row]:
    rows = []
    for row in doc.css("tbody tr"):
        link = row.css("a.list-detail-font")
        if link and link.attrib.get("href"):
            cells = row.css("td")
            rows.append(
                _Row(
                    href=link.attrib["href"],
                    title=_text(link),
                    printed=_text(cells[0]) if cells else "",
                    pdf_hrefs=tuple(row.css("a::attr(href)").getall()),
                )
            )
    return rows


def _rows_giwms(doc: Selector) -> list[_Row]:
    # The shared government site template: the category's own table, and the
    # "important notices" cards, where vacancies are often listed.
    rows = []
    for row in doc.css("tbody tr"):
        link = row.css("a.info__link")
        cells = row.css("td")
        if link and link.attrib.get("href") and len(cells) >= 3:
            title = link.attrib.get("data-title") or _text(cells[1])
            rows.append(
                _Row(
                    href=link.attrib["href"],
                    title=" ".join(title.split()),
                    printed=_text(cells[2]),
                    pdf_hrefs=tuple(row.css("a::attr(href)").getall()),
                )
            )
    for card in doc.css(".card__details"):
        link = card.css("h3 a")
        if link and link.attrib.get("href"):
            rows.append(
                _Row(
                    href=link.attrib["href"],
                    title=_text(link),
                    printed=_text(card.css(".post__date")),
                )
            )
    return rows


def _rows_gandaki(doc: Selector) -> list[_Row]:
    rows = []
    for item in doc.css("li.tap-box-list"):
        link = next((a for a in item.css("a") if a.css("p")), None)
        if link is None or not link.attrib.get("href"):
            continue
        ad = link.css("span.nepaliDate::attr(englishdate)").get() or ""
        rows.append(
            _Row(
                href=link.attrib["href"],
                title=_text(link.css("p")[0]),
                published_ad=ad if _AD_DATE.match(ad) else None,
            )
        )
    return rows


def _rows_sudurpashchim(doc: Selector) -> list[_Row]:
    rows = []
    for row in doc.css("tbody tr"):
        link = row.css("a.n-tlink")
        if link and link.attrib.get("href"):
            rows.append(
                _Row(
                    href=link.attrib["href"],
                    title=_text(link),
                    printed=_text(row.css("span.n-date")),
                    pdf_hrefs=tuple(row.css("a.n-abt-pdf::attr(href)").getall()),
                )
            )
    return rows


LAYOUTS = {
    "lumbini": _rows_lumbini,
    "giwms": _rows_giwms,
    "gandaki": _rows_gandaki,
    "sudurpashchim": _rows_sudurpashchim,
}


def parse_listing(
    html: str, page_url: str, *, source_id: str, layout: str = "lumbini"
) -> list[ListedNotice]:
    if layout not in LAYOUTS:
        raise ValueError(f"unknown notice layout {layout!r}")
    host = _host(page_url)
    notices: dict[str, ListedNotice] = {}
    for row in LAYOUTS[layout](Selector(text=html)):
        url = urljoin(page_url, row.href.strip())
        path = urlsplit(url).path
        if _host(url) != host or not url.startswith("https://") or path.rstrip("/") == "":
            continue
        # A numbered page (/notice/227, /content/400/slug) is identified by its
        # number; otherwise by the last part of its address.
        number_match = re.search(r"/(?:notice|content)/(\d+)(?:/|$)", path)
        number = int(number_match.group(1)) if number_match else 0
        key = str(number) if number_match else path.rstrip("/").rsplit("/", 1)[-1]
        pdf_url = None
        for candidate in row.pdf_hrefs:
            absolute = urljoin(page_url, candidate.strip())
            # A PDF on another host is a host this entry never approved.
            if urlsplit(absolute).path.lower().endswith(".pdf") and _host(absolute) == host:
                pdf_url = absolute
                break
        if not row.title:
            continue
        notices.setdefault(
            key,
            ListedNotice(
                id=f"{source_id}:{key}",
                number=number,
                title=row.title,
                url=url,
                pdf_url=pdf_url,
                published_bs_printed=row.printed,
                published_bs=parse_bs_date(row.printed),
                levels=classify_levels(row.title),
                agriculture=is_agriculture(row.title),
                technical=is_technical(row.title),
                kind=classify_kind(row.title),
                published_ad=row.published_ad,
            ),
        )
    return list(notices.values())


def next_page_urls(html: str, page_url: str, *, max_pages: int) -> list[str]:
    """Further pages of the same listing, page 2 to max_pages, in order."""
    base = page_url.split("?", 1)[0]
    pages = set()
    for href in Selector(text=html).css("a.page-link::attr(href)").getall():
        absolute = urljoin(page_url, href.strip())
        if absolute.split("?", 1)[0] != base:
            continue
        page = dict(parse_qsl(urlsplit(absolute).query)).get("page", "")
        if page.isdigit() and 2 <= int(page) <= max_pages:
            pages.add(int(page))
    return [f"{base}?page={p}" for p in sorted(pages)]


def write_board(
    out_dir: Path,
    *,
    source_id: str,
    board_url: str,
    fetched_at: str,
    notices: list[ListedNotice],
) -> Path:
    seen: dict[str, ListedNotice] = {}
    for notice in notices:
        seen.setdefault(notice.id, notice)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{source_id}.json"
    payload = {
        "source_id": source_id,
        "board_url": board_url,
        "fetched_at": fetched_at,
        "notices": [{**asdict(n), "levels": list(n.levels)} for n in seen.values()],
    }
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out


def retag_board(path: Path) -> None:
    """Recompute a saved board's tags from its titles, with no request.

    For when the tagging rules change: the titles and links are what the
    commission published and stay exactly as they were.

        uv run python -m crawler.notices data/derived/notices/ppsc-lumbini.json
    """
    data = json.loads(path.read_text(encoding="utf-8"))
    for notice in data.get("notices") or []:
        title = str(notice.get("title") or "")
        notice.update(
            levels=list(classify_levels(title)),
            agriculture=is_agriculture(title),
            technical=is_technical(title),
            kind=classify_kind(title),
        )
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    import sys

    for argument in sys.argv[1:]:
        retag_board(Path(argument))
        print(f"re-tagged {argument}")
