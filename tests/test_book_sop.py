"""Synthetic snapshots only. Exercise the console entry point and the pure policy."""

import io
import json
import os
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import pytest

from kuroshio import cli
from kuroshio.core.book_sop import evaluate

EXAMPLE = Path(__file__).parents[1] / "examples" / "book-sop.json"


@pytest.fixture
def book():
    return json.loads(EXAMPLE.read_text())


def existing(book, amount=900, sleeve="attack"):
    account = book["account"]
    account["positions"].append(dict(symbol="EXAMPLE", market_value=amount, sleeve=sleeve))
    account["settled_cash"] -= amount


def decision(book):
    result = evaluate(book)
    assert not result["actionable"] and not result["orders"]
    assert len(result["decisions"]) == 1
    return result["decisions"][0]


def assert_no_target(book, reason):
    row = decision(book)
    assert row["reason"] == reason
    assert "target_weight" not in row


@pytest.mark.parametrize("market", ["us", "tw"])
def test_cli_both_books_locked_invariance_and_one_reserve(book, market, tmp_path, capsys):
    locked, name = ("0042.TWO", "0099.TW") if market == "tw" else ("locked", "example")
    book["market"] = market
    book["account"].update(market=market, currency="TWD" if market == "tw" else "USD")
    book["account"]["positions"][0]["symbol"] = locked
    book["locked_symbols"] = [locked.split(".")[0].upper()]
    book["candidates"][0]["symbol"] = name
    book["candidates"].extend([{"symbol": locked, "rank": 1}, {"symbol": locked}])
    book["risk"] = {name: book["risk"]["EXAMPLE"], locked: {"leverage": 99}}
    path = tmp_path / "input.json"
    reports = []
    for mark in (20000, 80000):
        book["account"]["positions"][0]["market_value"] = mark
        book["account"]["nav"] = 100000 + mark
        path.write_text(json.dumps(book))
        assert cli.main(["book-sop", "--input", str(path)]) == 0
        report = json.loads(capsys.readouterr().out)
        reports.append(report)
        assert report["research_only"] and report["actionable"] is False and report["orders"] == []
        assert report["capital"] == dict(N=100000 + mark, X=mark, U=100000, R=10000,
                                         M=90000, settled_cash=100000)
        assert report["account_positions"][0]["nav_only"] is True
        assert report["account_positions"][0]["account_weight"] == pytest.approx(mark / (100000 + mark))
        target, = report["decisions"]
        assert target["symbol"] == name.split(".")[0].upper()
        assert target["target_weight"] == 0.03375
        assert target["target_account_weight"] == pytest.approx(0.03375 * 90000 / (100000 + mark))
        assert target["structural_stop"] == 92
        assert report["cash_weight"] == 0.96625
    assert reports[0]["managed_usage"] == reports[1]["managed_usage"]
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("key", [
    "identity_verified", "spot_only", "reserve_verified", "settled_cash", "futures_reserve",
    "market", "currency", "positions", "nav",
])
def test_account_requires_explicit_fields(book, key):
    del book["account"][key]
    with pytest.raises(ValueError):
        evaluate(book)


@pytest.mark.parametrize(("key", "bad"), [
    ("nav", 0), ("nav", 110000), ("nav", float("inf")), ("nav", 10**400),
    ("settled_cash", -1), ("settled_cash", "100000"), ("settled_cash", float("nan")),
    ("futures_reserve", -1), ("futures_reserve", True), ("futures_reserve", 1e-250),
    ("identity_verified", 1), ("reserve_verified", "true"), ("spot_only", False),
    ("market", "tw"), ("currency", "TWD"),
])
def test_inconsistent_or_invalid_accounts_rejected(book, key, bad):
    book["account"][key] = bad
    with pytest.raises(ValueError):
        evaluate(book)


def test_account_aliases_and_missing_locks(book):
    book["account"]["positions"].append(dict(symbol="locked", market_value=1))
    with pytest.raises(ValueError, match="duplicate_position"):
        evaluate(book)
    book["account"]["positions"].pop()
    book["locked_symbols"].append("UNMARKED")
    with pytest.raises(ValueError, match="missing_locked_mark"):
        evaluate(book)
    del book["locked_symbols"]
    with pytest.raises(ValueError, match="locked_symbols"):
        evaluate(book)


def test_no_capital_or_double_counting(book):
    book["account"]["futures_reserve"] = 120000
    report = evaluate(book)
    assert report["capital"]["M"] == 0
    assert report["blockers"] == ["no_managed_capital"]
    assert report["cash_weight"] is None
    assert_no_target(book, "portfolio_blocked")


