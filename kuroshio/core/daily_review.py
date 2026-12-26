"""Reprice dated research against one isolated Book. No network, orders or ledger writes."""

from datetime import date, datetime, timedelta
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from .cash_priority import Candidate, allocate_cash


def cents(value, rounding=ROUND_HALF_UP):
    return int((Decimal(str(value)) * 100).to_integral_value(rounding=rounding))


def score_card(symbol, row, card, tw):
    # Watch is a paper-only placeholder. Never turn it into a live rating.
    rating, screen = row["rating"], row.get("final_score")
    if tw and rating == "Watch · 模擬":
        rating = "Hold"
        if screen is None:
            screen = 0.5
    if screen is None:
        raise ValueError("no screen")
    candidate = Candidate(symbol, 1, 1, rating, screen, tuple(card["thesis"]))
    return float(candidate.priority.quantize(Decimal(".01"), rounding=ROUND_HALF_UP))


def build_review(
    book,
    view,
    cards,
    *,
    now,
    cash=None,
    checks=None,
    actions=None,
    quotes=None,
    themes=None,
    caps=None,
    warnings=(),
):
    """All prices in source units. All outputs ending in _cents are integer hundredths."""
    market = book["market"]
    tw = market == "tw"
    today = now.astimezone(ZoneInfo("Asia/Taipei")).date()
    local = now.astimezone(ZoneInfo("Asia/Taipei" if tw else "America/New_York"))
    snapshot = datetime.fromisoformat(view["as_of"])
    day = date.fromisoformat(book["asof"])
    if (
        market not in ("tw", "us")
        or view["market"] != market
        or view["book_date"] != book["asof"]
        or view["currency"] != ("TWD" if tw else "USD")
        or view["mode"] != "comparison_only"
        or now.tzinfo is None
        or snapshot > now
        or day > local.date()
        or tw != (book.get("mode") == "paper")
    ):
        raise ValueError("scope or timestamp mismatch")
    nav = cents(view["nav"])
    if nav <= 0:
        raise ValueError("invalid NAV")
    flags = list(warnings)
    if tw:
        cash = view["nav"]
        if snapshot.date() != day or cents(book["alloc"]["nav"]) != nav:
            flags.append("paper_mismatch")
    elif not checks or not checks.get("valid"):
        flags.append("unchecked")
    if now - snapshot > timedelta(hours=36):
        flags.append("old_account")
    if (local.date() - day).days > 4:
        flags.append("old_book")
    if cash is None or cents(cash) < 0:
        flags.append("no_cash")
    budget = max(0, cents(cash or 0))
    targets = {s["ticker"]: s for s in book["core"] + book["attack"]}
    if len(targets) != len(book["core"]) + len(book["attack"]):
        raise ValueError("duplicate target")
    rows = {r["symbol"]: r for r in view["rows"]}
    if len(rows) != len(view["rows"]):
        raise ValueError("duplicate security")
    exits = set(checks.get("exits", [])) if not tw and checks and checks.get("valid") else set()
    actions = {} if tw else actions or {}
    quotes = quotes or {}
    caps = caps or {}
    themes = themes or {}
    stop_budget = Decimal(str(book.get("risk_budget") or 0))
    positions, blocked, exposure = [], set(), {}
    for symbol, held in rows.items():
        if tw or not held["quantity"]:
            continue
        count = held["quantity"]
        tag = themes.get(symbol) or targets.get(symbol, {}).get("budget_theme") or "其他"
        exposure[tag] = exposure.get(tag, 0) + cents(held["market_value"])
        note = actions.get(symbol, {})
        kind, retain = "hold", count
        if held["state"] == "locked":
            kind = "locked"
        elif symbol in exits:
            kind, retain = "exit", 0
        elif note:
            if (
                not note["date"] <= str(today) <= note["until"]
                or note.get("superseded")
                or abs(float(held.get("average_price") or 0) - note["basis"]) > 0.01
            ):
                kind = "review"
            elif note["action"] == "exit":
                kind, retain = "research_exit", 0
            elif note["action"] == "risk":
                distance = Decimal(str(held["average_price"])) - Decimal(str(note["stop"]))
                if distance > 0 and stop_budget > 0:
                    retain = min(count, int(nav * stop_budget / (100 * distance)))
                    kind = "risk" if retain < count else "hold"
                else:
                    kind = "review"
        elif symbol in (checks or {}).get("decide", []) or held["state"] == "unassigned":
            kind = "review"
        elif held["state"] == "reduce" and abs(cents(held["difference"])) >= nav // 100:
            kind, retain = "trim", held["target"]
        if "old_account" in flags or "old_book" in flags:
            kind, retain = "review", count
        if note or kind != "hold":
            blocked.add(symbol)
            positions.append(
                dict(
                    symbol=symbol,
                    kind=kind,
                    held=count,
                    retain=retain,
                    note=note.get("summary", ""),
                    date=note.get("date"),
                    until=note.get("until"),
                    stop=note.get("stop"),
                )
            )
    candidates, ranked, preview = [], [], []
    for target in book["alloc"]["rows"]:
        symbol = target.get("vehicle") or target["ticker"]
        held = rows[symbol]
        item = targets[target["ticker"]]
        card = cards.get(target["ticker"], {})
        reason = None
        requested = (held["target"] if tw else held["delta"]) or 0
        close = held["reference"]
        cap = (
            cents(close, ROUND_DOWN)
            if tw and close
            else (cents(Decimal(str(close)) * Decimal("1.02"), ROUND_DOWN) if close else 0)
        )
        grade_day = item.get("rating_date")
        score = None
        try:
            if not grade_day or not card or card.get("rating_date") != grade_day or not card.get("summary"):
                reason = "unscored"
            elif (
                not grade_day <= day.isoformat()
                or not grade_day <= card["date"] <= str(today)
                or card["until"] < str(today)
                or card.get("superseded")
                or (local.date() - date.fromisoformat(grade_day)).days > book["rules"]["ttl_days"]
            ):
                reason = "expired"
            else:
                score = score_card(symbol, item, card, tw)
        except (KeyError, ValueError, TypeError, ArithmeticError):
            reason = "unscored"
        size = max(0, requested)
        if target.get("vehicle") or symbol in blocked:
            reason = "conflict"
        elif not cap or cap < 0:
            reason = "unpriced"
        elif requested <= 0 or (not tw and cap and cents(close) * requested < nav // 100):
            reason = "band"
        quoted = quotes.get(symbol, {})
        if (
            not tw
            and reason not in ("conflict", "unpriced")
            and held.get("quantity")
            and item.get("stop")
            and min(
                close or float("inf"), held.get("mark") or float("inf"), quoted.get("last") or float("inf")
            )
            <= item["stop"]
        ):
            reason = "stop"
        if not reason:
            if tw:
                if item["rating"] != "Watch · 模擬" or card.get("gate") != "paper":
                    reason = "review"
            else:
                stop = item.get("stop")
                gate = card.get("gate")
                tag = themes.get(symbol) or item.get("budget_theme") or "其他"
                if not stop or stop <= 0 or stop_budget <= 0:
                    reason = "review"
                elif min(close, held.get("mark") or close, quoted.get("last") or close) <= stop:
                    reason = "stop"
                elif quoted.get("ask") and cents(quoted["ask"]) > cap:
                    reason = "price"
                elif gate != "close_above" or not 0 < card.get("above", 0) < close:
                    reason = "wait"
                elif not 0 < card.get("fraction", 0) <= 1 or tag == "其他":
                    reason = "review"
                else:
                    # A fractional starter is a ceiling on the entire position.
                    ceiling = int(held["target"] * card["fraction"])
                    risk_qty = int(
                        nav
                        * stop_budget
                        * Decimal(str(card.get("risk_fraction", 1)))
                        / max(1, cap - cents(stop))
                    )
                    single = int(nav * caps.get("position_pct", 10) / 100) // cap
                    size = min(size, min(ceiling, risk_qty, single) - held["quantity"])
                    if size <= 0:
                        reason = "cap"
        if (
            score is not None
            and cap > 0
            and requested > 0
            and reason != "conflict"
            and (tw or cents(close) * requested >= nav // 100)
        ):
            rating = "Hold" if tw else item["rating"]
            screen = 0.5 if tw and item.get("final_score") is None else item["final_score"]
            args = (rating, screen, tuple(card["thesis"]), True)
            preview.append(Candidate(symbol, requested, cap, *args))
            if not reason and not flags:
                candidates.append(Candidate(symbol, size, cap, *args))
        ranked.append(
            dict(
                symbol=symbol,
                name=view.get("names", {}).get(symbol, ""),
                score=score,
                thesis=card.get("thesis") if score is not None else None,
                rating=item["rating"],
                rating_date=grade_day,
                screen=item.get("final_score"),
                date=card.get("date"),
                until=card.get("until"),
                note=card.get("summary", ""),
                counter=card.get("counter", ""),
                trigger=card.get("trigger", ""),
                gate=card.get("gate"),
                reason=reason or ("blocked" if flags else "ready"),
                requested=max(0, requested),
                cap_cents=cap,
                close=close,
                stop=item.get("stop"),
                ask=quoted.get("ask"),
            )
        )
    # Reserve each theme independently before competing for whole-account cash.
    if not tw:
        groups = {}
        for x in candidates:
            key = themes.get(x.symbol) or targets[x.symbol]["budget_theme"]
            groups.setdefault(key, []).append(x)
        limited = []
        for tag, group in groups.items():
            pct = caps.get("theme_caps", {}).get(tag, caps.get("theme_pct", 20))
            free = max(0, int(nav * pct / 100) - exposure.get(tag, 0))
            sizes, _ = allocate_cash(group, free)
            for x in group:
                if x.symbol in sizes:
                    limited.append(
                        Candidate(x.symbol, sizes[x.symbol], x.unit_cost, x.rating, x.screen, x.thesis, True)
                    )
                else:
                    next(i for i in ranked if i["symbol"] == x.symbol)["reason"] = "cap"
        candidates = limited
    planned, left = allocate_cash(candidates, budget)
    theoretical, _ = allocate_cash(preview, budget)
    for r in ranked:
        r["allocated"] = planned.get(r["symbol"], 0)
        r["theoretical"] = theoretical.get(r["symbol"], 0)
        if r["reason"] == "ready" and not r["allocated"]:
            r["reason"] = "cash"
    ranked.sort(key=lambda r: -r["score"] if r["score"] is not None else 1)
    return dict(
        version=1,
        mode="paper" if tw else "advisory",
        market=market,
        currency=view["currency"],
        as_of=view["as_of"],
        book_date=book["asof"],
        day=str(today),
        warnings=list(dict.fromkeys(flags)),
        budget_cents=budget,
        remaining_cents=left,
        positions=positions,
        items=ranked,
    )
