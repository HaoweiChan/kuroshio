"""`kuroshio site` — the four page types, the one stylesheet, and the label table.

Also the fixture hygiene check (TASK-13 AC #4): nothing under tests/fixtures/ may carry a
real NAV, a real broker's symbol list, or an absolute path.
"""

from __future__ import annotations

import dataclasses
import json
import re
import tomllib
from pathlib import Path

import pytest

from kuroshio.core import book as bk
from kuroshio.core.ips import parse_ips
from kuroshio.site import render
from kuroshio.site.labels import LABELS, labels

ROOT = Path(__file__).parent.parent
FIX = ROOT / "tests" / "fixtures"
SYNTHETIC = {"AAA", "BBB", "CCC", "DDD", "EEE", "FFF", "GGG", "HHH", "III", "QQQ", "ZZZ"}
# words that are legitimately upper-case in a fixture and are not ticker symbols
FIXTURE_WORDS = {"NAV", "PM", "EQUITY", "ETF", "R", "US"}


def _book_dir(tmp_path: Path) -> Path:
    ips = parse_ips(str(ROOT / "examples" / "ips-balanced.md"))
    # theme budget opened up: the site tests render the fixture, not the budget rule
    ips = dataclasses.replace(ips, caps=dataclasses.replace(ips.caps, theme_pct=100))
    book = bk.build_book(
        bk.load_screen(FIX / "screen.json"),
        bk.load_jsonl(FIX / "ratings.jsonl"),
        ips,
        meta=json.loads((FIX / "meta.json").read_text()),
        scores_rows=bk.load_jsonl(FIX / "scores.jsonl"),
        positions=bk.load_positions(FIX / "positions.csv"),
        nav=100000.0,
        pm_size=json.loads((FIX / "pm_size.json").read_text()),
        locked=json.loads((FIX / "locked.json").read_text()),
        ips_name="ips-balanced.md",
        # Keep AAA/BBB doubled and DDD in core for the site ordering fixture.
        rules=bk.BookRules(attack_budget_pct=20.0),
    )
    out = tmp_path / "book"
    bk.write_book(book, out, propose_text="### SWAP CCC for AAA\n\nsynthetic card\n\n- because tests")
    return out


@pytest.fixture
def site(tmp_path):
    out = tmp_path / "site"
    render.render_site(_book_dir(tmp_path), FIX / "reports", out)
    return out


def test_site_renders_the_four_page_types(site):
    assert (site / "index.html").exists()
    assert (site / "alloc.html").exists()
    assert (site / "reports.html").exists()
    assert (site / "reports" / "AAA" / "2026-01-02.html").exists()

    index = (site / "index.html").read_text()
    assert "AAA" in index and "10.0%" in index and "SWAP CCC for AAA" in index
    assert "reports/AAA/2026-01-02.html" in index  # the book links its report
    alloc = (site / "alloc.html").read_text()
    assert "100,000" in alloc and "QQQ" in alloc
    reports = (site / "reports.html").read_text()
    assert "AAA" in reports and "BBB" in reports
    page = (site / "reports" / "AAA" / "2026-01-02.html").read_text()
    assert "<table>" in page and "synthetic research report" in page


def test_attack_positions_start_first_and_ticker_and_weight_remain_sortable(site):
    index = (site / "index.html").read_text()
    holdings = index.split("<tbody>", 1)[1].split("</tbody>", 1)[0]
    first_sleeve = re.search(r"<tr data-sleeve='([^']+)'", holdings)
    assert first_sleeve and first_sleeve.group(1) == "attack"

    alloc = (site / "alloc.html").read_text()
    allocation_table = alloc.split("<tbody>", 1)[1].split("</tbody>", 1)[0]
    assert "<span class='flag hi'>attack</span>" in allocation_table.split("</tr>", 1)[0]
    sortable_headers = alloc.split("<thead>", 1)[1].split("</thead>", 1)[0]
    assert re.search(r"<th data-sort>Ticker</th>", sortable_headers)
    assert re.search(r"<th data-sort>Weight</th>", sortable_headers)


def test_pages_use_relative_links_only(site):
    for page in site.rglob("*.html"):
        for href in re.findall(r"(?:href|src)='([^']+)'", page.read_text()):
            assert not href.startswith("/"), f"{page.name}: absolute link {href}"
            assert "http" not in href or href.startswith("https://github.com/"), href