@pytest.mark.parametrize("gate", ["quality", "valuation", "portfolio"])
@pytest.mark.parametrize("bad", [None, False, {"pass": True}, {"pass": True, "evidence": "  "},
                                 {"pass": True, "evidence": "N/A"}, {"pass": 1, "evidence": "x"},
                                 {"pass": False, "evidence": "x"}])
def test_independent_gates(book, gate, bad):
    book["candidates"][0][gate] = bad
    row = decision(book)
    assert row["status"] == "abstain" and row["reason"].startswith(gate)


@pytest.mark.parametrize(("field", "bad", "reason"), [
    ("primary", {}, "source"), ("corroboration", None, "corroboration"),
    ("reason", "  ", "reason"), ("veto", None, "veto_unverified"),
    ("rated_on", "2026-01-10", "stale_or_future_rating"),
    ("valid_until", "2026-01-08", "stale_or_future_rating"),
    ("valid_until", "2026-02-30", "valid_until"), ("rank", True, "rank"),
    ("rank", 0, "rank"), ("rank", 1.5, "rank"), ("q", True, "q"), ("q", .8, "q"),
    ("q", "1", "q"), ("q", .5, "attack_q"), ("q", float("nan"), "q"),
])
def test_admission_failures(book, field, bad, reason):
    book["candidates"][0][field] = bad
    assert_no_target(book, reason)


@pytest.mark.parametrize("key", ["evidence_cluster", "source"])
def test_syndicated_corroboration_is_not_independent(book, key):
    candidate = book["candidates"][0]
    candidate["corroboration"][key] = " " + candidate["primary"][key].upper()
    assert_no_target(book, "dependent_evidence")


@pytest.mark.parametrize("is_top_up", [False, True])
@pytest.mark.parametrize(("key", "value", "reason"), [
    ("catalyst_date", "2026-01-08", "catalyst_window"),
    ("deadline", "2026-01-09", "catalyst_window"), ("deadline", None, "deadline"),
    ("catalyst", "", "catalyst"), ("trend_session", "2026-01-09", "trend_session"),
    ("fresh", False, "fresh"), ("trend_pass", 1, "trend_pass"),
    ("blackout_clear", False, "blackout_clear"), ("liquidity_verified", None, "liquidity_verified"),
])
def test_attack_admission_and_increase_are_identical(book, is_top_up, key, value, reason):
    if is_top_up:
        existing(book)
    book["candidates"][0][key] = value
    assert_no_target(book, reason)


@pytest.mark.parametrize(("rating", "held_status"), [
    ("Hold", "hold_existing"), ("Watch", "review"), ("Abstain", "review"),
    ("Underweight", "reduce_review"), ("Sell", "reduce_review"), ("Veto", "reduce_review"),
    ("Buy", "review"),
])
def test_existing_only_never_liquidate_or_add(book, rating, held_status):
    book["candidates"][0]["rating"] = rating
    assert decision(book)["status"] == "abstain"
    existing(book)
    row = decision(book)
    assert row["status"] == held_status
    assert row["current_weight"] == Decimal(".01")
    assert "target_weight" not in row


def test_unrated_held_veto_stop_precedence_and_top_up(book):
    existing(book)
    row = decision(book)
    assert row["target_weight"] == Decimal(".03375")
    assert evaluate(book)["managed_usage"]["gross"] == row["target_weight"]
    candidate = book["candidates"].pop()
    assert_no_target(book, "unrated_existing")
    book["candidates"].append(dict(candidate, rating="Hold", veto=True))
    assert decision(book)["status"] == "reduce_review"
    book["risk"]["EXAMPLE"]["price"] = 91
    assert_no_target(book, "structural_stop_breached")
    assert evaluate(book)["blockers"] == ["hard_risk_review"]


def test_duplicate_and_sleeve_conflict(book):
    existing(book)
    book["candidates"][0]["sleeve"] = "core"
    assert_no_target(book, "sleeve_conflict")
    book["candidates"].append(dict(book["candidates"][0], symbol="example", sleeve="attack"))
    assert_no_target(book, "duplicate_candidate")
    book["risk"]["example"] = {}
    with pytest.raises(ValueError, match="duplicate_risk"):
        evaluate(book)


