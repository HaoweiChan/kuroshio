"""Event chains: validation, the ledger/events upsert, book nominations, and the hit-rate score."""

from __future__ import annotations

import json

import pytest

from kuroshio import cli
from kuroshio.core import book as bk
from kuroshio.core import chains as ch
from tests.test_book import FIX, _event_book, _ips

CHAIN = {
    "id": "pqc-2026-12", "known_at": "2026-12-05T05:50:00+08:00", "event_date": "2026-12-04",
    "driver": "AI said to break RSA soon", "mechanism": "post-quantum migration spend",
    "falsifier": "no PQC mandate or vendor guidance raise", "falsify_by": "2027-01-31",
    "report_id": "r1", "horizon_days": 2,
    "legs": [{"ticker": "crwd", "side": "long", "order": 1, "why": "obvious"},
             {"ticker": "QQQQ", "side": "long", "order": 2, "why": "PQC HSMs"},
             {"ticker": "LEGACY", "side": "short", "order": 3, "why": "old crypto"}],
}
# Dec 4 (Thu) is the last close known at 05:50 Taipei on Dec 5 (16:50 ET Dec 4).
CLOSES = {
    "SPY": {"2026-12-03": 99, "2026-12-04": 100, "2026-12-07": 101, "2026-12-08": 102},
    "CRWD": {"2026-12-04": 50, "2026-12-08": 40},
    "QQQQ": {"2026-12-04": 10, "2026-12-08": 12},
    "LEGACY": {"2026-12-04": 20, "2026-12-08": 19},
}


def test_validate_normalizes_and_names_bad_fields():
    c = ch.validate(CHAIN)
    assert [leg["ticker"] for leg in c["legs"]] == ["CRWD", "QQQQ", "LEGACY"] and c["benchmark"] == "SPY"
    for bad, msg in [
        ({"known_at": "2026-12-05T05:50:00"}, "UTC offset"),
        ({"event_date": "2026-12-06"}, "after known_at"),
        ({"falsify_by": "2026-12-04"}, "falsify_by"),
        ({"report_id": " "}, "report_id"),
        ({"horizon_days": 0}, "horizon_days"),
        ({"legs": [{"ticker": "A", "side": "long", "order": 1, "why": "x"}]}, "2nd- or 3rd-order"),
        ({"legs": [{"ticker": "A", "side": "up", "order": 2, "why": "x"}]}, "side"),
        ({"legs": [{"ticker": "A", "side": "long", "order": 2, "why": "x"}] * 2}, "two legs"),
    ]:
        with pytest.raises(ValueError, match=f"pqc-2026-12: .*{msg}"):
            ch.validate({**CHAIN, **bad})


def test_add_stamps_entry_upserts_events_and_is_idempotent(tmp_path):
    ledger, events = tmp_path / "chains.jsonl", tmp_path / "events.json"
    hand = {"id": "hand", "date": "2026-11-04", "driver": "curbs", "tickers": ["VRT"]}
    events.write_text(json.dumps([hand]))
    assert ch.add([ch.validate(CHAIN)], ledger, events, CLOSES) == ["pqc-2026-12"]
    row = json.loads(ledger.read_text())
    assert row["entry_date"] == "2026-12-04"
    assert row["entry"] == {"SPY": 100, "CRWD": 50, "QQQQ": 10, "LEGACY": 20}
    ev = bk.load_events(events)
    assert ev[0] == hand
    assert ev[1] == {"id": "pqc-2026-12", "date": "2026-12-04", "driver": CHAIN["driver"],
                     "tickers": ["CRWD", "QQQQ", "LEGACY"], "until": "2026-12-08"}
    assert ch.add([ch.validate(CHAIN)], ledger, events, CLOSES) == []
    assert len(ledger.read_text().splitlines()) == 1 and len(bk.load_events(events)) == 2


def test_score_scores_only_matured_2nd_3rd_order_legs():
    c = ch.stamp_entry(ch.validate(CHAIN), CLOSES)
    s = ch.score(c, CLOSES)
    # SPY +2%; QQQQ long +20% → +18%; LEGACY short −5% → −(−5% − 2%) = +7%; CRWD (1st) unscored
    assert s["end"] == "2026-12-08" and set(s["legs"]) == {"QQQQ", "LEGACY"}
    assert s["excess"] == pytest.approx(0.125) and s["hit"]
    assert ch.score({**c, "horizon_days": 3}, CLOSES) is None  # not matured