def test_the_stylesheet_is_one_file_docs_and_the_package_share(site):
    packaged = (Path(render.__file__).parent / "style.css").read_bytes()
    assert packaged == (ROOT / "docs" / "style.css").read_bytes()
    index_html = (ROOT / "docs" / "index.html").read_text()
    assert '<link rel="stylesheet" href="style.css">' in index_html
    assert "<style>" not in index_html  # the design system lives in style.css, nowhere else
    assert ":root {" in (site / "index.html").read_text()  # and the site ships it inline


def test_the_brand_mark_is_one_file_and_every_page_shows_it(site):
    packaged = (Path(render.__file__).parent / "logo.svg").read_bytes()
    assert packaged == (ROOT / "docs" / "logo.svg").read_bytes()
    assert (site / "logo.svg").read_bytes() == packaged  # and it ships into the output tree
    for page in site.rglob("*.html"):
        depth = len(page.relative_to(site).parts) - 1
        up = "../" * depth
        html = page.read_text()
        assert f"<link rel='icon' href='{up}logo.svg'>" in html, page
        assert f"<img src='{up}logo.svg' alt=''>" in html, page
        assert (page.parent / up / "logo.svg").resolve() == (site / "logo.svg").resolve()


def test_every_language_defines_every_label_with_the_same_placeholders():
    english = LABELS["en"]
    for lang, table in LABELS.items():
        assert set(table) == set(english), f"{lang}: label keys drifted from en"
        for key, value in table.items():
            assert re.findall(r"\{(\w+)", value) == re.findall(r"\{(\w+)", english[key]), f"{lang}.{key}"


def test_an_unknown_language_falls_back_to_english():
    assert labels("kl") == LABELS["en"]
    assert labels(None) == LABELS["en"]
    assert labels("zh-TW")["holdings_head"] == LABELS["zh"]["holdings_head"]


def test_both_languages_render_every_page(tmp_path):
    for lang in ("en", "zh", "kl"):
        out = tmp_path / f"site-{lang}"
        render.render_site(_book_dir(tmp_path), FIX / "reports", out, lang=lang)
        for page in out.rglob("*.html"):
            text = page.read_text()
            assert "{" not in text.split("<style>")[0]  # no unformatted template outside the CSS
            assert "None" not in re.findall(r">([^<]*)<", text)


def test_a_locked_position_with_no_average_price_renders_na_instead_of_raising(tmp_path):
    """R1: `average_price` is empty for a locked row whenever the broker export carries none
    (a transferred-in position, a DRIP lot, etc) — book.py already carries that through as
    `avg_cost: None`; the site must render the same n/a label book.md/alloc.md already use,
    not TypeError on `None:,.2f`."""
    positions = bk.load_positions(FIX / "positions.csv") + [{
        "symbol": "III", "quantity": 100.0, "market_value": 9000.0,
        "average_price": None, "asset_type": "EQUITY",
    }]
    book = bk.build_book(
        bk.load_screen(FIX / "screen.json"),
        bk.load_jsonl(FIX / "ratings.jsonl"),
        parse_ips(str(ROOT / "examples" / "ips-balanced.md")),
        meta=json.loads((FIX / "meta.json").read_text()),
        scores_rows=bk.load_jsonl(FIX / "scores.jsonl"),
        positions=positions,
        nav=100000.0,
        pm_size=json.loads((FIX / "pm_size.json").read_text()),
        locked={"III": {"theme": "locked-theme", "note": "no cost basis on file"}},
        ips_name="ips-balanced.md",
    )
    out = tmp_path / "book"
    bk.write_book(book, out)
    site = tmp_path / "site"
    render.render_site(out, FIX / "reports", site)  # must not raise TypeError
    index = (site / "index.html").read_text()
    alloc = (site / "alloc.html").read_text()
    assert "III" in index and "n/a" in index
    assert "III" in alloc and "n/a" in alloc


def test_a_failed_build_removes_the_new_directory(tmp_path, monkeypatch):
    """R1: the build happens in `<out>.new` before the atomic swap — a failure partway through
    must not leave that directory on disk."""
    out = tmp_path / "site"

    def boom(*a, **kw):
        raise RuntimeError("boom")

    monkeypatch.setattr(render, "_report_pages", boom)
    with pytest.raises(RuntimeError):
        render.render_site(_book_dir(tmp_path), FIX / "reports", out)
    assert not list(tmp_path.glob("site.*"))
    assert not out.exists()


