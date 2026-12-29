"""Optional, static bilingual positions pages for one or more independent markets."""

from __future__ import annotations

import os
import tempfile
from datetime import date, datetime
from html import escape
from pathlib import Path

from kuroshio.site.focus import focus_page
from kuroshio.site.labels import labels
from kuroshio.site.overview import overview
from kuroshio.site.render import _css, _shell


def fmt(n, digits=2):
    if n is None:
        return "—"
    return f"{n:,.{digits}f}"


def table(heads, rows):
    header = "".join(f"<th scope='col' data-sort>{escape(h)}</th>" for h in heads)
    body = "".join(
        "<tr>"
        + "".join(f"<td data-label='{escape(h)}'>{cell}</td>" for h, cell in zip(heads, row, strict=True))
        + "</tr>"
        for row in rows
    )
    return f"<div class='pf-table'><table><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></div>"


def switcher(data, active, zh):
    tabs = {"tw": ("台股", "Taiwan"), "us": ("美股", "US"), "quant": ("量化", "Quant")}
    return "".join(
        f"<a href='positions-{m}.html' "
        f"aria-current='{'page' if m == active else 'false'}'>{names[not zh]}</a>"
        for m, names in tabs.items()
        if m in data
    )


def page(data, active, lang):
    zh = lang == "zh"

    def t(a, b):
        return a if zh else b

    item = data[active]
    currency = {"tw": "TWD", "us": "USD"}[active]
    if item["market"] != active or item["currency"] != currency or item["mode"] != "comparison_only":
        raise ValueError("unexpected portfolio market")
    asof = datetime.fromisoformat(item["as_of"])
    day = date.fromisoformat(item["book_date"])
    held = sorted((x for x in item["rows"] if x["quantity"]), key=lambda x: -x["market_value"])
    targets = [x for x in item["rows"] if x["target"] is not None or x["state"] == "unpriced"]
    contracts = item.get("derivatives", [])
    paper = item.get("paper")
    if paper and (
        paper["market"] != active
        or paper["currency"] != currency
        or paper["date"] != str(day)
        or paper["mode"] != "paper"
    ):
        raise ValueError("paper scope mismatch")

    def security(x):
        key = x["symbol"]
        name = escape(item.get("names", {}).get(key, ""))
        return f"<strong>{escape(key)}</strong> {name}"

    switch = switcher(data, active, zh)
    title = t("部位與配置", "Positions")
    out = [
        "<main class='pf'>",
        f"<div class='pf-head'><h1>{title}</h1><div class='pf-switch'>{switch}</div></div>",
        f"<p class='pf-time'>{t('帳戶快照', 'Snapshot')} {asof.isoformat(' ', timespec='minutes')}　"
        f"<span>Book {day}　·　{currency}</span></p>",
    ]
    if asof.date() != day:
        out.append(
            "<p class='pf-note'>"
            + t(
                "部位與 Book 日期不同，差額僅供歷史對照。",
                "Snapshot and Book dates differ. Historical comparison only.",
            )
            + "</p>"
        )
    nav = item["nav"]
    mv = item["market_value"]
    stats = [
        (t("現股帳戶淨值", "Equity account NAV"), fmt(nav)),
        (t("持股市值", "Stock value"), fmt(mv)),
        (t("持股比重", "Invested"), f"{mv / nav:.2%}"),
        (t("持股檔數", "Holdings"), str(len(held))),
    ]
    if item.get("nav_history"):
        out.append(overview(item, None, None, data, labels(lang)))
        stats = stats[1:]
    out.append(
        "<div class='pf-stats'>"
        + "".join(f"<div>{name}<strong>{v}</strong></div>" for name, v in stats)
        + "</div>"
    )
    if item.get("daily_review"):
        from kuroshio.site.research import research_panel
        out.append(research_panel(item["daily_review"], zh))
    if item.get("event_research"):
        from kuroshio.site.tw_events import events_panel
        out.append(events_panel(item["event_research"], zh))
    sections = [
        ("cash", t("實際持股", "Holdings")),
        ("target", t("模擬 Book", "Paper Book") if paper else t("目標差額", "Target gaps")),
    ]
    if contracts:
        sections.append(("futures", t("期貨部位", "Futures")))
    events_link = f"<a href='#events'>{t('事件研究', 'Events')} ↗</a>" if item.get("event_research") else ""
    out.append(
        "<div class='pf-jump'>" + events_link
        + "".join(f"<a href='#{key}'>{label} ↘</a>" for key, label in sections)
        + "</div>"
    )

    def section(n, count):
        key, label = sections[n]
        out.append(f"<h2 id='{key}'>{label} <small>{count}</small></h2>")

    section(0, len(held))
    out.append(
        table(
            [
                t("標的", "Instrument"),
                t("持股數", "Shares"),
                t("均價", "Avg cost"),
                t("快照價格", "Mark"),
                t("市值", "Value"),
                t("占淨值", "Weight"),
            ],
            [
                (
                    security(x),
                    fmt(x["quantity"], 0),
                    fmt(x["average_price"]),
                    fmt(x["mark"]),
                    fmt(x["market_value"]),
                    f"<span class='pf-bar' style='--pct:{min(100, x['weight'] * 100):.2f}%'>"
                    f"{x['weight']:.2%}</span>",
                )
                for x in held
            ],
        )
    )
    if paper:
        moves = paper["moves"]
        section(1, len(moves))
        invested = paper["nav"] - paper["cash_after"]
        out.append(
            "<p class='pf-note'>"
            + t(
                "獨立模擬，按收盤價試算，未計交易成本。實際持股不參與調整。",
                "Independent close-price simulation before costs. Actual holdings are unchanged.",
            )
            + "</p>"
        )
        out.append(
            f"<p>{t('模擬投入', 'Invested')} <b>{fmt(invested)}</b> ({invested / paper['nav']:.2%})"
            f"　·　{t('剩餘現金', 'Cash after')} <b>{fmt(paper['cash_after'])}</b></p>"
        )
        if item.get("scenario") == "watch_only":
            out.append(
                "<p class='pf-note'>"
                + t(
                    "觀察名單情境。每檔以 5% 為上限，整股數向下取整，未啟用進攻加碼。尚無正式交易評級。",
                    "Watchlist scenario. Up to 5% per name, rounded down to whole shares. "
                    "No attack allocation or formal trading ratings.",
                )
                + "</p>"
            )
        actual = {x["symbol"]: x["quantity"] for x in held}

        def units(move):
            u = move["units"]
            if "lots" in u:
                return f"{u['lots']:,} {t('張', 'lots')} + {u['odd']:,} {t('股', 'shares')}"
            return fmt(u["shares"], 0)

        out.append(
            table(
                [
                    t("標的", "Instrument"),
                    t("參考價", "Price"),
                    t("實際股數", "Actual shares"),
                    t("模擬目標股數", "Paper target"),
                    t("模擬變動", "Simulated change"),
                    t("試算金額", "Amount"),
                ],
                [
                    (
                        security(m),
                        fmt(m["price"]),
                        fmt(actual.get(m["symbol"], 0), 0),
                        fmt(m["ending"], 0),
                        ("+" if m["delta"] > 0 else "−") + units(m),
                        fmt(m["amount"]),
                    )
                    for m in moves
                ],
            )
        )
    else:
        section(1, len(targets))
        out.append(
            "<p class='pf-note'>"
            + t(
                "只對照明列目標。未列目標與鎖定持股不推定賣出。",
                "Explicit targets only. No implied sales for missing or locked positions.",
            )
            + "</p>"
        )
        out.append(
            table(
                [
                    t("標的", "Instrument"),
                    t("參考價", "Reference"),
                    t("實際股數", "Shares"),
                    t("目標股數", "Target"),
                    t("差額股數", "Change"),
                    t("差額金額", "Value gap"),
                ],
                [
                    (
                        security(x),
                        fmt(x["reference"]),
                        fmt(x["quantity"], 0),
                        fmt(x["target"], 0),
                        f"{x['delta']:+,}" if x["delta"] is not None else "—",
                        fmt(x["difference"]),
                    )
                    for x in targets
                ],
            )
        )
    if contracts:
        section(2, len(contracts))
        out.append(
            "<p class='pf-note'>"
            + t(
                "僅供核對。口數正值為多、負值為空。期貨權益與曝險均未併入現股淨值。",
                "Signed contracts. Futures equity and exposure are excluded from stock NAV.",
            )
            + "</p>"
        )
        out.append(
            table(
                [
                    t("合約", "Contract"),
                    t("口數", "Contracts"),
                    t("均價", "Cost"),
                    t("快照價格", "Mark"),
                    t("未實現損益", "Open P&L"),
                    t("資料日", "Date"),
                ],
                [
                    (
                        f"<strong>{escape(x['contract'])}</strong>",
                        fmt(x["quantity"], 0),
                        fmt(x["cost"]),
                        fmt(x["mark"]),
                        f"<span class='{'pos' if x['pnl'] >= 0 else 'neg'}'>{x['pnl']:+,.0f}</span>",
                        str(date.fromisoformat(x["as_of"][:10])),
                    )
                    for x in contracts
                ],
            )
        )
    return "".join(out) + "</main>"


