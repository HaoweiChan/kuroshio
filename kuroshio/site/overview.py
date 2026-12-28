"""Homepage series. Keep measured NAV, sizing inputs and raw book returns separate."""

import datetime as dt
import json
import math
from html import escape
from importlib import resources


def _nav_points(history, market, currency):
    if not isinstance(history, dict) or not isinstance(history.get("series"), list):
        raise ValueError("Expected a NAV history object with a series")
    if history.get("market") != market or history.get("currency") != currency:
        raise ValueError("NAV history must match the Book market and currency")
    points = {}
    for row in history["series"]:
        day = dt.date.fromisoformat(row["date"]).isoformat()
        value = row["nav"]
        if (type(value) not in (float, int) or not math.isfinite(value)
                or value <= 0 or day in points):
            raise ValueError(f"Invalid or duplicate NAV on {day}")
        points[day] = value
    return points


def overview(book, track, history, portfolios, lb):
    market = book.get("market", "us")
    currency = book.get("currency", "TWD" if market == "tw" else "USD")
    snapshot = (portfolios or {}).get(market)
    if history is None and snapshot:
        history = snapshot.get("nav_history")
    points = _nav_points(history, market, currency) if history is not None else {}
    if snapshot:
        points.update(_nav_points({
            "market": snapshot["market"], "currency": snapshot["currency"],
            "series": [{"date": snapshot["as_of"][:10], "nav": snapshot["nav"]}],
        }, market, currency))
    nav = bool(points)
    series = sorted(points.items())
    raw = (track or {}).get("series", [])
    if len(series) < 2 and raw:
        series = [(r["date"], 100 * (1 + r["book"])) for r in raw]
        since = track.get("since")
        if since and since < series[0][0]:
            series.insert(0, (since, 100))
        nav = False
    if nav:
        key, note = "account_nav", "nav_note"
    elif series:
        key, note = "strategy_index", "index_note"
    else:
        key, note = "sizing_nav", "nav_empty"
    if len(series) < 2:
        note = "nav_empty"
    day, value = series[-1] if series else (book["asof"], (book.get("alloc") or {}).get("nav"))
    unit = currency if nav or not series else ""
    number = f"{value:,.2f}" if value is not None else lb["na"]
    buttons = ""
    script = ""
    plot = ""
    if len(series) >= 2:
        buttons = "<div class='ranges'>" + "".join(
            f"<button data-period='{period}' aria-pressed='{'true' if period == 'all_time' else 'false'}'>"
            f"{escape(lb[period])}</button>" for period in ("week", "month", "quarter", "ytd", "all_time")
        )
        buttons += "</div>"
        plot = (
            f"<div class='nav-plot' data-points='{escape(json.dumps(series))}'>"
            f"<input type='range' min='0' max='{len(series)-1}' value='{len(series)-1}' "
            f"aria-label='{escape(lb['inspect_date'])}'><div class='axis'></div></div>"
        )
        js = resources.files("kuroshio.site").joinpath("overview.js").read_text()
        script = f"<script>{js}</script>"
    title = lb[key]
    if snapshot:
        title = f"{lb['market_' + market]} · {title}"
    return (
        "<section class='overview'><div class='headline'><div>"
        f"<h1>{escape(title)}</h1>"
        f"<button class='eye' aria-label='{escape(lb['mask'])}' aria-pressed='false'>"
        "<svg viewBox='0 0 24 24' width='18' height='18' stroke='currentColor' fill='none' "
        "stroke-width='1.6'><path d='M2 12Q12 -3 22 12Q12 27 2 12Z'/><circle cx='12' cy='12' r='3'/>"
        "<path class='slash' d='M3 3L21 21'/></svg></button>"
        f"<time>{escape(day)}</time>"
        f"<div class='balance'><strong>{number}</strong> {escape(unit)}</div>"
        "<div class='difference' aria-live='polite'></div></div>"
        f"{buttons}</div>{plot}<div class='meta'>{escape(lb[note])}</div></section>{script}"
    )