def test_the_output_directory_is_swapped_not_edited_in_place(tmp_path):
    out = tmp_path / "site"
    out.mkdir()
    (out / "stale.html").write_text("old build")
    render.render_site(_book_dir(tmp_path), FIX / "reports", out)
    assert not (out / "stale.html").exists()
    assert (out / "index.html").exists()
    assert not list(tmp_path.glob("site.*"))  # no half-built or leftover directory


def test_fixtures_carry_no_real_nav_broker_symbols_or_absolute_paths():
    for path in sorted(FIX.rglob("*")):
        if not path.is_file():
            continue
        text = path.read_text()
        where = path.relative_to(ROOT)
        for prefix in ("/Users/", "/home/", "/private/", "/var/folders/", "C:\\"):
            assert prefix not in text, f"{where}: absolute path {prefix}"
        symbols = set(re.findall(r"\b[A-Z]{2,5}\b", text)) - FIXTURE_WORDS
        assert symbols <= SYNTHETIC, f"{where}: non-synthetic symbols {sorted(symbols - SYNTHETIC)}"
    # a real broker export carries cents; the synthetic one is whole round numbers
    for row in bk.load_positions(FIX / "positions.csv"):
        for field in ("quantity", "market_value", "average_price"):
            assert row[field] == int(row[field]), f"positions.csv: {row['symbol']}.{field} looks real"


def test_markdown_is_in_the_dev_extra_so_the_gate_covers_this_renderer():
    """R2: `pytest tests/ -q` runs these markdown-dependent tests, but CI and the documented
    dev install only run `pip install -e ".[agents,yfinance,dev]"` — `markdown` must be listed
    under `dev`, not only under the `site` extra a plain dev install never touches."""
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text())
    dev_deps = pyproject["project"]["optional-dependencies"]["dev"]
    assert any(dep.split(">=")[0].split("==")[0].strip() == "markdown" for dep in dev_deps), dev_deps


def test_gitignore_covers_the_default_output_directories_only_at_the_repo_root():
    """`book/` and `site/` unanchored would also ignore `kuroshio/site/` — the package itself."""
    lines = (ROOT / ".gitignore").read_text().splitlines()
    assert "/book/" in lines and "/site/" in lines
    assert "book/" not in lines and "site/" not in lines
    # and `reports/` unanchored swallowed tests/fixtures/reports, the site tests' input
    assert "/reports/" in lines and "reports/" not in lines
    assert (FIX / "reports" / "AAA" / "2026-01-02" / "complete_report.md").exists()


# TASK-14: every string the report page adds, in both languages
REPORT_LABELS = (
    "synthesis", "committee_rating", "executive_thesis", "no_summary", "coverage",
    "included", "not_included", "final_posture", "reference_close", "rr_from_close",
    "sizing_dates", "rating_date", "analyst_lenses", "lenses_lede", "lens", "research_desk",
    "bull_vs_bear", "risk_committee", "risk_postures", "decision_trail", "decision_lede",
    "stage", "research_plan", "trader_decision", "final_decision", "tab_overview",
    "tab_research", "tab_debates", "tab_decision", "tab_raw", "empty_head", "empty_lede",
    "stale_report",
) + tuple(
    f"role_{role}" for role in (
        "market", "sentiment", "news", "fundamentals", "bull", "bear", "manager",
        "trader", "aggressive", "neutral", "conservative", "decision",
    )
)
# a role whose Chinese name is the English one on purpose
SAME_IN_BOTH = {"role_decision"}


def test_every_report_page_label_is_defined_and_translated():
    for key in REPORT_LABELS:
        for lang in ("en", "zh"):
            assert LABELS[lang].get(key), f"{lang}: missing label {key}"
        if key not in SAME_IN_BOTH:
            assert LABELS["zh"][key] != LABELS["en"][key], f"zh.{key} is still the English string"


def _report(site: Path, ticker: str = "AAA", date: str = "2026-01-02") -> str:
    return (site / "reports" / ticker / f"{date}.html").read_text()


def _body(page: str) -> str:
    """The page without the inlined stylesheet — the markup this repo generates."""
    return page.split("</style>", 1)[1]