def atomic_write(path, text):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as f:
        f.write(text)
    os.replace(f.name, path)


def attach(root: Path, data: dict, primary="zh"):
    """Add only opt-in pages to a prepared site, preserving existing report trees."""
    if not data or not set(data) <= {"us", "tw", "quant"}:
        raise ValueError("expected us, tw or quant portfolios")
    other = "en" if primary == "zh" else "zh"
    css = _css() + Path(__file__).with_name("positions.css").read_text()
    for lang, tree in [(primary, ("", other)), (other, (other, ""))]:
        folder = root / tree[0]
        label = "部位" if lang == "zh" else "Positions"
        for key in data:
            name = f"positions-{key}.html"
            body, style = None, css
            if key == "quant":
                from kuroshio.site import quant

                body = quant.page(data, lang)
                style = css + Path(quant.__file__).with_name("quant.css").read_text()
            text = _shell(
                label + " · " + key.upper(), body or page(data, key, lang), style, labels(lang),
                page=name, tree=tree,
                pages={p.name for p in folder.glob("*.html")},
            )
            atomic_write(folder / name, text)
        target = f"positions-{next(k for k in ('tw', 'us', 'quant') if k in data)}.html"
        for path in [*folder.glob("*.html"), *(folder / "reports").glob("*/*.html")]:
            html = path.read_text()
            original = html
            if path.name in ("alloc.html", "index.html") and "data-review-link" not in html:
                links = "".join(
                    f"<a data-review-link href='positions-{m}.html#review'>"
                    f"{labels(lang)['market_' + m]} {'每日研究' if lang == 'zh' else 'Daily review'} ↗</a>"
                    for m in ("tw", "us") if data.get(m, {}).get("daily_review")
                )
                if links:
                    home = path.name == "index.html"
                    marker = "<section class='overview'>" if home else "<div class='hero small'>"
                    html = html.replace(marker, f"<div class='market-links'>{links}</div>" + marker, 1)
            if path.name == "alloc.html" and "tw" in data and "us" in data:
                prefix = "台股模擬 Book" if lang == "zh" else "Taiwan paper Book"
                if "data-tw-book" not in html and data["tw"].get("paper"):
                    pill = f"<a data-tw-book class='badge' href='positions-tw.html#target'>{prefix} ↗</a>"
                    html = html.replace("</h1>", "</h1>" + pill, 1)
            if data and path.name == "index.html" and "data-markets" not in html:
                market_links = "".join(
                    f"<a href='positions-{m}.html'>{labels(lang)['market_' + m]} {label} ›</a>"
                    for m in ("tw", "us") if m in data
                )
                if "quant" in data:
                    market_links += f"<a href='positions-quant.html'>Quant Engine {label} ›</a>"
                if data.get("tw", {}).get("paper"):
                    title = "台股模擬" if lang == "zh" else "TW paper"
                    market_links += f"<a data-tw-book href='positions-tw.html#target'>{title} ›</a>"
                html = html.replace(
                    "<section class='overview'>",
                    f"<div class='market-links' data-markets>{market_links}</div><section class='overview'>",
                    1,
                )
            up = "../../" if path.parent != folder else ""
            current = " class='on'" if path.name.startswith("positions-") else ""
            anchor = f"<a data-portfolio-link href='{up}{target}'{current}>{label}</a>"
            if "<nav>" not in html:
                raise ValueError("missing site navigation")
            if "data-portfolio-link" not in html:
                html = html.replace("<nav>", "<nav>" + anchor, 1)
            if path.parent == folder:
                html = focus_page(html, path.name)
            if html != original:
                atomic_write(path, html)
