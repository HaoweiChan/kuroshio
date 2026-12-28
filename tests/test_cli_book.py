"""`kuroshio book` / `kuroshio site` end to end: files in, files out, no fixed locations."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

from kuroshio import cli

ROOT = Path(__file__).parent.parent
FIX = ROOT / "tests" / "fixtures"
IPS = str(ROOT / "examples" / "ips-balanced.md")


@pytest.fixture
def no_network(monkeypatch):
    """propose is the only part of `book` that would fetch prices — stub it, not the network."""
    calls = {}

    def fake(ips_path, holdings_path, market, **kw):
        calls["ips"], calls["holdings"], calls["market"] = ips_path, holdings_path, market
        calls.update(kw)
        return [], None

    monkeypatch.setattr(cli, "_run_propose", fake)
    return calls


def _book_argv(out: Path, *extra: str) -> list[str]:
    return [
        "book", "--screen", str(FIX / "screen.json"), "--ratings", str(FIX / "ratings.jsonl"),
        "--ips", IPS, "--out", str(out), *extra,
    ]


def test_book_writes_its_five_files_and_nothing_else(tmp_path, no_network, capsys):
    out = tmp_path / "book"
    assert cli.main(_book_argv(
        out, "--scores", str(FIX / "scores.jsonl"), "--meta", str(FIX / "meta.json"),
        "--nav", "100000", "--positions", str(FIX / "positions.csv"),
        "--pm-size", str(FIX / "pm_size.json"), "--locked", str(FIX / "locked.json"),
    )) == 0
    assert sorted(p.name for p in out.iterdir()) == [
        "alloc.md", "book.json", "book.md", "candidates.yml", "holdings.yml",
        "needs_research.json", "propose.out",
    ]
    book = json.loads((out / "book.json").read_text())
    assert [r["ticker"] for r in book["core"]] == ["AAA", "BBB", "DDD", "GGG"]
    assert book["alloc"]["nav"] == 100000.0
    assert book["rules"]["attack_budget_pct"] == 30.0
    assert no_network["holdings"] == str(out / "holdings.yml")  # propose ran on the book's own file
    assert no_network["ttl_days"] == 45
    summary = capsys.readouterr().out
    assert "core 4 · attack 1" in summary
    assert "unmapped attack" not in summary
    assert "unmapped_attack" not in book

    # TASK-21: candidates.yml carries core+attack as challengers, not the locked name
    candidates = yaml.safe_load((out / "candidates.yml").read_text())
    assert {c["ticker"] for c in candidates} == {"AAA", "BBB", "DDD", "GGG", "III"}
    assert all("theme" not in c for c in candidates)

    # AC #1: needs_research.json and alloc.md's unrated block name the same tickers, same order
    needs_research = json.loads((out / "needs_research.json").read_text())
    tickers = [r["ticker"] for r in needs_research["research"]]
    assert tickers == ["EEE", "FFF", "HHH"]
    reasons = {r["ticker"]: r["reason"] for r in needs_research["research"]}
    assert reasons["EEE"] == "not researched"
    assert reasons["FFF"] == "rating void: earnings 2026-01-03 after rating 2026-01-02"
    alloc_lines = (out / "alloc.md").read_text().splitlines()
    heading = next(i for i, line in enumerate(alloc_lines) if line.startswith("### Unrated"))
    assert alloc_lines[heading + 2] == ", ".join(
        f"{r['rank']} {r['ticker']}" for r in needs_research["research"]
    )


def test_propose_on_the_written_holdings_file_matches_the_book_run(tmp_path, monkeypatch, capsys):
    """holdings.yml is an interface: a later `propose` on it must watch the same stop as the
    pass inside `book`. The ratchet to 98 predates the file's entry_date (the screen date)."""
    import pandas as pd

    from kuroshio.core import ledger
    from kuroshio.types import Panel

    days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range(end="2026-01-06", periods=300)]
    tickers = [r["ticker"] for r in json.loads((FIX / "screen.json").read_text())] + ["SPY"]
    close = pd.DataFrame({t: [100.0] * 299 + [97.0 if t == "AAA" else 100.0] for t in tickers}, index=days)

    class Stub:
        def fetch_panel(self, wanted, *_args, **_kw):
            frame = close[[t for t in dict.fromkeys(wanted) if t in close]]
            return Panel(close=frame, volume=frame * 0 + 1e6)

    monkeypatch.setattr("kuroshio.providers.get_provider", lambda name: Stub())
    monkeypatch.setenv("KUROSHIO_LEDGER_DIR", str(tmp_path / "ledger"))
    ledger.append(tmp_path / "ledger" / ledger.STOPS, [
        {"date": "2026-01-02", "market": "us", "ticker": "AAA", "old": 90.0, "new": 98.0}])
    out = tmp_path / "book"
    assert cli.main(_book_argv(out, "--provider", "stub")) == 0
    assert "EXIT AAA" in (out / "propose.out").read_text()
    capsys.readouterr()
    assert cli.main([
        "propose", "--ips", IPS, "--holdings", str(out / "holdings.yml"), "--market", "us",
        "--provider", "stub", "--no-ledger",
    ]) == 0
    assert "EXIT AAA" in capsys.readouterr().out