def test_the_report_page_has_the_hero_five_tabs_and_twelve_coverage_tiles(site):
    """AC #1: the tabbed layout, built from the role files a full report tree carries."""
    body = _body(_report(site))
    assert "report-hero" in body and "hero-verdict" in body
    assert body.count("class='tab-btn") == 5
    assert body.count("class='tab-body") == 5
    assert "thesis-card" in body and "Half a position at the close" in body
    assert body.count("coverage-tile") == 12
    assert body.count("coverage-tile on") == 12  # the fixture carries every role file
    assert body.count("group-heading") == 2  # research desk + risk committee
    assert "verdict-card" in body and "signal-strip" in body and "decision-layout" in body


def test_a_report_with_only_the_complete_report_renders_raw_plus_empty_states(site):
    """AC #1: no role files -> the raw tab still renders, the other three say so."""
    body = _body(_report(site, "BBB", "2026-01-02"))
    assert body.count("class='tab-btn") == 5
    assert "coverage-tile on" not in body
    assert body.count("empty-panel") == 3  # research, debates, decision
    assert "nothing but this file" in body  # complete_report.md still renders


def test_the_report_page_carries_no_hex_colours_outside_the_shared_stylesheet(site):
    """AC #2: every colour is a docs/style.css token."""
    hexes = re.compile(r"#[0-9a-fA-F]{3,6}")
    site_css = (Path(render.__file__).parent / "site.css").read_text()
    assert not hexes.findall(site_css), hexes.findall(site_css)
    for ticker, date in (("AAA", "2026-01-02"), ("BBB", "2026-01-02")):
        found = hexes.findall(_body(_report(site, ticker, date)))
        assert not found, f"{ticker} {date}: {found}"


def test_a_role_file_with_two_sections_becomes_one_content_block_per_section(site):
    """AC #3: PanelizedMarkdown — two or more `## ` sections grid, otherwise one block."""
    body = _body(_report(site))
    assert body.count("report-body-grid") == 8  # 4 analysts + bull/bear/manager (manager twice)
    assert body.count("content-block") == 16
    assert body.count("report-body-single") == 6  # 3 risk views + trader + decision (twice)


def test_the_other_pages_carry_no_report_layout_markup(site):
    """AC #5: index, alloc and reports are task-13's pages — the layout is report-only."""
    for name in ("index.html", "alloc.html", "reports.html"):
        body = _body((site / name).read_text())
        for cls in ("report-hero", "tab-btn", "coverage-tile", "report-card", "verdict-card",
                    "signal-strip", "decision-layout", "empty-panel", "showTab("):
            assert cls not in body, f"{name}: {cls}"


# --- owner review fixes (PR #30 REPAIR) ---------------------------------------


def test_a_section_with_a_table_gets_a_wide_content_block_the_others_dont():
    """R1: a table (590px of columns) spills out of a 329px grid block with no padding —
    the block housing it spans the full grid row instead; siblings without a table stay put."""
    text = (
        "# Title\n\n"
        "## Key levels\n\n"
        "| level | value |\n| --- | --- |\n| close | 100.00 |\n\n"
        "## Trend\n\nplain prose, no table\n\n"
        "## Momentum\n\nmore plain prose\n"
    )
    body = render._panelized(text)
    assert body.count("content-block wide") == 1
    assert body.count("content-block md'>") == 2  # Trend and Momentum, unmarked


def test_a_fenced_code_block_also_gets_the_wide_class():
    text = "## One\n\n```\ncode here\n```\n\n## Two\n\nprose\n"
    body = render._panelized(text)
    assert body.count("content-block wide") == 1


def test_wide_content_blocks_span_the_grid_and_overflowing_tables_scroll():
    css = (Path(render.__file__).parent / "site.css").read_text()
    assert ".report-body-grid .content-block.wide" in css
    assert "grid-column: 1 / -1" in css
    table_rule = re.search(r"\.md table\s*\{([^}]*)\}", css)
    assert table_rule, "no `.md table` overflow rule"
    assert "overflow-x: auto" in table_rule.group(1) and "max-width: 100%" in table_rule.group(1)


def test_strip_leading_h1_removes_the_role_title_but_leaves_untitled_bodies_alone():
    """R2: every role file starts with its own `# Title` line the card header already shows.
    Only the very first `# ` line (plus any blank lines after it) is stripped — a body with no
    leading H1, or a title line glued straight to the next line (no blank line), both behave."""
    assert render._strip_leading_h1("# Title\n\nbody text") == "body text"
    assert render._strip_leading_h1("# Title\n**Date:** x") == "**Date:** x"  # no blank line
    assert render._strip_leading_h1("## Not a title\n\nbody") == "## Not a title\n\nbody"
    assert render._strip_leading_h1("no title at all") == "no title at all"