def test_cli_add_rejects_a_malformed_chain_writing_nothing(tmp_path, capsys):
    f = tmp_path / "in.json"
    f.write_text(json.dumps([CHAIN, {**CHAIN, "id": "bad", "legs": []}]))
    rc = cli.main(["chains", "add", "--file", str(f), "--ledger", str(tmp_path),
                   "--events", str(tmp_path / "events.json")])
    assert rc == 2 and "bad: legs" in capsys.readouterr().err
    assert not (tmp_path / "chains.jsonl").exists() and not (tmp_path / "events.json").exists()


def _nominating(**kw):
    return {"id": "pqc", "date": "2026-01-05", "driver": "PQC", "until": "2026-01-20",
            "tickers": ["aaa", "new1", "bbb"], **kw}


def test_event_with_until_nominates_unheld_unrated_names_without_changing_weights():
    baseline = _event_book()
    held = {x["ticker"] for x in baseline["core"] + baseline["attack"]}
    assert "AAA" in held
    book = _event_book([_nominating()])
    assert {k: v for k, v in book.items() if k not in ("review", "nominated")} == {
        k: v for k, v in baseline.items() if k not in ("review", "nominated")}
    nominated = [n["ticker"] for n in book["nominated"]]
    assert "AAA" not in nominated and "NEW1" in nominated
    research = bk.needs_research(book)["research"]
    row = next(r for r in research if r["ticker"] == "NEW1")
    assert row["reason"] == "event pqc (2026-01-05)" and row["rank"] is None
    assert [r["ticker"] for r in research].count("NEW1") == 1
    for lang in ("en", "zh"):
        assert "NEW1 (pqc)" in bk.render_alloc_md(book, lang)


@pytest.mark.parametrize("event", [
    {"until": None}, {"until": "2026-01-04"}, {"date": "2026-01-06"},
])
def test_no_nomination_without_until_past_until_or_before_the_event(event):
    ev = {k: v for k, v in _nominating(**event).items() if v is not None}
    assert _event_book([ev])["nominated"] == []


def test_a_name_rated_on_or_after_the_event_is_not_nominated():
    ratings = bk.load_jsonl(FIX / "ratings.jsonl") + [
        {"date": "2026-01-05", "market": "us", "ticker": "NEW1", "rating": "Hold"}]
    book = bk.build_book(bk.load_screen(FIX / "screen.json"), ratings, _ips(),
                         events=[_nominating()])
    assert "NEW1" not in [n["ticker"] for n in book["nominated"]]


def test_events_loader_rejects_a_bad_until(tmp_path):
    path = tmp_path / "events.json"
    path.write_text(json.dumps([_nominating(until="2026-1-20")]))
    with pytest.raises(ValueError, match="until"):
        bk.load_events(path)


def test_add_refuses_a_batch_without_a_benchmark_entry_and_dedupes_ids(tmp_path):
    ledger, events = tmp_path / "chains.jsonl", tmp_path / "events.json"
    with pytest.raises(ValueError, match="pqc-2026-12"):
        ch.add([ch.validate(CHAIN)], ledger, events, {})
    assert not ledger.exists() and not events.exists()
    assert ch.add([ch.validate(CHAIN)] * 2, ledger, events, CLOSES) == ["pqc-2026-12"]
    assert len(ledger.read_text().splitlines()) == 1 and len(bk.load_events(events)) == 1


def test_score_reads_both_ends_from_the_fetched_series():
    """A leg unpriced at add time, or split 10:1 inside the horizon, scores on the fetched
    (adjusted) series, not the stamped entry."""
    c = ch.stamp_entry(ch.validate(CHAIN), {k: v for k, v in CLOSES.items() if k != "QQQQ"})
    assert "QQQQ" not in c["entry"]
    split = {**CLOSES, "QQQQ": {"2026-12-04": 1.0, "2026-12-08": 1.2}}
    s = ch.score({**c, "entry": {**c["entry"], "QQQQ": 10}}, split)
    assert s["legs"]["QQQQ"] == pytest.approx(0.18)
    assert ch.score(c, split)["legs"]["QQQQ"] == pytest.approx(0.18)