def test_book_runs_without_positions_scores_or_a_meta_file(tmp_path, no_network):
    out = tmp_path / "book"
    assert cli.main(_book_argv(out)) == 0
    book = json.loads((out / "book.json").read_text())
    assert book["alloc"] is None
    assert not (out / "alloc.md").exists()
    # no industries -> every name is its own theme, so the per-theme cap cuts nobody
    assert {r["ticker"] for r in book["core"]} == {"AAA", "BBB", "DDD", "FFF", "GGG", "III"}


def test_book_rules_are_cli_options(tmp_path, no_network):
    out = tmp_path / "book"
    assert cli.main(_book_argv(
        out, "--meta", str(FIX / "meta.json"), "--scores", str(FIX / "scores.jsonl"),
        "--core-n", "2", "--core-per-theme", "1", "--attack-n", "1", "--attack-budget-pct", "10",
    )) == 0
    book = json.loads((out / "book.json").read_text())
    assert [r["ticker"] for r in book["core"]] == ["AAA", "GGG"]
    assert [r["ticker"] for r in book["attack"]] == ["BBB"]


def test_book_attack_floor_cli_option_skips_below_floor_overflow(tmp_path, no_network):
    """AC #1/#2: `--attack-floor buy` bumps BBB (Overweight) out of the attack sleeve;
    DDD (Buy), the next Widgets overflow by rank, takes the one slot instead."""
    out = tmp_path / "book"
    assert cli.main(_book_argv(
        out, "--meta", str(FIX / "meta.json"), "--scores", str(FIX / "scores.jsonl"),
        "--core-per-theme", "1", "--attack-n", "1", "--attack-budget-pct", "10",
        "--attack-floor", "buy",
    )) == 0
    book = json.loads((out / "book.json").read_text())
    assert [r["ticker"] for r in book["core"]] == ["AAA", "GGG"]
    assert [r["ticker"] for r in book["attack"]] == ["DDD"]
    reason = {r[1]: r[3] for r in book["skipped"]}
    assert reason["BBB"] == "below the attack floor (Overweight)"


def test_book_attack_floor_rejects_an_unknown_value(tmp_path, no_network, capsys):
    out = tmp_path / "book"
    with pytest.raises(SystemExit):
        cli.main(_book_argv(out, "--attack-floor", "strong-buy"))
    assert "invalid choice" in capsys.readouterr().err


def test_book_lang_option_is_passed_to_its_in_process_propose(tmp_path, monkeypatch):
    """TASK-22: `kuroshio book --lang zh` must hand its own `--lang` to the in-process
    `_run_propose` call, so propose()'s cards resolve to the same language as book.md's
    own labels (both fall back to the IPS `lang` field the same way when `--lang` is
    unset). `test_propose_lang_zh_option_renders_chinese_cards` (test_cli.py) and the
    `core/allocator/engine.py` zh test suite already prove `lang="zh"` renders Chinese
    cards end to end; this proves `book` actually passes it through."""
    calls = {}

    def fake(ips_path, holdings_path, market, **kw):
        calls.update(kw)
        return [], None

    monkeypatch.setattr(cli, "_run_propose", fake)
    out = tmp_path / "book"
    assert cli.main(_book_argv(out, "--lang", "zh")) == 0
    assert calls["lang"] == "zh"


def test_book_survives_a_propose_that_cannot_run(tmp_path, monkeypatch):
    def boom(*a, **kw):
        raise RuntimeError("no network here")

    monkeypatch.setattr(cli, "_run_propose", boom)
    out = tmp_path / "book"
    assert cli.main(_book_argv(out)) == 0
    assert "no network here" in (out / "propose.out").read_text()