def test_a_role_card_body_renders_no_h1_but_the_raw_tab_keeps_its_own(site):
    """R2: the card header already carries eyebrow + role title, so the panelized body must
    not repeat it as an oversized h1 — but the Raw tab renders complete_report.md untouched."""
    body = _body(_report(site))
    assert body.count("<h1>") == 2  # the hero's <h1>AAA</h1> and the raw tab's own title
    assert "<h1>AAA</h1>" in body
    assert "<h1>Trading Analysis Report: AAA</h1>" in body
    assert "<h1>Market Analyst" not in body


def test_single_body_and_grid_blocks_share_inner_padding_and_headings_get_room():
    """R3: `.report-body-single` ran text flush to the card edge (`padding: 0 6px`) while grid
    blocks had their own padding via `.md`; normalise both, and give a block's first heading
    a smaller top margin so it doesn't collapse into a big padding+margin gap."""
    css = (Path(render.__file__).parent / "site.css").read_text()
    single = re.search(r"\.report-body-single\s*\{([^}]*)\}", css)
    block = re.search(r"\.content-block\s*\{([^}]*)\}", css)
    assert single and block
    assert "0 6px" not in single.group(1)
    assert "padding:" in single.group(1) and "padding:" in block.group(1)
    assert re.search(r"\.md h2:first-child\s*\{\s*margin-top:\s*4px", css)


def test_the_raw_tab_toggle_is_keyed_by_data_tab_not_position(site):
    """R4: the owner's automated click on the fifth tab appeared to leave Decision visible —
    verify the markup: exactly five `.tab-body` elements, matching `data-tab` keys, only the
    first `on`; and the JS swap keys off `dataset.tab`, not array position."""
    body = _body(_report(site))
    tabs = re.findall(r"<div class='tab-body( on)?' data-tab='(\w+)'>", body)
    assert [key for _, key in tabs] == ["overview", "research", "debates", "decision", "raw"]
    assert [on for on, _ in tabs] == [" on", "", "", "", ""]
    assert "s.dataset.tab === id" in render.REPORT_JS


def test_a_methodology_document_becomes_its_own_page_with_a_contents_list(tmp_path):
    doc = tmp_path / "method.md"
    doc.write_text("# Method\n\n## Entries\n\nBuy the top ranks.\n\n"
                   "## Exits\n\n| a | b |\n|---|---|\n| 1 | 2 |\n")
    out = tmp_path / "site"
    render.render_site(_book_dir(tmp_path), FIX / "reports", out, methodology=doc)
    page = (out / "methodology.html").read_text()
    assert "<a href='#m0'>Entries</a>" in page and '<h2 id="m1">Exits</h2>' in page and "<table>" in page
    render.render_site(_book_dir(tmp_path), FIX / "reports", out)
    assert not (out / "methodology.html").exists()


def test_every_page_has_a_counterpart_in_the_other_language_and_links_to_it(site):
    """The book's language is the root tree, the other one lives under `<lang>/`, and each
    page's header toggle opens the same page in the other tree."""
    other = [d.name for d in site.iterdir() if d.is_dir() and d.name in LABELS]
    assert len(other) == 1
    sub = site / other[0]
    root_pages = {p.relative_to(site) for p in site.rglob("*.html") if sub not in p.parents}
    sub_pages = {p.relative_to(sub) for p in sub.rglob("*.html")}
    assert root_pages == sub_pages and len(root_pages) >= 5
    for page in site.rglob("*.html"):
        html = page.read_text()
        hrefs = re.findall(r"<a class='lang' href='([^']+)'>", html)
        assert len(hrefs) == 1, page
        target = (page.parent / hrefs[0]).resolve()
        mirror = (sub / page.relative_to(site)) if sub not in page.parents else (site / page.relative_to(sub))
        assert target == mirror.resolve(), (page, hrefs[0])
    assert f"<html lang='{LABELS[other[0]]['html_lang']}'>" in (sub / "index.html").read_text()


def test_the_language_given_is_the_root_tree(tmp_path):
    out = tmp_path / "site"
    render.render_site(_book_dir(tmp_path), FIX / "reports", out, lang="zh-TW")
    assert "<html lang='zh-Hant'>" in (out / "index.html").read_text()
    assert "<html lang='en'>" in (out / "en" / "index.html").read_text()
    assert ">EN</a>" in (out / "index.html").read_text()


