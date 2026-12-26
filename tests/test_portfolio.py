"""Artificial portfolios only. No account files or providers are read."""

import json
from pathlib import Path

import pytest

from kuroshio.core.book import build_book, write_book
from kuroshio.core.ips import parse_ips
from kuroshio.core.portfolio import normalize, paper_rebalance, reconcile, split_quantity
from kuroshio.site.render import render_site


def account(market="tw", positions=None):
    return dict(
        market=market,
        currency="TWD" if market == "tw" else "USD",
        nav=100000,
        cash=100000,
        mode="paper",
        as_of="2026-01-02T15:00:00+08:00",
        positions=positions or [],
    )


def holding(symbol="0042.TW", quantity=10):
    return dict(symbol=symbol, quantity=quantity, market_value=100, asset_type="ETF")


def book(market="tw", code="0042", qty=1203):
    return dict(
        market=market,
        mode="paper",
        asof="2026-01-02",
        locked=[],
        alloc=dict(nav=100000, rows=[dict(ticker=code, shares=qty, entry=10)]),
    )


def test_tw_lots_and_delta():
    snap = account(positions=[holding()])
    snap["cash"] -= 100
    plan = reconcile(book(), snap, lot_sizes={"0042": 1000})
    assert plan["rows"][0]["units"] == dict(lots=1, odd=193)
    sim = paper_rebalance(book(), snap, lot_sizes={"0042": 1000})
    assert sim["cash_after"] == 87970
    assert sim["moves"][0]["delta"] == 1193
    assert snap["positions"][0]["quantity"] == 10
    assert split_quantity("tw", -2000, lot_size=1000) == dict(lots=2, odd=0)
    with pytest.raises(ValueError):
        reconcile(book(), snap)


def test_us_vehicle_and_missing_not_liquidated():
    b = book("us", "AAA", 4)
    b["alloc"]["rows"][0].update(vehicle="BBB", vehicle_price=10)
    snap = account("us", [holding("BBB"), holding("CCC")])
    snap["cash"] -= 200
    moves = paper_rebalance(b, snap)["moves"]
    assert len(moves) == 1
    assert moves[0]["delta"] == -6 and moves[0]["units"] == dict(shares=6)
    assert moves[0]["symbol"] == "BBB"
    assert reconcile(b, snap)["rows"][1]["state"] == "unassigned"
    b["locked"] = [dict(ticker="BBB")]
    with pytest.raises(ValueError):
        reconcile(b, snap)


@pytest.mark.parametrize(
    "positions",
    [
        [holding(), holding("0042.TWO")],
        [holding(quantity=-1)],
        [holding(quantity=1.1)],
        [holding(quantity=float("nan"))],
        [dict(holding(), asset_type="FUTURE")],
        [holding("AAA")],
        [holding(42)],
    ],
)
def test_reject_invalid_inventory(positions):
    with pytest.raises(ValueError):
        normalize(account(positions=positions))


def test_isolation_and_budget():
    with pytest.raises(ValueError):
        reconcile(book(), account("us"))
    with pytest.raises(ValueError):
        reconcile(book(), dict(account(), currency="USD"))
    for b, a in [
        (book(qty=20000), account()),
        (book(qty=None), account()),
        (book(), dict(account(), cash=0)),
        (dict(book(), mode="other"), account()),
        (book(), dict(account(), mode="live")),
    ]:
        with pytest.raises(ValueError):
            paper_rebalance(b, a, lot_sizes={"0042": 1000})


def test_new_tw_book_and_bilingual_site(tmp_path):
    ips = parse_ips(str(Path(__file__).parents[1] / "examples/ips-balanced.md"))
    day = "2026-01-02"
    b = build_book(
        [dict(ticker="0042", date=day, rank=1, factors={"close": 10})],
        [dict(market="tw", date=day, ticker="0042", rating="Hold")],
        ips,
        market="tw",
        nav=100000,
    )
    assert b["currency"] == "TWD" and "usd" not in b["alloc"]["rows"][0]
    folder = tmp_path / "tw"
    write_book(b, folder)
    a = account()
    b["mode"] = "paper"
    view = reconcile(b, a, lot_sizes={"0042": 1000})
    view.update(names={"0042": "<fake>"}, paper=paper_rebalance(b, a, lot_sizes={"0042": 1000}))
    data = {"tw": view, "us": reconcile(book("us", "AAA"), account("us"))}
    out = tmp_path / "site"
    render_site(folder, None, out, "zh", portfolios=data)
    for path in (out, out / "en"):
        text = (path / "positions-tw.html").read_text()
        assert "positions-us.html" in text and "&lt;fake&gt;" in text and "<fake>" not in text
        assert (path / "positions-us.html").exists()
        assert (path / "index.html").read_text().count("data-portfolio-link") == 1
    view["currency"] = "USD"
    with pytest.raises(ValueError):
        render_site(folder, None, out, "zh", portfolios=data)
    assert (out / "positions-tw.html").exists()
    render_site(folder, None, out, "zh")
    assert not (out / "positions-tw.html").exists()
    assert not json.loads((folder / "book.json").read_text())["alloc"]["sells"]


def test_no_underlying_price_fallback_or_phantom_locked_cash():
    b = book("us", "AAA", 1)
    b["alloc"]["rows"][0]["vehicle"] = "BBB"
    with pytest.raises(ValueError, match="unpriced"):
        paper_rebalance(b, account("us"))
    b = book("us", "AAA", 1)
    b["locked"] = [dict(ticker="CCC", qty=2, market_value=10)]
    with pytest.raises(ValueError, match="locked"):
        paper_rebalance(b, account("us"))
