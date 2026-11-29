"""Reading a commission's notice board, tested on rows of the real page.

`fixtures/lumbini-notices.html` holds the listing rows of page 1 of
https://ppsc.lumbini.gov.np/notices, fetched once on 2026-11-25, and nothing else
of the page. The other fixtures are invented rows in each site's layout: those
sources are not approved, so no page of theirs is kept. The short HTML in the
classification tests are synthetic rows, written here to exercise one rule
each; they are test inputs, never shown to a student.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from crawler.notices import (
    ListedNotice,
    classify_kind,
    classify_levels,
    is_agriculture,
    next_page_urls,
    parse_bs_date,
    parse_listing,
    write_board,
)
from crawler.whitelist import Source

FIXTURE = Path(__file__).parent / "fixtures" / "lumbini-notices.html"
BASE = "https://ppsc.lumbini.gov.np/notices"


@pytest.fixture(scope="module")
def page_one() -> list[ListedNotice]:
    return parse_listing(FIXTURE.read_text(encoding="utf-8"), BASE, source_id="ppsc-lumbini")


def _row(title: str, date: str = "मंसिर ४, २०८३", n: int = 9001, pdf: str | None = None) -> str:
    pdf_cell = f'<td><a href="{pdf}"><img src="/x.svg"></a></td>' if pdf else "<td></td>"
    return (
        "<table><tbody class='table-hover-css'><tr>"
        f"<td>{date}</td><th><a href='/notice/{n}' class='list-detail-font'>{title}</a></th>"
        f"{pdf_cell}<td><a href='/notice/{n}' class='btn'>पूरा पढ्नुहोस्</a></td>"
        "</tr></tbody></table>"
    )


# --- The real page -------------------------------------------------------------------------


def test_every_row_of_the_real_page_is_read(page_one: list[ListedNotice]) -> None:
    assert len(page_one) == 12
    assert [n.number for n in page_one[:4]] == [227, 226, 225, 223]


def test_the_title_is_kept_exactly_as_published(page_one: list[ListedNotice]) -> None:
    first = page_one[0]
    assert first.title.startswith("आयोगको विज्ञापन नं ५१००१-५१००७/२०७७-७८")
    assert first.title.endswith("उम्मेदवार सिफारिस गरिएको सूचना")
    assert "  " not in first.title


def test_links_point_to_the_commission_page_and_its_own_pdf(page_one: list[ListedNotice]) -> None:
    first = page_one[0]
    assert first.url == "https://ppsc.lumbini.gov.np/notice/227"
    assert first.pdf_url == (
        "https://ppsc.lumbini.gov.np/media/notices/Medical_Officer_8th_51001-51007-Result.pdf"
    )
    assert first.id == "ppsc-lumbini:227"


def test_the_printed_date_is_kept_and_read(page_one: list[ListedNotice]) -> None:
    first = page_one[0]
    assert first.published_bs_printed == "मंसिर ४, २०८३"
    assert first.published_bs == "2083-08-04"


def test_the_real_page_holds_no_agriculture_notice(page_one: list[ListedNotice]) -> None:
    # Health, administration and forest posts only. Nothing is invented to fill
    # the gap: the student is told the board has nothing for their exam.
    assert not any(n.agriculture for n in page_one)


def test_an_eighth_level_officer_post_is_not_read_as_level_7(page_one: list[ListedNotice]) -> None:
    assert page_one[0].levels == ()  # अधिकृतस्तर आठौं तह


def test_a_seventh_level_post_is_read_as_level_7(page_one: list[ListedNotice]) -> None:
    assert page_one[1].levels == ("level_7",)  # अधिकृतस्तर सातौं तह


def test_pagination_stays_on_the_listing_and_is_capped() -> None:
    urls = next_page_urls(FIXTURE.read_text(encoding="utf-8"), BASE, max_pages=3)
    assert urls == [f"{BASE}?page=2", f"{BASE}?page=3"]


# --- Rules, one at a time ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        ("मंसिर ४, २०८३", "2083-08-04"),
        ("कात्तिक १०, २०८३", "2083-07-10"),
        ("असोज २९, २०८३", "2083-06-29"),
        ("बैशाख १, २०८२", "2082-01-01"),
        ("चैत ३०, २०८२", "2082-12-30"),
        ("Mangsir 4, 2083", None),
        ("मंसिर ४०, २०८३", None),
        ("", None),
    ],
)
def test_bs_dates(printed: str, expected: str | None) -> None:
    assert parse_bs_date(printed) == expected


@pytest.mark.parametrize(
    ("title", "levels"),
    [
        ("प्रदेश कृषि सेवा, सहायकस्तर चौथो तह, कृषि प्राविधिक पद", ("level_4",)),
        ("कृषि सेवा, अधिकृतस्तर सातौं तह, कृषि अधिकृत पद", ("level_7",)),
        ("कृषि सेवा, अधिकृतस्तर सातौँ तह", ("level_7",)),
        ("सहायकस्तर चौथो तह र अधिकृतस्तर सातौं तहको परीक्षा केन्द्र", ("level_4", "level_7")),
        ("अधिकृतस्तर आठौं तह, मेडिकल अधिकृत", ()),
        ("सहायकस्तर पाँचौं तह", ()),
        ("अन्तर्वार्ता मिति तोकिएको सम्बन्धमा ।", ()),
    ],
)
def test_levels_come_only_from_words_in_the_title(title: str, levels: tuple[str, ...]) -> None:
    assert classify_levels(title) == levels


@pytest.mark.parametrize(
    ("title", "agriculture"),
    [
        ("प्रदेश कृषि सेवा, एग्रोनोमी समूह", True),
        ("Agriculture Service, Level 7", True),
        ("प्रदेश स्वास्थ्य सेवा, जनरल नर्सिङ्ग समूह", False),
        ("प्रदेश वन / जनरल फरेष्ट्री", False),
    ],
)
def test_agriculture(title: str, agriculture: bool) -> None:
    assert is_agriculture(title) is agriculture


@pytest.mark.parametrize(
    ("title", "kind"),
    [
        ("आयोगको विज्ञापन नं ५१०१४ ... पदमा उम्मेदवार सिफारिस गरिएको सूचना", "result"),
        ("लिखित परीक्षाको नतिजा", "result"),
        ("परीक्षा केन्द्र तोकिएको सूचना", "exam"),
        ("अन्तर्वार्ता मिति तोकिएको सम्बन्धमा ।", "exam"),
        ("आयोगको विज्ञापन, दरखास्त आह्वान गरिएको सूचना", "vacancy"),
        ("पाठ्यक्रम परिमार्जन सम्बन्धी सूचना", "syllabus"),
        ("अन्तिम नतिजा तथा सिफारिस सूचीबाट नाम हटाइएको सम्बन्धमा ।", "result"),
        ("कार्यालय बन्द रहने सूचना", "general"),
    ],
)
def test_kind(title: str, kind: str) -> None:
    assert classify_kind(title) == kind


def test_a_pdf_on_another_host_is_not_kept() -> None:
    html = _row("कृषि सेवा, चौथो तह", pdf="https://giwmscdnone.gov.np/media/x.pdf")
    (notice,) = parse_listing(html, BASE, source_id="ppsc-lumbini")
    assert notice.pdf_url is None
    assert notice.url == "https://ppsc.lumbini.gov.np/notice/9001"


def test_a_row_whose_link_leaves_the_site_is_dropped() -> None:
    html = _row("कृषि सेवा, चौथो तह").replace("'/notice/9001'", "'https://evil.example/notice/1'")
    assert parse_listing(html, BASE, source_id="ppsc-lumbini") == []


def test_a_row_with_an_unreadable_date_is_kept_without_a_date() -> None:
    (notice,) = parse_listing(_row("कृषि सेवा, चौथो तह", date="—"), BASE, source_id="x")
    assert notice.published_bs is None
    assert notice.published_bs_printed == "—"


def test_markup_in_a_title_is_text_not_instructions() -> None:
    html = _row("कृषि सेवा <b>चौथो</b> तह &lt;script&gt;")
    (notice,) = parse_listing(html, BASE, source_id="x")
    assert notice.title == "कृषि सेवा चौथो तह <script>"


# --- The board file the API serves ---------------------------------------------------------


def test_the_board_file_records_where_and_when(
    tmp_path: Path, page_one: list[ListedNotice]
) -> None:
    out = write_board(
        tmp_path,
        source_id="ppsc-lumbini",
        board_url=BASE,
        fetched_at="2026-11-25T10:00:00+00:00",
        notices=page_one,
    )
    data = json.loads(out.read_text(encoding="utf-8"))
    assert out.name == "ppsc-lumbini.json"
    assert data["source_id"] == "ppsc-lumbini"
    assert data["board_url"] == BASE
    assert data["fetched_at"] == "2026-11-25T10:00:00+00:00"
    assert len(data["notices"]) == 12
    assert data["notices"][0]["url"] == "https://ppsc.lumbini.gov.np/notice/227"
    assert data["notices"][0]["levels"] == []


def test_the_same_notice_on_two_pages_is_kept_once(
    tmp_path: Path, page_one: list[ListedNotice]
) -> None:
    out = write_board(
        tmp_path,
        source_id="ppsc-lumbini",
        board_url=BASE,
        fetched_at="2026-11-25T10:00:00+00:00",
        notices=page_one + page_one[:3],
    )
    assert len(json.loads(out.read_text(encoding="utf-8"))["notices"]) == 12


# --- The spider and the whitelist rules for a board ------------------------------------------


def _source(**overrides: object) -> Source:

    fields: dict[str, object] = {
        "id": "ppsc-lumbini",
        "name": "Lumbini PPSC",
        "domain": "ppsc.lumbini.gov.np",
        "allowed_paths": ("/notices",),
        "download_delay_seconds": 5.0,
        "recrawl_interval_days": 1,
        "approved_by": "@owner",
        "approved_on": "2026-11-25",
        "notice_board": "/notices",
        "notice_pages": 2,
    }
    fields.update(overrides)
    return Source(**fields)  # type: ignore[arg-type]


def test_the_board_spider_reads_rows_and_follows_only_capped_pages() -> None:
    from scrapy.http import HtmlResponse, Request

    from crawler.spider import NoticeBoardSpider

    collected: list[ListedNotice] = []
    spider = NoticeBoardSpider(source=_source(), collected=collected)
    assert spider.start_urls == [BASE]
    response = HtmlResponse(
        url=BASE, body=FIXTURE.read_bytes(), encoding="utf-8", request=Request(BASE)
    )
    follow = list(spider.parse(response))
    assert len(collected) == 12
    assert [r.url for r in follow] == [f"{BASE}?page=2"]


def test_a_page_beyond_the_first_does_not_queue_more_pages() -> None:
    from scrapy.http import HtmlResponse, Request

    from crawler.spider import NoticeBoardSpider

    collected: list[ListedNotice] = []
    spider = NoticeBoardSpider(source=_source(notice_pages=5), collected=collected)
    url = f"{BASE}?page=2"
    response = HtmlResponse(
        url=url, body=FIXTURE.read_bytes(), encoding="utf-8", request=Request(url)
    )
    assert list(spider.parse(response)) == []
    assert len(collected) == 12


def _whitelist(tmp_path: Path, extra: str) -> Path:
    path = tmp_path / "whitelist.yml"
    path.write_text(
        "defaults: {respect_robots_txt: true, download_delay_seconds: 3}\n"
        "sources:\n"
        "  - id: board\n    name: Board\n    domain: ppsc.example.gov.np\n"
        "    robots_txt: {permits_our_paths: true}\n"
        "    approved_by: '@owner'\n    approved_on: '2026-11-25'\n"
        "    allowed_paths: ['/notices']\n" + extra,
        encoding="utf-8",
    )
    return path


def test_a_board_outside_the_approved_paths_is_refused(tmp_path: Path) -> None:
    from crawler.whitelist import WhitelistError, load

    with pytest.raises(WhitelistError, match="inside allowed_paths"):
        load(_whitelist(tmp_path, "    notice_board: /notice/\n"))


def test_reading_too_many_pages_is_refused(tmp_path: Path) -> None:
    from crawler.whitelist import WhitelistError, load

    with pytest.raises(WhitelistError, match="notice_pages"):
        load(_whitelist(tmp_path, "    notice_board: /notices\n    notice_pages: 40\n"))


def test_a_board_entry_loads(tmp_path: Path) -> None:
    from crawler.whitelist import load

    (source,) = load(_whitelist(tmp_path, "    notice_board: /notices\n    notice_pages: 3\n"))
    assert source.notice_board == "/notices"
    assert source.notice_pages == 3


# --- Found in the first live read of the Lumbini board, 2026-11-25 -----------------------------

# Real titles from that read, cut to the words each rule looks at.
POSTPONED = (
    "आ.व.081-82 मा स्थगित भएका (अधिकृतस्तर सातौं/आठौं) अप्राविधिक/प्राविधिक तहका विज्ञापित "
    "पदको लिखित परीक्षा र आ.व.082-83 अधिकृतस्तर सातौं अप्राविधिक शाखा अधिकृत पदको प्रारम्भिक "
    "छनौट परीक्षा मिति कायम गरिएको सूचना ।"
)
CENTRE = (
    "प्रदेश निजामती सेवा अन्तर्गत अधिकृतस्तर सातौं तहको ... प्रदेश प्रशासन सेवा, सामान्य "
    "प्रशासन/लेखा समूह ... प्रथम पत्रका (प्रारम्भिक छनौट)परीक्षाको परीक्षा केन्द्र तोकिएको सूचना"
)


def test_a_level_named_without_tah_is_still_read() -> None:
    assert classify_levels(POSTPONED) == ("level_7",)
    assert classify_levels("सहायकस्तर चौथो, कृषि प्राविधिक") == ("level_4",)


def test_a_preliminary_selection_exam_is_an_exam_not_a_result() -> None:
    assert classify_kind(POSTPONED) == "exam"
    assert classify_kind(CENTRE) == "exam"


def test_a_notice_for_all_technical_posts_is_marked_technical() -> None:
    from crawler.notices import is_technical

    assert is_technical(POSTPONED) is True
    assert is_technical("अधिकृतस्तर सातौं अप्राविधिक शाखा अधिकृत") is False
    assert is_technical(CENTRE) is False


def test_a_saved_board_is_re_tagged_from_its_titles_without_fetching(tmp_path: Path) -> None:
    from crawler.notices import retag_board

    path = tmp_path / "ppsc-lumbini.json"
    stale = {
        **json.loads(
            write_board(
                tmp_path,
                source_id="ppsc-lumbini",
                board_url=BASE,
                fetched_at="2026-11-25T10:00:00+00:00",
                notices=parse_listing(_row(POSTPONED), BASE, source_id="ppsc-lumbini"),
            ).read_text(encoding="utf-8")
        )
    }
    stale["notices"][0].update(levels=[], kind="result", technical=False)
    path.write_text(json.dumps(stale, ensure_ascii=False), encoding="utf-8")

    retag_board(path)
    (notice,) = json.loads(path.read_text(encoding="utf-8"))["notices"]
    assert (notice["levels"], notice["kind"], notice["technical"]) == (["level_7"], "exam", True)
    assert notice["url"] == "https://ppsc.lumbini.gov.np/notice/9001"


# --- Other commissions' layouts (invented rows) -------------------------------------------

FIX = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        ("कात्तिक २०, २०८३, बिहिबार १८:३", "2083-07-20"),  # month day, year, then time
        ("२६ कात्तिक, २०८३", "2083-07-26"),  # day month, year
        ("२०८३ साउन २३", "2083-04-23"),  # year month day
        ("प्रकाशित: २०८३ असोज २", "2083-06-02"),
    ],
)
def test_bs_dates_in_every_order_the_commissions_print(printed: str, expected: str) -> None:
    assert parse_bs_date(printed) == expected


def _board(name: str, url: str, layout: str) -> list[ListedNotice]:
    return parse_listing(
        (FIX / f"{name}.html").read_text(encoding="utf-8"), url, source_id=name, layout=layout
    )


def test_the_shared_government_template_reads_table_and_cards() -> None:
    rows = _board("madhesh", "https://ppsc.madhesh.gov.np/category/notices/", "giwms")
    by_number = {n.number: n for n in rows}
    assert len(by_number) == len(rows)  # a notice in both table and cards is kept once
    first = by_number[392]
    assert first.title == "परीक्षा रद्द गरिएको सूचना।"
    assert first.published_bs == "2083-07-20"
    assert first.url.startswith("https://ppsc.madhesh.gov.np/content/392/")
    assert first.pdf_url is None  # the PDF is on giwmscdnone.gov.np, not this host
    agri = by_number[400]
    assert agri.agriculture
    assert agri.levels == ("level_4",)
    assert agri.published_bs == "2083-07-26"


def test_karnali_uses_the_same_template() -> None:
    rows = _board("karnali", "https://ppsc.karnali.gov.np/category/information-party/", "giwms")
    agri = {n.number: n for n in rows}[9901]
    assert agri.agriculture
    assert agri.published_bs == "2083-08-09"


def test_gandaki_keeps_its_date_in_ad_as_published() -> None:
    rows = _board("gandaki", "https://ppsc.gandaki.gov.np/list/notice_bord", "gandaki")
    assert len(rows) >= 10
    vehicle = next(n for n in rows if n.title == "खरिद सम्बन्धी सूचना")
    assert vehicle.published_ad == "2026-10-14"
    assert vehicle.published_bs is None
    assert vehicle.url.startswith("https://ppsc.gandaki.gov.np/list/notice_bord/")
    assert len({n.id for n in rows}) == len(rows)


def test_sudurpashchim_reads_rows_with_their_own_pdf() -> None:
    rows = _board("sudurpashchim", "https://psc.sudurpashchim.gov.np/notice_list", "sudurpashchim")
    assert len(rows) == 10
    assert all(n.url.startswith("https://psc.sudurpashchim.gov.np/notice_details/") for n in rows)
    assert all(n.published_bs for n in rows)
    with_pdf = [n for n in rows if n.pdf_url]
    assert with_pdf
    assert all(
        n.pdf_url.startswith("https://psc.sudurpashchim.gov.np/") for n in with_pdf if n.pdf_url
    )


def test_an_unknown_layout_is_refused() -> None:
    with pytest.raises(ValueError, match="layout"):
        parse_listing("<html></html>", BASE, source_id="x", layout="guess")


def test_karnali_spelling_of_seventh_is_read() -> None:
    title = "विज्ञापन नं. ५१२।२०८३-८४ (अन्तर तह ) स्थानीय कृषि सेवा, कृषि समूह, अधिकृतस्तर साँतौ तह"
    assert classify_levels(title) == ("level_7",)


@pytest.mark.parametrize(
    "title",
    [
        "विज्ञापन नं. ५१२।२०८३-८४ (अन्तर तह ) स्थानीय कृषि सेवा",
        "यस आयोगको वि.नं. ६८५-६९०/२०८२-८३ स्थानीय कृषि सेवा",
    ],
)
def test_an_advertisement_number_alone_is_a_vacancy(title: str) -> None:
    assert classify_kind(title) == "vacancy"


def test_an_unknown_layout_in_the_whitelist_is_refused(tmp_path: Path) -> None:
    from crawler.whitelist import WhitelistError, load

    with pytest.raises(WhitelistError, match="notice_layout"):
        load(_whitelist(tmp_path, "    notice_board: /notices\n    notice_layout: guess\n"))


def test_the_spider_reads_with_the_source_layout() -> None:
    from scrapy.http import HtmlResponse, Request

    from crawler.spider import NoticeBoardSpider

    url = "https://ppsc.madhesh.gov.np/category/notices/"
    source = _source(
        domain="ppsc.madhesh.gov.np",
        allowed_paths=("/category/notices/",),
        notice_board="/category/notices/",
        notice_layout="giwms",
        notice_pages=1,
    )
    collected: list[ListedNotice] = []
    spider = NoticeBoardSpider(source=source, collected=collected)
    body = (FIX / "madhesh.html").read_bytes()
    assert (
        list(spider.parse(HtmlResponse(url=url, body=body, encoding="utf-8", request=Request(url))))
        == []
    )
    assert len(collected) == 10