def test_a_build_leaves_another_builds_scratch_directory_alone(tmp_path):
    """Two builds at once must not share a scratch directory: one used to delete the other's
    half-written `<out>.new`, and a tree missing its root pages got swapped in."""
    theirs = tmp_path / "site.new"
    theirs.mkdir()
    (theirs / "half-written.html").write_text("another build")
    render.render_site(_book_dir(tmp_path), FIX / "reports", tmp_path / "site")
    assert (theirs / "half-written.html").read_text() == "another build"
    assert (tmp_path / "site" / "index.html").exists()


def test_a_held_report_older_than_the_books_rating_date_gets_the_stale_notice(tmp_path):
    book_dir = _book_dir(tmp_path)
    data = json.loads((book_dir / "book.json").read_text())
    rows = {x["ticker"]: x for k in ("core", "attack", "locked") for x in data[k]}
    rows["AAA"]["rating_date"] = "2026-02-01"  # newer than AAA's only report (2026-01-02)
    rows["BBB"]["rating_date"] = "2026-01-02"  # equal to BBB's report date
    (book_dir / "book.json").write_text(json.dumps(data))
    out = tmp_path / "site"
    render.render_site(book_dir, FIX / "reports", out)
    notice = LABELS["en"]["stale_report"].format(rating=rows["AAA"]["rating"], date="2026-02-01")
    assert notice in _report(out, "AAA")
    assert "this report is an older version" not in _report(out, "BBB")


def test_nav_history_is_scoped_and_never_derived_from_sizing_or_raw_returns(tmp_path):
    book = _book_dir(tmp_path)
    out = tmp_path / "ui"
    history = book / "nav.json"
    history.write_text(json.dumps({
        "market": "us", "currency": "USD",
        "series": [{"date": "2026-01-04", "nav": 101020.75}, {"date": "2026-01-02", "nav": 99234}],
    }))
    render.render_site(book, None, out, lang="zh")
    page = _body((out / "index.html").read_text())
    assert "投資組合淨值" in page and "101,020.75" in page
    assert "2026-01-02" in page and "data-period='ytd'" in page
    assert "Account net value" in _body((out / "en/index.html").read_text())
    assert "href='track.html'" not in page and "href='methodology.html'" not in page
    for invalid in ({"market": "tw"}, {"currency": "TWD"}, {"series": [{"date": "2026-01-02", "nav": -1}]}):
        history.write_text(json.dumps({"market": "us", "currency": "USD", "series": [], **invalid}))
        with pytest.raises(ValueError):
            render.render_site(book, None, out)
        assert _body((out / "index.html").read_text()) == page

    history.unlink()
    render.render_site(book, None, out, lang="en")
    page = _body((out / "index.html").read_text())
    assert "Book sizing NAV" in page and "data-points=" not in page and "101,020.75" not in page


def test_home_strategy_curve_is_explicitly_rebased_and_excludes_account_values(tmp_path):
    from tests.test_track import BOOKS, CLOSE, track

    book = _book_dir(tmp_path)
    (book / "track.json").write_text(json.dumps(track.track(BOOKS, CLOSE, "SPY")))
    out = tmp_path / "ui"
    render.render_site(book, None, out, lang="en")
    body = _body((out / "index.html").read_text())
    assert "Book strategy index" in body and "Account net value" not in body
    points = json.loads(render.html.unescape(re.search(r"data-points='([^']+)'", body)[1]))
    assert points[0] == ["2026-01-02", 100]
    assert points[-1][1] == pytest.approx(93, abs=0.02)


def test_report_browser_keeps_per_date_links_and_handles_incomplete_reports(site):
    page = _body((site / "reports.html").read_text())
    assert "class='desk'" in page and "type='search'" in page
    assert "Half a position at the close" in page and "The aggressive view" in page
    assert "reports/BBB/2026-01-02.html" in page and LABELS["en"]["no_summary"] in page
    assert "data-symbol='AAA'" in page and "data-r='Buy'" in page


