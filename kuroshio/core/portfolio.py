"""Cash-equity Book reconciliation. Quantities are shares, never orders.

The caller supplies a single account snapshot and a same-market Book. Derivatives
are a separate, display-only inventory. Nothing here knows a broker or a ledger.
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime

CURRENCY = {"us": "USD", "tw": "TWD"}


def symbol(market: str, value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("symbols must be strings")
    value = value.strip().upper()
    if market == "tw":
        value = re.sub(r"\.TW(?:O)?$", "", value)
        valid = re.fullmatch(r"[0-9]{4,6}[A-Z]?", value)
    else:
        valid = market == "us" and re.fullmatch(r"[A-Z][A-Z0-9./-]*", value)
    if not valid:
        raise ValueError(f"invalid {market} cash symbol")
    return value


def number(value, *, positive=False):
    if (
        not isinstance(value, (float, int))
        or isinstance(value, bool)
        or not math.isfinite(value)
        or value < 0
        or (positive and value == 0)
    ):
        raise ValueError("expected a finite non-negative amount")
    return value


def shares(value):
    if int(number(value)) != value:
        raise ValueError("fractional shares are unsupported")
    return int(value)


def normalize(snapshot: dict) -> list[dict]:
    """Return cash positions in build_book's format without passing through private metadata."""
    market = snapshot["market"]
    if market not in CURRENCY or snapshot["currency"] != CURRENCY[market]:
        raise ValueError("wrong snapshot currency or market")
    if not datetime.fromisoformat(snapshot["as_of"]).tzinfo:
        raise ValueError("snapshot requires an offset")
    number(snapshot["nav"], positive=True)
    rows = {}
    for p in snapshot["positions"]:
        key = symbol(market, p["symbol"])
        if key in rows:
            raise ValueError("duplicate position")
        if p["asset_type"] not in ("EQUITY", "ETF", "COLLECTIVE_INVESTMENT"):
            raise ValueError("cash-equity inventory only")
        qty = shares(p["quantity"])
        if not qty:
            raise ValueError("expected a non-zero position")
        cost = p.get("average_price")
        rows[key] = dict(
            symbol=key,
            quantity=qty,
            market_value=number(p["market_value"]),
            average_price=number(cost) if cost is not None else None,
            asset_type=p["asset_type"],
        )
    return list(rows.values())


def split_quantity(market: str, delta: int, *, lot_size: int | None = None) -> dict:
    """Decompose a signed delta for an offline preview. TW requires an explicit lot size."""
    qty = shares(abs(delta))
    if market == "us":
        return {"shares": qty}
    if market != "tw" or not lot_size or not shares(lot_size):
        raise ValueError("missing TW lot size")
    lots, odd = divmod(qty, int(lot_size))
    return {"lots": lots, "odd": odd}


def reconcile(book: dict, snapshot: dict, *, lot_sizes: dict | None = None) -> dict:
    """Compare explicit targets to holdings. Missing targets never imply liquidation."""
    market = book["market"]
    if market != snapshot["market"] or book.get("currency", CURRENCY[market]) != snapshot["currency"]:
        raise ValueError("cross-market comparison")
    date.fromisoformat(book["asof"])
    positions = {p["symbol"]: p for p in normalize(snapshot)}
    alloc = book["alloc"]
    nav = number(alloc["nav"], positive=True)
    locked = {symbol(market, x["ticker"]) for x in book["locked"]}
    targets = {}
    for row in alloc["rows"]:
        key = symbol(market, row.get("vehicle") or row["ticker"])
        if key in targets or key in locked or symbol(market, row["ticker"]) in locked:
            raise ValueError("duplicate or locked target")
        targets[key] = row
    rows = []
    for key in sorted(positions.keys() | targets.keys()):
        pos, target = positions.get(key, {}), targets.get(key)
        held = pos.get("quantity", 0)
        value = pos.get("market_value", 0)
        price = wanted = delta = split = None
        reference = (
            (target.get("vehicle_price") if target.get("vehicle") else target.get("entry"))
            if target
            else None
        )
        if not target:
            state = "locked" if key in locked else "unassigned"
        elif target["shares"] is None or not reference:
            state = "unpriced"
        else:
            price = number(reference, positive=True)
            wanted = shares(target["shares"])
            delta = wanted - held
            state = "increase" if delta > 0 else "reduce" if delta < 0 else "match"
            if delta:
                split = split_quantity(market, delta, lot_size=(lot_sizes or {}).get(key))
        rows.append(
            dict(
                symbol=key,
                quantity=held,
                average_price=pos.get("average_price"),
                market_value=value,
                weight=value / snapshot["nav"],
                mark=value / held if held else None,
                target=wanted,
                delta=delta,
                units=split,
                state=state,
                reference=price,
                difference=round(delta * price, 2) if delta is not None else None,
            )
        )
    return dict(
        market=market,
        currency=snapshot["currency"],
        as_of=snapshot["as_of"],
        book_date=book["asof"],
        nav=snapshot["nav"],
        sizing_nav=nav,
        market_value=sum(p["market_value"] for p in positions.values()),
        rows=rows,
        mode="comparison_only",
    )


def paper_rebalance(book: dict, opening: dict, *, lot_sizes: dict | None = None) -> dict:
    """Isolated, all-or-nothing reference-price simulation. No broker orders or fills.

    Only explicit targets are resized. A simulated opening inventory must be
    independently funded and marked at the same reference prices as the Book.
    """
    from decimal import Decimal

    if opening.get("mode") != "paper" or book.get("mode") != "paper":
        raise ValueError("paper inputs required")
    if opening["nav"] != book["alloc"]["nav"] or opening["as_of"][:10] != book["asof"]:
        raise ValueError("paper sizing date or capital mismatch")
    plan = reconcile(book, opening, lot_sizes=lot_sizes)
    inventory = {x["symbol"]: x for x in plan["rows"]}
    for locked in book["locked"]:
        row = inventory.get(symbol(book["market"], locked["ticker"]))
        if not row or row["quantity"] != locked["qty"] or row["market_value"] != locked["market_value"]:
            raise ValueError("locked inventory mismatch")
    cash = Decimal(str(number(opening["cash"])))
    nav = Decimal(str(opening["nav"]))
    if cash + sum(Decimal(str(x["market_value"])) for x in plan["rows"]) != nav:
        raise ValueError("opening inventory does not reconcile")
    moves = []
    for x in plan["rows"]:
        if x["state"] == "unpriced":
            raise ValueError("cannot simulate an unpriced target")
        if x["target"] is None:
            continue
        price = Decimal(str(x["reference"]))
        if price * x["quantity"] != Decimal(str(x["market_value"])):
            raise ValueError("mark mismatch")
        if x["delta"]:
            change = price * x["delta"]
            cash -= change
            moves.append(
                dict(
                    symbol=x["symbol"],
                    delta=x["delta"],
                    units=x["units"],
                    price=x["reference"],
                    amount=float(change),
                    ending=x["target"],
                )
            )
    if cash < 0:
        raise ValueError("insufficient simulated cash")
    return dict(
        mode="paper",
        basis="reference_price_before_costs",
        market=book["market"],
        currency=opening["currency"],
        date=book["asof"],
        nav=float(nav),
        cash_before=opening["cash"],
        cash_after=float(cash),
        moves=moves,
    )