def test_site_renders_the_book_directory(tmp_path, no_network):
    book, site = tmp_path / "book", tmp_path / "site"
    assert cli.main(_book_argv(
        book, "--meta", str(FIX / "meta.json"), "--nav", "100000",
        "--positions", str(FIX / "positions.csv"),
    )) == 0
    assert cli.main([
        "site", "--book", str(book), "--reports", str(FIX / "reports"), "--out", str(site),
    ]) == 0
    assert (site / "index.html").exists() and (site / "reports" / "BBB" / "2026-01-02.html").exists()


def test_site_lang_option_overrides_the_ips_language(tmp_path, no_network):
    book, site = tmp_path / "book", tmp_path / "site"
    assert cli.main(_book_argv(book)) == 0
    assert cli.main(["site", "--book", str(book), "--out", str(site), "--lang", "zh"]) == 0
    assert "持倉" in (site / "index.html").read_text()
    assert (site / "reports.html").exists()  # a site with no reports still gets the page


def test_site_unknown_lang_falls_back_to_english_instead_of_exiting(tmp_path, no_network):
    """AC #3: an unrecognized `--lang` renders English, matching `book`'s own fallback —
    it must not be an argparse `choices` list that rejects the language outright."""
    book, site = tmp_path / "book", tmp_path / "site"
    assert cli.main(_book_argv(book)) == 0
    assert cli.main(["site", "--book", str(book), "--out", str(site), "--lang", "ja"]) == 0
    index = (site / "index.html").read_text()
    assert "Holdings" in index and "持倉" not in index


def test_stop_history_reads_a_panel_indexed_by_date_strings(monkeypatch):
    """yfinance panels come back indexed by 'YYYY-MM-DD' strings; the first cut called .date()
    on them and silently fell back to today's close."""
    import pandas as pd

    from kuroshio.types import Panel

    class Fake:
        def fetch_panel(self, tickers, days, end=None):
            close = pd.DataFrame({t: [95.0, 89.0] for t in tickers}, index=["2026-01-02", "2026-01-05"])
            return Panel(close=close, volume=close, institutional=None)

    monkeypatch.setattr("kuroshio.providers.get_provider", lambda name: Fake())
    hist = cli._stop_history(str(Path(__file__).parent / "fixtures" / "screen.json"), "us", "fake", 45)
    assert hist["AAA"] == {"2026-01-02": 95.0, "2026-01-05": 89.0}
    assert cli._stop_history("unused", "us", None, 45) is None


def test_book_leverage_map_option(tmp_path, no_network, capsys):
    mapping = tmp_path / "vehicles.yml"
    mapping.write_text("AAA: AAAU\n")
    out = tmp_path / "book"
    assert cli.main(_book_argv(out, "--leverage-map", str(mapping), "--nav", "100000")) == 0
    book = json.loads((out / "book.json").read_text())
    assert f" · unmapped attack {len(book['unmapped_attack'])}" in capsys.readouterr().out
    assert book["core"][0]["vehicle"] == "AAAU"
    assert book["alloc"]["rows"][0]["shares"] is None
    mapping.write_text("".join(f"{row['ticker']}: {row['ticker']}U\n"
                               for row in book["core"] + book["attack"]))
    assert cli.main(_book_argv(out, "--leverage-map", str(mapping), "--nav", "100000")) == 0
    assert "unmapped attack" not in capsys.readouterr().out
    assert json.loads((out / "book.json").read_text())["unmapped_attack"] == []
    assert cli.main(_book_argv(out, "--leverage-map", str(tmp_path / "missing.yml"))) == 2
    assert "error:" in capsys.readouterr().err


@pytest.mark.parametrize("content", ["AAA: [", "- AAA", "AAA: {ticker: AAAU}", "AAA: 2", ""])
def test_book_rejects_invalid_leverage_maps(tmp_path, no_network, capsys, content):
    mapping = tmp_path / "vehicles.yml"
    mapping.write_text(content)
    assert cli.main(_book_argv(tmp_path / "book", "--leverage-map", str(mapping))) == 2
    assert "error:" in capsys.readouterr().err


def test_stop_history_reuses_provider_for_etf_quotes(monkeypatch):
    import pandas as pd

    from kuroshio.types import Panel

    calls = []

    class Fake:
        def fetch_panel(self, tickers, days, end=None):
            calls.append(tickers)
            close = pd.DataFrame({t: [37.0] for t in tickers}, index=["2026-01-05"])
            return Panel(close=close, volume=close, institutional=None)

    monkeypatch.setattr("kuroshio.providers.get_provider", lambda name: Fake())
    hist = cli._stop_history(str(FIX / "screen.json"), "us", "fake", 45, ["AAAU", "AAAU"])
    assert calls[0].count("AAAU") == 1
    assert hist["AAAU"] == {"2026-01-05": 37.0}