@pytest.mark.parametrize(("key", "bad"), [
    ("cluster_verified", False), ("cluster", "unknown"), ("cluster", ""), ("sector", None),
    ("sector", "n/a"),
    ("annual_vol", float("inf")), ("annual_vol", True), ("annual_vol", 0), ("vol_floor", None),
    ("gap", -1), ("gap", None), ("stress_floor", 0), ("downside", 1.1),
    ("downside", "0.08"), ("leverage", 2), ("price", 0), ("structural_stop", None),
    ("structural_stop", 100), ("price", float("nan")),
])
def test_risk_invalid_or_unknown(book, key, bad):
    book["risk"]["EXAMPLE"][key] = bad
    assert decision(book)["status"] == "abstain"


def test_no_score_inference_and_core_floors(book):
    candidate = book["candidates"][0]
    candidate.update(sleeve="core", score=100)
    del candidate["q"]
    assert_no_target(book, "q")
    candidate["q"] = .5
    risk = book["risk"]["EXAMPLE"]
    del risk["structural_stop"]
    risk.update(vol_floor=.4)
    assert decision(book)["target_weight"] == Decimal(".02")
    risk.update(stress_floor=.5)
    row = decision(book)
    assert row["D"] == Decimal(".5") and row["target_weight"] == Decimal(".015")
    assert "structural_stop" not in row


def test_gap_and_structural_distance_attack(book):
    book["risk"]["EXAMPLE"].update(structural_stop=82, gap=.07)
    row = decision(book)
    assert row["D"] == Decimal(".25")
    assert row["target_weight"] == Decimal(".0135")
    assert row["stress_loss"] == Decimal(".003375")


def populate(book, core=0, attack=0, **overrides):
    template = book["candidates"].pop()
    risk = book["risk"].pop("EXAMPLE")
    for i in reversed(range(core + attack)):
        name = f"SYM{i:02d}"
        candidate = deepcopy(template)
        candidate.update(symbol=name, rank=i+1, sleeve="core" if i < core else "attack", q=1)
        book["candidates"].append(candidate)
        book["risk"][name] = dict(risk, sector=f"S{i}", cluster=f"C{i}", gap=0)
        book["risk"][name].update(overrides)


def test_max_weights_gross_and_cash_floor(book):
    populate(book, core=12, attack=4)
    report = evaluate(book)
    usage = report["managed_usage"]
    assert usage["core"] == Decimal(".75")
    assert usage["attack"] == Decimal(".15")
    assert report["cash_weight"] == Decimal(".10")
    assert report["decisions"][0]["target_weight"] == Decimal(".08")
    assert report["decisions"][9]["target_weight"] == Decimal(".03")
    assert report["decisions"][-1]["reason"] == "slots"


def test_slots_and_no_upward_normalization(book):
    populate(book, core=16, attack=4, annual_vol=.8)
    report = evaluate(book)
    assert report["managed_usage"]["core"] == Decimal(".30")
    assert report["cash_weight"] == Decimal(".55")
    assert report["decisions"][15]["reason"] == report["decisions"][-1]["reason"] == "slots"


def test_loss_budgets(book):
    populate(book, core=10, attack=3, downside=.25)
    report = evaluate(book)
    assert report["managed_usage"]["core_loss"] == Decimal(".12")
    assert report["managed_usage"]["attack_loss"] == Decimal(".012")
    assert report["decisions"][8]["reason"] == "core_loss"
    assert report["decisions"][-1]["stress_loss"] == Decimal(".003")
    assert report["decisions"][-1]["target_weight"] == Decimal(".012")


@pytest.mark.parametrize(("fields", "key", "limit"), [
    ({"sector": "Utilities"}, "sector:utilities", ".30"),
    ({"sector": "UNKNOWN"}, "sector:unknown", ".10"),
    ({"cluster": "Same"}, "cluster:same", ".20"),
    ({"cluster": "Same", "downside": .3}, "cluster_loss:same", ".036"),
])
def test_concentration_limits_across_sleeves(book, fields, key, limit):
    populate(book, core=2, attack=3, **fields)
    report = evaluate(book)
    assert report["managed_usage"][key] == Decimal(limit)
    assert any(row["reason"] == key for row in report["decisions"])


def test_existing_inventory_charged_before_rank_and_blocks_if_incomplete(book):
    existing(book, 3600)
    book["candidates"][0].update(symbol="NEW", sleeve="core", q=1)
    book["risk"]["NEW"] = dict(book["risk"]["EXAMPLE"], sector="unknown")
    book["risk"]["EXAMPLE"]["sector"] = "Unknown"
    held, new = evaluate(book)["decisions"]
    assert held["reason"] == "unrated_existing"
    assert new["target_weight"] == Decimal(".06")
    book["risk"]["EXAMPLE"]["downside"] = .3
    report = evaluate(book)
    assert "name_loss:EXAMPLE" in report["blockers"]
    assert report["decisions"][1]["reason"] == "portfolio_blocked"
    del book["risk"]["EXAMPLE"]
    report = evaluate(book)
    assert report["managed_usage"] is None and report["cash_weight"] is None
    assert report["decisions"][1]["reason"] == "portfolio_blocked"


