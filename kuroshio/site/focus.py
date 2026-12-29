"""Progressive, page-local portfolio presentation. No portfolio calculations or external requests."""

import re
from html import escape
from pathlib import Path


def focus_page(html, name):
    if name not in {"index.html", "positions-us.html", "positions-tw.html"} or "data-focus-layout" in html:
        return html
    base = Path(__file__).parent
    style, script = ((base / f"focus.{ext}").read_text(encoding="utf-8") for ext in ("css", "js"))
    # The private renderer hashes plain inline script tags for its content-security policy.
    return html.replace("</head>", f"<style data-focus-layout>{style}</style></head>", 1).replace(
        "</body>", f"<script>{script}</script></body>", 1
    )


def research_brief(row, zh):
    """Display verbatim opening excerpts, never a generated rating or a replacement for full text."""
    def t(a, b):
        return a if zh else b

    parts = ["<div class='focus-detail'><dl class='f-brief'>"]
    for key, label in (("note", t("論點", "Thesis")), ("counter", t("風險", "Risk")),
                       ("trigger", t("觸發", "Trigger"))):
        full = row[key]
        if full and full.strip():
            # Use only unambiguous sentence delimiters; never split on decimal or abbreviation dots.
            text = full.strip()
            match = re.search(r"[。！？!?](?=\s*\S)", text) if key == "note" else None
            excerpt = text[:match.end()] + "…" if match else text
            if key == "note":
                label = t("論點摘錄", "Excerpt")
            parts.append(f"<div class='f-{key}'><dt>{label}</dt><dd>{escape(excerpt)}</dd></div>")
    parts.append("</dl>")
    if row["close"]:
        parts.append(
            f"<div class='f-met'><span>{t('收盤', 'Close')} <b>{row['close']:,.2f}</b></span>"
            f"<span>{t('試算上限', 'Ceiling')} <b>{row['cap_cents'] / 100:,.2f}</b></span></div>"
        )
    if row["date"]:
        parts.append(f"<div class='f-dates'>{t('研究', 'Reviewed')} {escape(row['date'])} · "
                     f"{t('有效至', 'Through')} {escape(row['until'])}</div>")
    parts.append(f"<details class='f-full'><summary>{t('完整研究與試算', 'Full research & calculations')}"
                 "</summary><div>")
    return "".join(parts)
