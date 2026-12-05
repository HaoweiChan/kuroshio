"""Event chains: a dated, falsifiable event → mechanism → beneficiaries/losers call.

A chain is written by a research run (outside this package) and handed to `kuroshio chains
add`, which validates it, stamps each leg's entry close, appends it to `chains.jsonl` and
upserts an event (with `until`) into the events file `book --events` reads. The book then
nominates the chain's unheld, unrated names for research; nothing here sizes a position.

`score` is the hit-rate record: for a chain whose horizon has passed, the mean over its
2nd/3rd-order legs of `side × (leg return − benchmark return)` from the entry close over
`horizon_days` sessions. A hit is a mean above 0. 1st-order legs are recorded, not scored —
they measure how fast the obvious names moved, and the desk wants the early ones.

Pure functions over dicts; prices come in as `{ticker: {date: close}}`.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from zoneinfo import ZoneInfo

_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_ET = ZoneInfo("America/New_York")


def _text(c: dict, key: str) -> str:
    v = c.get(key)
    if not isinstance(v, str) or not v.strip():
        raise ValueError(f"{key} must be a non-empty string")
    return v.strip()


def _date(c: dict, key: str) -> str:
    v = c.get(key)
    if not isinstance(v, str) or not _DATE.fullmatch(v):
        raise ValueError(f"{key} must be YYYY-MM-DD")
    dt.date.fromisoformat(v)
    return v


def validate(c: dict) -> dict:
    """The chain normalized (defaults filled, tickers upper-cased), or ValueError naming the field."""
    if not isinstance(c, dict):
        raise ValueError("a chain must be an object")
    cid = _text(c, "id")
    try:
        known = dt.datetime.fromisoformat(_text(c, "known_at"))
        if known.tzinfo is None:
            raise ValueError
    except ValueError:
        raise ValueError(f"{cid}: known_at must be an ISO datetime with a UTC offset") from None
    try:
        event_date, falsify_by = _date(c, "event_date"), _date(c, "falsify_by")
        out = {"id": cid, "known_at": known.isoformat(), "event_date": event_date,
               **{k: _text(c, k) for k in ("driver", "mechanism", "falsifier", "report_id")},
               "falsify_by": falsify_by, "benchmark": c.get("benchmark", "SPY"),
               "horizon_days": c.get("horizon_days", 20)}
        if event_date > known.date().isoformat():
            raise ValueError("event_date is after known_at")
        if falsify_by <= event_date:
            raise ValueError("falsify_by must be after event_date")
        if not isinstance(out["benchmark"], str) or not out["benchmark"].strip():
            raise ValueError("benchmark must be a ticker")
        out["benchmark"] = out["benchmark"].strip().upper()
        h = out["horizon_days"]
        if type(h) is not int or not 1 <= h <= 120:
            raise ValueError("horizon_days must be an integer 1..120")
        legs = c.get("legs")
        if not isinstance(legs, list) or not legs:
            raise ValueError("legs must be a non-empty list")
        out["legs"] = []
        for leg in legs:
            if not isinstance(leg, dict):
                raise ValueError("each leg must be an object")
            if leg.get("side") not in ("long", "short"):
                raise ValueError("leg side must be long or short")
            if leg.get("order") not in (1, 2, 3) or type(leg["order"]) is not int:
                raise ValueError("leg order must be 1, 2 or 3")
            moved = leg.get("moved_5d")
            if moved is not None and not isinstance(moved, (int, float)):
                raise ValueError("leg moved_5d must be a number")
            out["legs"].append({"ticker": _text(leg, "ticker").upper(), "side": leg["side"],
                                "order": leg["order"], "why": _text(leg, "why"),
                                **({"moved_5d": moved} if moved is not None else {})})
        if not any(leg["order"] >= 2 for leg in out["legs"]):
            raise ValueError("a chain needs at least one 2nd- or 3rd-order leg")
        if len({leg["ticker"] for leg in out["legs"]}) != len(out["legs"]):
            raise ValueError("a ticker appears in two legs")
    except ValueError as exc:
        raise ValueError(f"{cid}: {exc}") from None
    return out


def nominate(events: list[dict], ratings_rows: list[dict], held: set[str], asof: str,
             market: str = "us") -> list[dict]:
    """[{ticker, event}] the live events (`date <= asof <= until`) put up for research: names not
    `held` and with no rating dated on/after the event, newest event first, each name once.
    An event without `until` (hand-written) nominates nothing; it only queues held re-ratings."""
    held = {t.upper() for t in held}
    last_rated: dict[str, str] = {}
    for r in ratings_rows:
        if r.get("market", market) == market and r.get("rating"):
            t = r["ticker"].upper()
            last_rated[t] = max(last_rated.get(t, ""), r.get("date", ""))
    out: list[dict] = []
    for e in sorted(events, key=lambda e: e["date"], reverse=True):
        if not (e.get("until") and e["date"] <= asof <= e["until"]):
            continue
        for t in (t.strip().upper() for t in e["tickers"]):
            if t in held or last_rated.get(t, "") >= e["date"] or t in {n["ticker"] for n in out}:
                continue
            out.append({"ticker": t, "event": {k: e[k] for k in ("id", "date", "driver")}})
    return out


def tickers(chain: dict) -> list[str]:
    return [chain["benchmark"]] + [leg["ticker"] for leg in chain["legs"]]


def entry_date(chain: dict, days: list[str]) -> str | None:
    """The last session whose close was known at `known_at` (16:00 ET), among `days`."""
    known = dt.datetime.fromisoformat(chain["known_at"]).astimezone(_ET)
    last = known.date() if known.hour >= 16 else known.date() - dt.timedelta(days=1)
    past = [d for d in days if d <= last.isoformat()]
    return max(past) if past else None


def stamp_entry(chain: dict, closes: dict[str, dict[str, float | None]]) -> dict:
    """The chain with `entry_date` and `entry` {ticker: close} from `closes`; unpriced legs absent."""
    days = sorted(closes.get(chain["benchmark"], {}))
    day = entry_date(chain, days)
    entry = {t: closes.get(t, {}).get(day) for t in tickers(chain)} if day else {}
    return {**chain, "entry_date": day, "entry": {t: c for t, c in entry.items() if c}}


def event_for(chain: dict) -> dict:
    """The `book --events` row: live from the event date until the horizon has run (calendar)."""
    known = dt.date.fromisoformat(chain["known_at"][:10])
    until = known + dt.timedelta(days=chain["horizon_days"] * 7 // 5 + 1)
    return {"id": chain["id"], "date": chain["event_date"], "driver": chain["driver"],
            "tickers": [leg["ticker"] for leg in chain["legs"]], "until": until.isoformat()}


def add(chains: list[dict], ledger: Path, events_path: Path,
        closes: dict[str, dict[str, float | None]]) -> list[str]:
    """Append the new chains (validated already) to `ledger`; upsert their events. Returns new ids."""
    seen = {json.loads(line)["id"] for line in ledger.read_text().splitlines() if line.strip()} \
        if ledger.exists() else set()
    new = []
    for c in chains:
        if c["id"] not in seen:
            seen.add(c["id"])
            new.append(stamp_entry(c, closes))
    if not new:
        return []
    # A chain without its benchmark's entry close could never be scored, and a retry could not
    # repair it once its id is in the ledger — refuse the batch so the job retries tomorrow.
    unpriced = [c["id"] for c in new if not c["entry"].get(c["benchmark"])]
    if unpriced:
        raise ValueError(f"no benchmark close at entry for {', '.join(unpriced)}; nothing written")
    events = json.loads(events_path.read_text()) if events_path.exists() else []
    ids = {c["id"] for c in new}
    events = [e for e in events if e.get("id") not in ids] + [event_for(c) for c in new]
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with open(ledger, "a") as f:
        for c in new:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    tmp = events_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(events, indent=1, ensure_ascii=False))
    tmp.replace(events_path)
    return [c["id"] for c in new]


def score(chain: dict, closes: dict[str, dict[str, float | None]]) -> dict | None:
    """{id, excess, hit, legs} once `horizon_days` sessions have closed after entry, else None."""
    day = chain.get("entry_date")
    bench = closes.get(chain["benchmark"], {})
    days = sorted(d for d in bench if day and d > day)
    if not day or len(days) < chain["horizon_days"]:
        return None
    end = days[chain["horizon_days"] - 1]

    def ret(t: str) -> float | None:
        # Both ends from the same fetched series: a split inside the horizon re-adjusts history,
        # so the stamped entry (kept for the record, and as a fallback) would be on another basis.
        series = closes.get(t, {})
        start, stop = series.get(day) or chain["entry"].get(t), series.get(end)
        return stop / start - 1 if start and stop else None

    rb = ret(chain["benchmark"])
    legs = {}
    for leg in chain["legs"]:
        r = ret(leg["ticker"])
        if leg["order"] >= 2 and r is not None and rb is not None:
            legs[leg["ticker"]] = (1 if leg["side"] == "long" else -1) * (r - rb)
    if not legs:
        return None
    excess = sum(legs.values()) / len(legs)
    return {"id": chain["id"], "end": end, "excess": excess, "hit": excess > 0, "legs": legs}