@pytest.mark.parametrize("raw", [
    "{}", "[]", "{", '{"market": "us", "market": "tw"}', '{"x": NaN}', '{"x": Infinity}',
    '{"x": -Infinity}', '{"x": 1e999999999999999999999}', '{"market": []}',
])
def test_bad_json_never_replaces_output(raw, tmp_path, monkeypatch, capsys):
    dest = tmp_path / "report"
    dest.write_text("old")
    monkeypatch.setattr("sys.stdin", io.StringIO(raw))
    assert cli.main(["book-sop", "--input", "-", "--out", str(dest)]) == 2
    assert dest.read_text() == "old"
    assert capsys.readouterr().err.startswith("book-sop:")


def test_atomic_output_and_no_legacy_calls(tmp_path, monkeypatch):
    dest = tmp_path / "report.json"
    dest.write_text("previous")
    src = tmp_path / "snapshot.json"
    src.write_bytes(EXAMPLE.read_bytes())
    monkeypatch.setattr(cli, "_run_propose", lambda *a, **kw: pytest.fail("proposal"))
    monkeypatch.setattr(cli, "cmd_book", lambda *a: pytest.fail("legacy book"))
    args = ["book-sop", "--input", str(src), "--out"]
    assert cli.main([*args, str(src)]) == 2
    assert src.read_bytes() == EXAMPLE.read_bytes()
    with monkeypatch.context() as patch:
        def fail_replace(source, output):
            assert Path(source).parent == output.parent == tmp_path
            assert json.loads(Path(source).read_text())["orders"] == []
            raise OSError("simulated replacement failure")

        patch.setattr(os, "replace", fail_replace)
        assert cli.main([*args, str(dest)]) == 2
    assert dest.read_text() == "previous"
    assert cli.main([*args, str(dest)]) == 0
    assert json.loads(dest.read_text())["actionable"] is False
    assert set(tmp_path.iterdir()) == {src, dest}


def test_hard_cap_precedes_hold(book):
    existing(book, 5400)
    book["candidates"][0]["rating"] = "Hold"
    held = decision(book)
    assert held["status"] == "reduce_review"
    assert held["reason"] == "inventory_limit"
    assert held["violations"] == ["name:EXAMPLE", "name_loss:EXAMPLE"]
    assert "target_weight" not in held


def test_above_model_below_caps_is_review_only(book):
    existing(book, 3600)
    row = decision(book)
    assert row["status"] == "review" and row["reason"] == "at_or_above_model"
    assert row["model_weight"] == Decimal(".03375")
    assert "target_weight" not in row
    assert evaluate(book)["cash_weight"] == Decimal(".96")


def test_ranking_after_admission_preserves_room_for_next_valid_name(book):
    populate(book, core=4, sector="unknown")
    book["candidates"][-1].pop("valuation")
    book["candidates"][0]["rank"] = 2
    book["candidates"][1]["rank"] = 2
    first, second, third, fourth = evaluate(book)["decisions"]
    assert first["reason"] == "valuation"
    assert second["target_weight"] == Decimal(".08")
    assert third["target_weight"] == Decimal(".02")
    assert "target_weight" not in fourth


def test_empty_cash_book_and_explicit_zero_reserve(book):
    book["account"].update(positions=[], nav=100000, futures_reserve=0)
    book.update(locked_symbols=[], candidates=[], risk={})
    report = evaluate(book)
    assert report["decisions"] == [] and report["managed_usage"] == {}
    assert report["cash_weight"] == 1 and report["capital"]["M"] == 100000


def test_input_dates_and_boundary(book):
    book["candidates"][0].update(valid_until=book["asof"], catalyst_date=book["asof"])
    assert decision(book)["status"] == "research_target"
    book["completed_session"] = "2026-01-10"
    with pytest.raises(ValueError, match="future_session"):
        evaluate(book)


def test_tw_alias_duplicate_abstains_before_sizing(book):
    book.update(market="tw", locked_symbols=[])
    book["account"].update(positions=[], nav=100000, market="tw", currency="TWD")
    book["candidates"][0]["symbol"] = "0099.tw"
    book["candidates"].append({"symbol": "0099"})
    book["risk"] = {}
    assert_no_target(book, "duplicate_candidate")