def test_nav_uses_only_the_matching_snapshot_and_latest_value_per_day():
    from kuroshio.site.overview import overview

    history = {"market": "tw", "currency": "TWD", "series": [
        {"date": "2026-01-01", "nav": 1000}, {"date": "2026-01-02", "nav": 1001},
    ]}
    snapshots = {
        "tw": {"market": "tw", "currency": "TWD", "as_of": "2026-01-02T12:45:00", "nav": 1030},
        "us": {"market": "us", "currency": "USD", "as_of": "2026-01-02T13:00:00", "nav": 9487},
    }
    html = overview({"market": "tw", "asof": "2026-01-02"}, None, history, snapshots, labels("zh"))
    assert "1,030.00" in html and "TWD" in html
    assert "1001" not in html and "9487" not in html


def test_dual_market_site_scopes_curves_and_links_to_both_accounts(tmp_path):
    def account(market, currency, nav):
        return {
            "market": market, "currency": currency, "nav": nav, "as_of": "2026-01-05T08:00:00",
            "book_date": "2026-01-05", "rows": [], "market_value": 0, "mode": "comparison_only",
            "nav_history": {"market": market, "currency": currency,
                            "series": [{"date": "2026-01-02", "nav": nav - 1}]},
        }

    data = {"tw": account("tw", "TWD", 45678), "us": account("us", "USD", 12345)}
    out = tmp_path / "private"
    render.render_site(_book_dir(tmp_path), FIX / "reports", out, lang="zh", portfolios=data)
    for tree in (out, out / "en"):
        home = (tree / "index.html").read_text()
        assert "positions-tw.html" in home and "positions-us.html" in home
        assert "12,345.00" in home and "45,678.00" not in home
        assert "../../positions-tw.html" in _report(tree)
        for market, value, excluded in (("tw", "45,678.00", "12,345.00"), ("us", "12,345.00", "45,678.00")):
            text = (tree / f"positions-{market}.html").read_text()
            assert "data-points=" in text and value in text and excluded not in text


def test_installable_app_resolves_from_each_language_and_report(site):
    import struct

    manifest = json.loads((site / "manifest.webmanifest").read_text())
    assert manifest["display"] == "standalone"
    assert manifest["scope"] == manifest["id"] == "./"
    assert (site / manifest["start_url"]).resolve() == site / "index.html"
    assert {i["sizes"] for i in manifest["icons"] if i["purpose"] == "any"} == {"192x192", "512x512"}
    assert any(i["purpose"] == "maskable" for i in manifest["icons"])
    for icon in [*manifest["icons"], {"src": "apple-touch-icon.png", "sizes": "180x180"}]:
        image = (site / icon["src"]).read_bytes()
        assert image.startswith(b"\x89PNG\r\n\x1a\n")
        width, height = struct.unpack(">II", image[16:24])
        assert f"{width}x{height}" == icon["sizes"]
    for file in site.rglob("*.html"):
        page = file.read_text()
        for name in ["manifest.webmanifest", "apple-touch-icon.png", "install.js"]:
            prefix = "../" * (len(file.relative_to(site).parts) - 1)
            assert f"'{prefix}{name}'" in page
        assert "id='install-app'" in page and "id='install-help'" in page
    assert "serviceWorker.register" in (site / "install.js").read_text()
    worker = (site / "sw.js").read_text()
    assert "caches." not in worker and "no-store" in worker


def test_quant_dashboard_link_is_discoverable_and_quant_only_valid(tmp_path, monkeypatch):
    """Quant must be reachable directly from the home page in both languages."""
    import sys
    import types

    from kuroshio import site as site_package
    fake = types.ModuleType("kuroshio.site.quant")
    fake.__file__ = str(tmp_path / "quant.py")
    fake.page = lambda data, lang: "<main>Synthetic Quant view</main>"
    (tmp_path / "quant.css").write_text("")
    monkeypatch.setitem(sys.modules, "kuroshio.site.quant", fake)
    monkeypatch.setattr(site_package, "quant", fake, raising=False)
    out = tmp_path / "private-quant"
    render.render_site(_book_dir(tmp_path), FIX / "reports", out, lang="zh", portfolios={"quant": {}})
    for tree in (out, out / "en"):
        home = (tree / "index.html").read_text()
        markets = re.search(r"<div class='market-links' data-markets>(.*?)</div>", home)[1]
        assert "href='positions-quant.html'" in markets
        assert "href='positions-us.html'" not in home
        assert "Synthetic Quant view" in (tree / "positions-quant.html").read_text()
        assert "positions-quant.html" in _report(tree)
