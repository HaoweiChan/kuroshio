from html.parser import HTMLParser

import pytest

from kuroshio.site.focus import focus_page, research_brief


@pytest.mark.parametrize("page", ["index.html", "positions-us.html", "positions-tw.html"])
def test_enhancement_scoped_idempotent_and_inline(page):
    old = "<html><head></head><body><p>visible without scripts</p></body></html>"
    result = focus_page(old, page)
    assert result.count("<style data-focus-layout>") == 1 and result.count("<script>") == 1
    assert "<p>visible without scripts</p>" in result
    assert focus_page(result, page) == result


@pytest.mark.parametrize("page", ["alloc.html", "positions-quant.html", "reports.html", "methodology.html"])
def test_unrelated_pages_are_unchanged(page):
    assert focus_page("</head></body>", page) == "</head></body>"


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = []
        self.tags = []

    def handle_data(self, data):
        self.values.append(data)

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)


@pytest.mark.parametrize("zh", [True, False])
def test_excerpts_are_literal_and_missing_values_are_not_invented(zh):
    row = dict(note='Price 2.5 is conditional on A & B. Review again.', counter='風險升高。等待覆核。',
               trigger='"<script>check</script>"', close=None, date=None)
    view = research_brief(row, zh)
    text = Text()
    text.feed(view)
    assert row["note"] in text.values
    assert "風險升高。…" in text.values and row["trigger"] in text.values
    assert "script" not in text.tags and "f-met" not in view and "f-dates" not in view


def test_cash_and_dates_come_from_existing_fields():
    row = dict(note="", counter="", trigger="", close=10.15, cap_cents=1040, date="2026-01-02",
               until="2026-01-04")
    view = research_brief(row, False)
    assert all(x in view for x in ("10.15", "10.40", "2026-01-02", "2026-01-04"))
    assert "<dt>" not in view
