from copy import deepcopy
from datetime import datetime

import pytest

from kuroshio.core.daily_review import build_review
from kuroshio.site.research import research_panel

NOW = datetime.fromisoformat("2026-12-17T10:15:00+08:00")


def fixture(market="us"):
    tw = market == "tw"
    day = "2026-12-17" if tw else "2026-12-16"
    keys = ["0001", "9999"] if tw else ["AAA", "ZZZ"]
    book = dict(
        market=market,
        mode="paper" if tw else "book",
        risk_budget=0.01,
        asof=day,
        core=[],
        attack=[],
        rules={"ttl_days": 45},
        alloc=dict(nav=10000, rows=[]),
    )
    view = dict(
        market=market,
        as_of=NOW.isoformat(),
        nav=10000,
        mode="comparison_only",
        currency="TWD" if tw else "USD",
        book_date=day,
        rows=[],
    )
    cards = {}
    for j, k in enumerate(keys):
        book["core"].append(
            dict(
                ticker=k,
                rating="Watch · 模擬" if tw else "Hold",
                rating_date=day,
                final_score=None if tw else 0.95,
                budget_theme="a",
                stop=90,
            )
        )
        book["alloc"]["rows"].append(dict(ticker=k))
        view["rows"].append(dict(symbol=k, target=5, quantity=0, delta=5, reference=100))
        cards[k] = dict(
            rating_date=day,
            date=day,
            until="2026-12-18",
            summary="<test>",
            thesis=[2, 2, 2 + j],
            gate="paper" if tw else "close_above",
            above=99,
            fraction=1,
        )
    return book, view, cards


def run(args, **kw):
    options = dict(now=NOW, checks={"valid": True}, cash=250)
    options.update(kw)
    return build_review(*args, **options)


def test_priority_overrides_ticker_and_input_order_and_escapes_text():
    args = fixture()
    result = run(args)
    assert result["remaining_cents"] == 4600
    assert [x["allocated"] for x in result["items"]] == [2, 0]
    assert result["items"][0]["symbol"] == "ZZZ"
    args[0]["alloc"]["rows"].reverse()
    assert run(args) == result
    html = research_panel(result, True)
    assert "&lt;test&gt;" in html and "<test>" not in html


def test_tw_separate_capital_watch_no_sales_even_with_broker_inventory():
    args = fixture("tw")
    args[1]["rows"][0].update(quantity=100, delta=-95)
    result = run(args, cash=1, checks={"valid": True, "exits": ["0001"]})
    assert result["positions"] == [] and result["remaining_cents"] == 900000
    assert result["items"][0]["score"] == 55
    assert result["items"][0]["symbol"] == "9999"
    assert run(args, warnings=["paper_failed"])["remaining_cents"] == 1000000
    args[1]["nav"] = 9999
    assert "paper_mismatch" in run(args)["warnings"]


@pytest.mark.parametrize(
    "bad",
    [
        {"until": "2026-12-16"},
        {"date": "2026-12-20"},
        {"thesis": [5, 1, 1]},
        {"gate": "review"},
        {"superseded": True},
        {"rating_date": "2026-12-14"},
        {"above": 101},
        {"fraction": 0},
        {"summary": ""},
    ],
)
def test_unconfirmed_cannot_consume_cash(bad):
    args = fixture()
    args[2]["ZZZ"].update(bad)
    assert sum(x["allocated"] for x in run(args)["items"] if x["symbol"] == "ZZZ") == 0


def test_blind_stale_and_cash():
    args = fixture()
    for kw in [
        dict(checks={}),
        dict(cash=None),
        dict(cash=-10),
        dict(now=datetime.fromisoformat("2026-12-21T12:00:00+08:00")),
    ]:
        d = run(args, **kw)
        assert d["warnings"] and not any(i["allocated"] for i in d["items"])
    with pytest.raises(ValueError):
        args[1]["currency"] = "TWD"
        run(args)


def test_exits_and_discretionary_risk_do_not_finance_buys():
    args = fixture()
    args[1]["rows"].extend(
        [
            dict(symbol=k, quantity=20, state="unassigned", market_value=2000, average_price=100)
            for k in ("XYZ", "OTHER")
        ]
    )
    action = dict(date="2026-12-16", until="2026-12-18", action="risk", basis=100, stop=90)
    d = run(args, checks=dict(valid=True, exits=["XYZ"]), actions={"OTHER": action}, cash=0)
    assert [r["retain"] for r in d["positions"]] == [0, 10]
    assert sum(i["allocated"] for i in d["items"]) == 0
    assert run(args, actions={"OTHER": dict(action, basis=99)})["positions"][1]["kind"] == "review"


def test_risk_limits_quotes_ties_and_market_separation():
    args = fixture()
    before = deepcopy(args)
    assert run(args, cash=5000, caps={"theme_pct": 2})["remaining_cents"] == 489800
    assert run(args, quotes={"ZZZ": {"ask": 104}})["items"][0]["reason"] == "price"
    assert run(args, quotes={"ZZZ": {"last": 89}})["items"][0]["reason"] == "stop"
    assert args == before
    args[2]["AAA"]["thesis"] = [2, 2, 3]
    assert not any(i["allocated"] for i in run(args, cash=102)["items"])
    args[0]["core"][0]["rating"] = "Watch · 模擬"
    assert next(i for i in run(args)["items"] if i["symbol"] == "AAA")["score"] is None