# TASK-27: --withdraw writes a pro-rata reduction ticket
def _withdraw_positions(tmp_path: Path) -> Path:
    p = tmp_path / "pos.json"
    p.write_text(json.dumps({"cash": 1000.0, "positions": [
        {"symbol": "AAA", "asset_type": "EQUITY", "long_qty": 50, "net_qty": 50, "market_value": 5000},
        {"symbol": "BBB", "asset_type": "EQUITY", "long_qty": 33, "net_qty": 33, "market_value": 3333},
        {"symbol": "ZZZ", "asset_type": "EQUITY", "long_qty": 100, "net_qty": 100, "market_value": 9000},
        {"symbol": "OPT1", "asset_type": "OPTION", "long_qty": 4, "net_qty": 4, "market_value": 4000},
    ]}))
    return p


def _reduction_argv(tmp_path, out, withdraw):
    return _book_argv(
        out, "--nav", "100000", "--positions", str(_withdraw_positions(tmp_path)),
        "--locked", str(FIX / "locked.json"), "--withdraw", str(withdraw),
    )


def test_withdraw_ticket_covers_cash_needed_within_one_share(tmp_path, no_network):
    out = tmp_path / "book"
    assert cli.main(_reduction_argv(tmp_path, out, 3000)) == 0
    text = (out / "reduction.md").read_text()
    rows = {m[0]: (int(m[1]), float(m[2].replace(",", ""))) for m in
            re.findall(r"^\| (\w+) \| (\d+) \| ([\d,.]+) \|$", text, re.M)}
    prices = {"AAA": 100.0, "BBB": 101.0}
    proceeds = sum(n * prices[s] for s, (n, _) in rows.items())
    assert proceeds + 1000 >= 3000
    # pro-rata: need 2000 of 8333 sellable; each name within one share of its exact fraction
    frac = 2000 / 8333
    for s, q in (("AAA", 50), ("BBB", 33)):
        assert 0 <= rows[s][0] - q * frac < 1


def test_withdraw_ticket_excludes_locked_and_options(tmp_path, no_network):
    out = tmp_path / "book"
    assert cli.main(_reduction_argv(tmp_path, out, 3000)) == 0
    text = (out / "reduction.md").read_text()
    assert "ZZZ" not in text and "OPT1" not in text


def test_withdraw_above_sellable_total_is_rejected(tmp_path, no_network, capsys):
    out = tmp_path / "book"
    assert cli.main(_reduction_argv(tmp_path, out, 50000)) != 0
    assert "sellable" in capsys.readouterr().err
    assert not (out / "reduction.md").exists()


def test_withdraw_within_cash_needs_no_sale(tmp_path, no_network):
    out = tmp_path / "book"
    assert cli.main(_reduction_argv(tmp_path, out, 500)) == 0
    assert "no sale" in (out / "reduction.md").read_text().lower()


def test_no_withdraw_writes_no_reduction(tmp_path, no_network):
    out = tmp_path / "book"
    assert cli.main(_book_argv(out, "--nav", "100000", "--positions", str(FIX / "positions.csv"))) == 0
    assert not (out / "reduction.md").exists()


def _pos(sym, q, mv):
    return {"symbol": sym, "quantity": q, "market_value": mv, "asset_type": "EQUITY"}


def _ticket_rows(text):
    return {m[0]: int(m[1]) for m in re.findall(r"^\| (\w+) \| (\d+) \| [\d,.]+ \|$", text, re.M)}


def test_fractional_position_ticket_still_covers_the_need():
    from kuroshio.core.book import render_reduction_md as r
    rows = [_pos("AAA", 100.0, 10000.0), _pos("SLC", 0.9, 9000.0)]
    sold = _ticket_rows(r(rows, {}, 5000, 0))
    assert sold["AAA"] * 100 >= 5000


def test_fractional_shortfall_is_rejected():
    from kuroshio.core.book import render_reduction_md as r
    with pytest.raises(ValueError, match="sellable"):
        r([_pos("AAA", 10.5, 1050.0), _pos("SLC", 0.6, 300.0)], {}, 1300, 0)


def test_events_cli_malformed_file_exits_two(tmp_path, capsys):
    path = tmp_path / "events.json"
    path.write_text('{}')
    out = tmp_path / "book"
    assert cli.main(_book_argv(out, "--events", str(path))) == 2
    assert str(path) in capsys.readouterr().err
    assert not out.exists()
