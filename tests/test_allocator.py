import datetime
from itertools import product

import pytest

from kuroshio.core.allocator import propose
from kuroshio.core.ips import IPS, validate
from kuroshio.core.ips.schema import CapExemption
from kuroshio.types import Candidate, Holding, Panel, ProposalCard


def make_ips(**overrides) -> IPS:
    ips = IPS()
    for path, value in overrides.items():
        obj = ips
        parts = path.split(".")
        for p in parts[:-1]:
            obj = getattr(obj, p)
        setattr(obj, parts[-1], value)
    return ips


def cand(ticker, final_score, **kw):
    return Candidate(ticker=ticker, date="2026-07-12", rank=1, final_score=final_score, **kw)


def test_theme_breach_alert_and_same_theme_swap_constraint():
    # AI theme at 2x0.15 = 30% effective exposure, over a 20% cap.
    holdings = [
        Holding(ticker="AAA", weight=0.15, theme="ai", score=0.85),  # weakest ai incumbent
        Holding(ticker="BBB", weight=0.15, theme="ai", score=0.90),
        Holding(ticker="CCC", weight=0.05, theme=None, score=0.10),  # global weakest, non-ai
    ]
    # challenger tagged "ai" clears the hurdle against the (much weaker) global-weakest
    # incumbent CCC, but not against the weakest *same-theme* incumbent AAA — the theme
    # constraint must force it to be judged against AAA and rejected.
    challengers = [cand("XXX", final_score=0.95)]
    ips = make_ips(**{"turnover.hurdle": 0.15})

    cards = propose(holdings, challengers, ips, "us", themes={"XXX": "ai"})

    alert = [c for c in cards if c.action == "ALERT" and c.details.get("theme") == "ai"]
    assert len(alert) == 1
    assert alert[0].details["exposure"] > alert[0].details["cap"]

    # must NOT swap XXX against CCC (different theme), even though CCC is weaker overall.
    swaps = [c for c in cards if c.action == "SWAP"]
    assert all(c.sell != "CCC" for c in swaps)
    assert swaps == []  # no ai incumbent scored low enough to clear the 0.15 hurdle


def test_theme_pct_exemption_excludes_ticker_from_theme_budget():
    # Fix 4: a `theme_pct` exemption (RULES AM4d's 群創/面板 carve-out) must remove
    # that ticker's effective exposure from its theme's total in the theme-budget
    # check (step 1) — previously only the hard-cap TRIM check (step 2) consulted
    # caps.exemptions at all, so an exempted name still triggered a false-positive
    # theme-budget ALERT.
    holdings = [
        Holding(ticker="EXEMPT", weight=0.25, theme="panel", score=0.5),  # == default hard cap, no TRIM
        Holding(ticker="OTHER", weight=0.05, theme="panel", score=0.5),
    ]
    ips = make_ips()
    ips.caps.exemptions = [CapExemption(ticker="EXEMPT", cap="theme_pct", reason="AM4d subtheme exemption")]

    cards = propose(holdings, [], ips, "us")
    theme_alerts = [c for c in cards if c.action == "ALERT" and c.details.get("theme") == "panel"]
    assert theme_alerts == []  # EXEMPT excluded -> only OTHER's 5% remains, under the 20% cap

    # Sanity: without the exemption, the same holdings DO breach (0.25 + 0.05 = 30% > 20%).
    ips_no_exempt = make_ips()
    cards2 = propose(holdings, [], ips_no_exempt, "us")
    theme_alerts2 = [c for c in cards2 if c.action == "ALERT" and c.details.get("theme") == "panel"]
    assert len(theme_alerts2) == 1
    assert theme_alerts2[0].details["exposure"] == pytest.approx(0.30)

    # Hard-cap TRIM behavior for OTHER exemption types must stay unaffected.
    assert [c for c in cards if c.action == "TRIM"] == []


def test_hard_cap_trim_and_exemption_suppresses_it():
    holdings = [
        Holding(ticker="OVER", weight=0.30, score=0.5),  # over 25% default hard cap
        Holding(ticker="EXEMPT", weight=0.30, score=0.5),
    ]
    ips = make_ips()
    ips.caps.exemptions = [CapExemption(ticker="EXEMPT", cap="position_hard_pct", reason="core position")]

    cards = propose(holdings, [], ips, "us")

    trims = [c for c in cards if c.action == "TRIM"]
    assert [c.sell for c in trims] == ["OVER"]


def test_swap_happy_path_and_hurdle_and_verdict_rejections():
    holdings = [Holding(ticker="WEAK", weight=0.05, score=0.40)]
    ips = make_ips(**{"turnover.hurdle": 0.15, "turnover.verdict_floor": "neutral"})

    challengers = [
        cand("GOOD", final_score=0.60),   # gap 0.20 >= hurdle, verdict ok -> swap
        cand("SMALL_GAP", final_score=0.50),  # gap 0.10 < hurdle -> rejected
    ]
    cards = propose(holdings, challengers, ips, "us", verdicts={"GOOD": "buy", "SMALL_GAP": "buy"})
    swaps = [c for c in cards if c.action == "SWAP"]
    assert len(swaps) == 1
    assert swaps[0].buy == "GOOD" and swaps[0].sell == "WEAK"
    assert swaps[0].score_gap == pytest.approx(0.20)

    # same challenger, but verdict below floor -> rejected despite a big gap.
    cards2 = propose(holdings, [cand("GOOD", final_score=0.60)], ips, "us", verdicts={"GOOD": "underweight"})
    assert [c for c in cards2 if c.action == "SWAP"] == []


def test_hold_rated_challenger_clears_neutral_floor_but_not_overweight():
    # Agents rate on the PortfolioRating scale ("Hold"); the IPS floor is spelled
    # "neutral" — same rung, so a Hold challenger must be judged on its gap.
    holdings = [Holding(ticker="WEAK", weight=0.05, score=0.40)]
    challengers = [cand("HELD", final_score=0.60)]

    ips = make_ips(**{"turnover.hurdle": 0.15, "turnover.verdict_floor": "neutral"})
    cards = propose(holdings, challengers, ips, "us", verdicts={"HELD": "Hold"})
    assert [c.buy for c in cards if c.action == "SWAP"] == ["HELD"]

    ips_high = make_ips(**{"turnover.hurdle": 0.15, "turnover.verdict_floor": "overweight"})
    cards2 = propose(holdings, challengers, ips_high, "us", verdicts={"HELD": "Hold"})
    assert [c for c in cards2 if c.action == "SWAP"] == []


def test_unscored_incumbents_yield_research_alert_and_no_swap():
    holdings = [Holding(ticker="A", weight=0.05, score=None), Holding(ticker="B", weight=0.05, score=None)]
    ips = make_ips()
    challengers = [cand("NEW", final_score=0.99)]

    cards = propose(holdings, challengers, ips, "us", verdicts={"NEW": "buy"})

    assert [c.action for c in cards] == ["ALERT"]
    assert "research" in cards[0].reason.lower() or "screener" in cards[0].reason.lower()


def test_max_swaps_per_week_truncates_with_suppressed_alert():
    holdings = [
        Holding(ticker="W1", weight=0.05, score=0.10),
        Holding(ticker="W2", weight=0.05, score=0.20),
        Holding(ticker="W3", weight=0.05, score=0.30),
    ]
    ips = make_ips(**{"turnover.hurdle": 0.10, "turnover.max_swaps_per_week": 1})
    challengers = [cand("C1", 0.90), cand("C2", 0.80), cand("C3", 0.70)]
    verdicts = {t.ticker: "buy" for t in challengers}

    cards = propose(holdings, challengers, ips, "us", verdicts=verdicts, swaps_this_week=0)

    swaps = [c for c in cards if c.action == "SWAP"]
    assert len(swaps) == 1
    # kept the strongest gap (C1 vs W1: 0.80), suppressed the rest.
    assert swaps[0].buy == "C1"
    suppressed_alerts = [c for c in cards if c.action == "ALERT" and "suppressed" in c.reason.lower()]
    assert len(suppressed_alerts) == 1
    assert suppressed_alerts[0].details["suppressed_count"] == 2
    # the suppressed alert is the very last card.
    assert cards[-1] is suppressed_alerts[0]


def test_incumbent_not_double_swapped():
    holdings = [
        Holding(ticker="W1", weight=0.05, score=0.10),  # weakest
        Holding(ticker="W2", weight=0.05, score=0.20),  # next-weakest
    ]
    ips = make_ips(**{"turnover.hurdle": 0.10, "turnover.max_swaps_per_week": 5})
    challengers = [cand("C1", 0.90), cand("C2", 0.85)]
    verdicts = {"C1": "buy", "C2": "buy"}

    cards = propose(holdings, challengers, ips, "us", verdicts=verdicts)

    swaps = [c for c in cards if c.action == "SWAP"]
    assert len(swaps) == 2
    sells = {c.sell for c in swaps}
    assert sells == {"W1", "W2"}  # each incumbent swapped away at most once
    buys = {c.buy for c in swaps}
    assert buys == {"C1", "C2"}  # each challenger used at most once


def test_friction_gates_a_swap_that_only_clears_the_bare_hurdle():
    # TW round-trip friction is 0.585% -> 0.00585 in score space, so the real
    # threshold is 0.15 + 0.00585 = 0.15585, not the bare 0.15 hurdle.
    holdings = [Holding(ticker="WEAK", weight=0.05, score=0.40)]
    ips = make_ips(**{"turnover.hurdle": 0.15})

    # gap 0.152: over the bare hurdle, under hurdle + friction -> not proposed.
    thin = propose(holdings, [cand("THIN", final_score=0.552)], ips, "tw", verdicts={"THIN": "buy"})
    assert [c for c in thin if c.action == "SWAP"] == []

    # gap 0.16: clears hurdle + friction -> proposed, and the card still cites friction.
    thick = propose(holdings, [cand("THICK", final_score=0.560)], ips, "tw", verdicts={"THICK": "buy"})
    swaps = [c for c in thick if c.action == "SWAP"]
    assert [c.buy for c in swaps] == ["THICK"]
    assert "0.585%" in swaps[0].reason
    assert "friction.tw_roundtrip_pct" in swaps[0].ips_clauses

    # US friction is only 0.02% -> 0.0002, so the same thin gap still clears there.
    us = propose(holdings, [cand("THIN", final_score=0.552)], ips, "us", verdicts={"THIN": "buy"})
    assert [c.buy for c in us if c.action == "SWAP"] == ["THIN"]


def test_us_card_names_hurdle_and_friction_without_a_self_cancelling_total():
    # US friction is 0.02%, so a combined threshold rendered at 3dp reads as the same
    # number as the bare hurdle ("0.150 plus 0.020%, 0.150 together"). The card names
    # the two components instead; score_gap/friction_pct carry the exact figures.
    holdings = [Holding(ticker="TSLA", weight=0.05, score=0.233)]
    ips = make_ips(**{"turnover.hurdle": 0.15})

    cards = propose(holdings, [cand("GE", final_score=0.792)], ips, "us", verdicts={"GE": "neutral"})
    reason = [c for c in cards if c.action == "SWAP"][0].reason
    assert "your IPS turnover hurdle of 0.150 plus estimated round-trip friction of 0.020%." in reason


def test_no_accepted_ips_ever_swaps_below_its_own_hurdle():
    # The invariant the whole friction gate exists for: friction may only ever raise the
    # bar, never lower or erase it. Swept over the values that can reach the gate rather
    # than pinned to one case — the failure modes here were all values no numbered test
    # happened to use (nan erases the comparison, inf suppresses every swap, a negative
    # buys swaps the user's own hurdle rejects).
    #
    # The contract is end-to-end on purpose: for ANY friction value, either validate()
    # rejects the IPS (cli.cmd_propose then refuses to run at all) or propose() honours
    # the hurdle. Neither half alone is worth much — a validate() that rejects everything
    # would pass one, a propose() that proposes nothing would pass the other.
    hostile = (0.0, 0.02, 0.585, 5.0, -10.0, 100.0, float("nan"), float("inf"))
    for hurdle, friction, market, inc, chal in product(
        (0.05, 0.15, 0.40),
        hostile,
        ("us", "tw"),
        (0.0, 0.30, 0.75),
        (0.0, 0.31, 0.76, 1.0),
    ):
        ips = make_ips(**{
            "turnover.hurdle": hurdle,
            "turnover.max_swaps_per_week": 5,
            "friction.tw_roundtrip_pct": friction,
            "friction.us_roundtrip_pct": friction,
        })
        if validate(ips):
            continue  # malformed IPS — the CLI exits 2 before propose() is ever called

        cards = propose(
            [Holding(ticker="INC", weight=0.05, score=inc)],
            [cand("CHA", final_score=chal)],
            ips, market, verdicts={"CHA": "buy"},
        )
        for card in (c for c in cards if c.action == "SWAP"):
            where = f"hurdle={hurdle} friction={friction} market={market} {inc}->{chal}"
            assert card.score_gap >= hurdle, where
            assert card.score_gap >= hurdle + friction / 100, where


# --- T5: thesis-aware monitoring per setup_type -------------------------------
#
# The acceptance fixture: one position per setup_type, all three in the same tape.
# TREND and DIP sit at the same place relative to their MA50 on purpose — the whole
# point of the dispatch is that the same price action means different things.

def thesis_portfolio() -> list[Holding]:
    return [
        Holding(
            ticker="TREND", weight=0.05, score=0.60,
            setup_type="trend_add", entry_price=80.0,
        ),
        Holding(
            ticker="DIP", weight=0.05, score=0.20,
            setup_type="value_dip", entry_price=100.0, invalidation_price=85.0,
        ),
        Holding(
            ticker="ADD", weight=0.05, score=0.30,
            setup_type="pullback_add", entry_price=50.0, invalidation_price=44.0,
        ),
    ]


# every name below its MA50 — a "trend break" for all three, if MA distance were the axis
BELOW_MA = {"TREND": 90.0, "DIP": 90.0, "ADD": 46.0}
MA50 = {"TREND": 100.0, "DIP": 100.0, "ADD": 52.0}


def thesis_alerts(cards) -> dict[str, ProposalCard]:
    return {
        c.details["ticker"]: c
        for c in cards
        if c.action in ("ALERT", "EXIT") and "ticker" in c.details
    }


def test_trend_add_alerts_on_ma_break_and_the_dip_setups_do_not():
    """Acceptance clauses 1 and 2: same tape, three positions under their MA50 — only
    the trend_add is alerted, because only its thesis was the trend."""
    cards = propose(
        thesis_portfolio(), [], make_ips(), "us", prices=BELOW_MA, ma50=MA50
    )
    assert set(thesis_alerts(cards)) == {"TREND"}


def test_trend_add_breaks_only_past_the_ma50_buffer():
    """One close a little under the MA50 is noise, not a break: 97.00 against 100.00 holds,
    96.99 is more than MA_TREND_BUFFER under and EXITs."""
    def exited(price):
        cards = propose(thesis_portfolio(), [], make_ips(), "us",
                        prices={"TREND": price}, ma50={"TREND": 100.0})
        return "TREND" in thesis_alerts(cards)
    assert not exited(99.0)
    assert not exited(97.0)
    assert exited(96.99)


def test_value_dip_alerts_on_invalidation_breach():
    """Acceptance clause 3: the value_dip's own invalidation price is what ends it —
    and the pullback_add answers to the same rule."""
    breach = {"TREND": 110.0, "DIP": 84.0, "ADD": 43.0}
    cards = propose(
        thesis_portfolio(), [], make_ips(), "us", prices=breach, ma50=MA50
    )
    alerts = thesis_alerts(cards)
    assert set(alerts) == {"DIP", "ADD"}
    assert "85.00" in alerts["DIP"].reason  # cites the level it breached


def test_every_thesis_card_names_its_setup_type_and_entry_price():
    """Acceptance clause 4, plus the spec's "cards must cite the setup_type and
    entry_price" — checked over both trigger paths at once."""
    for prices in (BELOW_MA, {"TREND": 110.0, "DIP": 84.0, "ADD": 43.0}):
        cards = propose(
            thesis_portfolio(), [], make_ips(), "us", prices=prices, ma50=MA50
        )
        alerts = thesis_alerts(cards)
        assert alerts
        for ticker, card in alerts.items():
            holding = next(h for h in thesis_portfolio() if h.ticker == ticker)
            assert holding.setup_type in card.reason
            assert f"{holding.entry_price:.2f}" in card.reason
            assert card.details["setup_type"] == holding.setup_type


def test_a_value_dip_is_never_alerted_on_ma_distance_however_far_it_falls():
    # The spec's "never on MA distance alone", pushed: DIP is 60% under its MA50 and
    # still one cent above its invalidation price.
    holdings = [h for h in thesis_portfolio() if h.ticker == "DIP"]
    cards = propose(
        holdings, [], make_ips(), "us", prices={"DIP": 85.01}, ma50={"DIP": 220.0}
    )
    assert thesis_alerts(cards) == {}


def test_missing_monitoring_fields_are_named_not_silently_unwatched():
    holdings = thesis_portfolio() + [
        Holding(ticker="NODIP", weight=0.05, score=0.5, setup_type="value_dip"),
        Holding(ticker="NOENTRY", weight=0.05, score=0.5, setup_type="trend_add"),
        Holding(ticker="LEGACY", weight=0.05, score=0.5),
        Holding(ticker="OPTOUT", weight=0.05, score=0.5, setup_type="other"),
        Holding(ticker="NOPRICE", weight=0.05, score=0.5, setup_type="trend_add", entry_price=1.0),
    ]
    # NOPRICE is the only one the caller could not price this session. NOENTRY sits
    # *below* its MA50 on purpose: its one watched axis fires, so it is the case where a
    # blanket "nothing is watching this" claim would contradict the run's own alert.
    prices = BELOW_MA | {"NODIP": 10.0, "NOENTRY": 8.0, "LEGACY": 10.0, "OPTOUT": 10.0}
    cards = propose(holdings, [], make_ips(), "us", prices=prices, ma50=MA50 | {"NOENTRY": 9.0})
    gaps = [
        c for c in cards
        if c.action == "ALERT" and (
            c.details.get("unmonitored") or c.details.get("partially_monitored")
        )
    ]
    assert len(gaps) == 1
    named = gaps[0].details["unmonitored"]
    # TASK-20: NOPRICE gets its own missing-price ALERT (below) and is dropped from the
    # coverage line entirely rather than folded in next to a missing setup_type.
    assert set(named) == {"NODIP", "LEGACY", "OPTOUT"}
    # NOENTRY is watched on its MA50 — and this run alerted on it, so it is not unwatched
    assert gaps[0].details["partially_monitored"] == ["NOENTRY"]
    assert "NOENTRY" in thesis_alerts(cards)
    for ticker in named + gaps[0].details["partially_monitored"]:
        assert ticker in gaps[0].reason
    assert "NOPRICE" not in gaps[0].reason
    # the three fully-equipped positions are watched, so they are not in the gap list
    assert not {"TREND", "DIP", "ADD"} & set(named)

    missing = next(c for c in cards if c.details.get("missing") is not None)
    # PR39 R3: counted over all 8 holdings (TREND, DIP, ADD, NODIP, NOENTRY, LEGACY,
    # OPTOUT, NOPRICE), not only the 6 that carry a monitored setup_type or entry_price.
    assert missing.details == {"missing": ["NOPRICE"], "total": 8}
    assert missing.reason == (
        "Price data missing for 1 of 8 positions this session — no stop, trend or loss "
        "rule was compared for: NOPRICE. Their last ratcheted stops stay in force but "
        "were not checked today."
    )


def test_pre_t3_portfolio_is_untouched_by_monitoring():
    # No holding carries a setup_type -> thesis monitoring is not in use, nothing can
    # look monitored, and propose() behaves exactly as it did before T5.
    holdings = [Holding(ticker="OK", weight=0.05, score=0.5)]
    assert propose(holdings, [], make_ips(), "us") == []


def test_monitor_inputs_reads_the_last_session_and_skips_short_history():
    import pandas as pd

    from kuroshio.core.allocator.signals import monitor_inputs

    dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2024-01-01", periods=60)]
    close = pd.DataFrame(
        {
            "LONG": [float(i) for i in range(60)],   # 60 sessions -> MA50 exists
            "SHORT": [float("nan")] * 20 + [100.0] * 40,  # only 40 -> no MA50
        },
        index=dates,
    )
    prices, ma50, asof = monitor_inputs(Panel(close=close, volume=close))

    assert asof == dates[-1]
    assert prices == {"LONG": 59.0, "SHORT": 100.0}
    # mean of 10..59
    assert ma50 == {"LONG": pytest.approx(34.5)}


# --- PR #9 round 1 repairs -----------------------------------------------------


def test_a_partially_monitored_position_is_not_also_claimed_unwatched():
    """R1: NOENTRY has no entry_price but its MA50 break *is* watched — and here it
    breaks, so the same run alerts on it. The coverage card must not also claim the run
    says nothing about it either way; that claim belongs to LEGACY alone."""
    holdings = [
        Holding(ticker="NOENTRY", weight=0.05, score=0.5, setup_type="trend_add"),
        Holding(ticker="LEGACY", weight=0.05, score=0.5),
    ]
    cards = propose(
        holdings, [], make_ips(), "us",
        prices={"NOENTRY": 90.0, "LEGACY": 10.0}, ma50={"NOENTRY": 100.0},
    )
    assert "NOENTRY" in thesis_alerts(cards)  # the trend break is alerted
    gap = next(
        c for c in cards
        if c.details.get("unmonitored") or c.details.get("partially_monitored")
    )
    assert gap.details["unmonitored"] == ["LEGACY"]
    assert gap.details["partially_monitored"] == ["NOENTRY"]
    # and the two claims are per-item, not one blanket sentence over both
    blanket, partly = gap.reason.split("Partly watched:")
    assert "NOENTRY" not in blanket
    assert "LEGACY" not in partly


def test_ma50_survives_a_suspension_gap_inside_the_window():
    """R3: one missing session (a FinMind suspension day, or a non-reference ticker on
    yf's reference calendar) must not void MA50 for a ticker with 199 real sessions."""
    import pandas as pd

    from kuroshio.core.allocator.signals import monitor_inputs

    dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2024-01-01", periods=200)]
    holed = [100.0] * 200
    holed[190] = float("nan")  # suspended, inside the trailing 50
    close = pd.DataFrame({"CLEAN": [100.0] * 200, "HOLE": holed}, index=dates)
    prices, ma50, asof = monitor_inputs(Panel(close=close, volume=close))

    assert asof == dates[-1]
    assert prices == {"CLEAN": 100.0, "HOLE": 100.0}
    assert ma50 == {"CLEAN": 100.0, "HOLE": 100.0}

    # end to end: the trend_add stays monitored, and is not told it has too little history
    holdings = [Holding(
        ticker="HOLE", weight=0.05, score=0.5, setup_type="trend_add", entry_price=90.0
    )]
    cards = propose(holdings, [], make_ips(), "us", prices=prices, ma50=ma50)
    assert cards == []


def test_swap_selling_a_monitored_incumbent_says_whether_its_thesis_is_intact():
    """R5: the SWAP card's sell side is a value_dip monitoring just checked and left
    alone. The card must name the setup_type and the state, so the two halves of the
    run visibly agree instead of both going silent."""
    holdings = [h for h in thesis_portfolio() if h.ticker in ("TREND", "DIP")]
    cards = propose(
        holdings, [cand("NEW", 0.95)], make_ips(), "us", verdicts={"NEW": "buy"},
        prices={"TREND": 110.0, "DIP": 90.0}, ma50=MA50,
    )
    assert thesis_alerts(cards) == {}  # both theses intact this run
    swap = next(c for c in cards if c.action == "SWAP")
    assert swap.sell == "DIP"
    assert "value_dip" in swap.reason
    assert "85.00" in swap.reason  # the invalidation level monitoring checked
    assert "not breached" in swap.reason
    assert swap.details["incumbent_setup_type"] == "value_dip"


def test_swap_selling_an_intact_trend_add_says_the_trend_is_intact():
    """R10: the trend_add-intact branch of the same bridge. Unpinned, it could be
    flipped to say the trend has broken while no ALERT says any such thing."""
    holdings = [h for h in thesis_portfolio() if h.ticker == "TREND"]
    cards = propose(
        holdings, [cand("NEW", 0.95)], make_ips(), "us", verdicts={"NEW": "buy"},
        prices={"TREND": 110.0}, ma50=MA50,
    )
    assert thesis_alerts(cards) == {}
    swap = next(c for c in cards if c.action == "SWAP")
    assert swap.sell == "TREND"
    assert "its trend is intact" in swap.reason
    assert "not more than 3% under its 50-day moving average of 100.00" in swap.reason
    assert "broken" not in swap.reason


def test_swap_selling_an_incumbent_whose_thesis_broke_agrees_with_the_alert():
    """R10: the third branch. This is the R1 defect one card over — an ALERT saying the
    thesis broke and a SWAP below it calling the same position intact — so the SWAP's
    wording is pinned against the ALERT that ran in the same call."""
    holdings = [h for h in thesis_portfolio() if h.ticker in ("TREND", "DIP")]
    cards = propose(
        holdings, [cand("NEW", 0.95)], make_ips(), "us", verdicts={"NEW": "buy"},
        prices={"TREND": 110.0, "DIP": 84.0}, ma50=MA50,
    )
    assert set(thesis_alerts(cards)) == {"DIP"}
    swap = next(c for c in cards if c.action == "SWAP")
    assert swap.sell == "DIP"
    assert "its exit level broke this run — see the EXIT card above" in swap.reason
    assert "intact" not in swap.reason


@pytest.mark.parametrize("days_from_today", [-400, -1, 0, 1])
def test_the_card_names_the_session_and_claims_nothing_about_its_state(days_from_today):
    """R6/R9: nothing in the run knows whether the session it read is open or closed —
    that needs the market's close time in the market's own timezone, and the local
    machine clock is not it (Taipei 01:00 with --market us is mid-NYSE-session on
    *yesterday's* label; Taipei 21:00 with --market tw is hours past the close on
    today's). So the card names the label and stops. asof is varied against the local
    date because a comparison between the two was exactly the bug."""
    asof = (datetime.date.today() + datetime.timedelta(days=days_from_today)).isoformat()
    holdings = [h for h in thesis_portfolio() if h.ticker == "DIP"]
    cards = propose(
        holdings, [], make_ips(), "us", prices={"DIP": 84.0}, ma50=MA50, asof=asof
    )
    card = thesis_alerts(cards)["DIP"]
    assert f"at 84.00 ({asof} session)" in card.reason
    assert "closed at" not in card.reason
    assert "still-open" not in card.reason
    assert card.details["asof"] == asof


# --- T6: forced decision card at max adverse excursion -------------------------
#
# The rule dispatches on nothing: any position with an entry price can be far enough
# underwater to force a decision, whatever setup opened it.


def decides(cards) -> list[ProposalCard]:
    return [c for c in cards if c.action == "DECIDE"]


def loser(price: float, entry: float = 100.0, **kw) -> tuple[list[Holding], dict[str, float]]:
    kw.setdefault("score", 0.5)
    return [Holding(ticker="LOSER", weight=0.05, entry_price=entry, **kw)], {"LOSER": price}


def test_a_position_past_the_mae_threshold_gets_exactly_one_decide_card():
    """Acceptance clause 1: below the threshold -> exactly one DECIDE card citing the
    IPS clause. Its whole text is pinned, not a substring: the card's job is to refuse
    the fourth option, so any re-wording that softens that must go red."""
    holdings, prices = loser(80.0)  # -20% from entry, past the default -15%
    cards = propose(holdings, [], make_ips(), "us", prices=prices, asof="2026-08-27")

    assert len(decides(cards)) == 1
    card = decides(cards)[0]
    assert card.ips_clauses == ["caps.max_adverse_excursion_pct"]
    assert card.details == {
        "ticker": "LOSER", "entry_price": 100.0, "price": 80.0, "asof": "2026-08-27",
        "drawdown": pytest.approx(-0.20), "threshold_pct": -15,
    }
    # no reconstructed trigger price: the card states the loss, the entry, the price it
    # read and the threshold it compared them against — every number the rule used.
    assert card.reason == (
        "LOSER is -20.0% from your entry price of 100.00, at 80.00 (2026-08-27 session) "
        "— at or past your IPS max adverse excursion of -15.0%. Decide: kill it, add to it "
        "per the plan you opened it with, or rewrite the thesis and record the new one. "
        "Holding it unchanged is not one of the three."
    )
    assert card.to_markdown().splitlines()[0] == "### DECIDE LOSER"


def test_a_position_above_the_mae_threshold_gets_no_decide_card():
    """Acceptance clause 2 — and a winner is not a loser: both sides of zero."""
    for price in (86.0, 100.0, 140.0):
        holdings, prices = loser(price)
        assert decides(propose(holdings, [], make_ips(), "us", prices=prices)) == []


def test_the_mae_threshold_is_read_from_the_ips():
    """Acceptance clause 3: the same position at the same price decides or does not,
    purely on the IPS number."""
    holdings, prices = loser(80.0)
    wide = make_ips(**{"caps.max_adverse_excursion_pct": -30})
    tight = make_ips(**{"caps.max_adverse_excursion_pct": -5})

    assert decides(propose(holdings, [], wide, "us", prices=prices)) == []
    # no asof: the card names the price and no session (T49's branch, on this card)
    assert "of 100.00, at 80.00 — at or past" in decides(
        propose(holdings, [], make_ips(), "us", prices=prices)
    )[0].reason
    tight_card = decides(propose(holdings, [], tight, "us", prices=prices))
    assert len(tight_card) == 1
    assert "max adverse excursion of -5.0%." in tight_card[0].reason


def test_a_position_exactly_at_the_mae_threshold_decides():
    """The boundary, pinned: the threshold is a level the position may not close past,
    so touching it is past it. The comparison is against the trigger price the card
    prints (entry x (1 + pct/100)), never a re-derived ratio — see T15 for what the
    round trip through a ratio does to an exact boundary."""
    holdings, prices = loser(85.0)  # exactly -15% of a 100.00 entry
    assert len(decides(propose(holdings, [], make_ips(), "us", prices=prices))) == 1
    holdings, prices = loser(85.01)
    assert decides(propose(holdings, [], make_ips(), "us", prices=prices)) == []


def test_the_mae_rule_reads_no_setup_type():
    """A loss is a loss: the same drawdown decides under every setup_type and under
    none. The trend_add case is T41's shape — deep underwater, still above its MA50,
    silent until this card."""
    for setup in ("value_dip", "pullback_add", "trend_add", "other", None):
        holdings, prices = loser(60.0, setup_type=setup, invalidation_price=1.0)
        cards = propose(
            holdings, [], make_ips(), "us", prices=prices, ma50={"LOSER": 50.0}
        )
        assert len(decides(cards)) == 1, setup
        assert thesis_alerts(cards) == {}, setup  # no thesis rule fired: this is the MAE card alone


def test_positions_the_mae_rule_cannot_judge_are_named_not_dropped():
    """No entry_price, a non-positive one, or no price this session — none of the three
    can be judged, so none of the three gets a DECIDE, and all three are named on the
    same coverage card T5 already emits rather than on a second one."""
    holdings = [
        Holding(ticker="WATCHED", weight=0.05, score=0.5, entry_price=100.0),
        Holding(ticker="NOENTRY", weight=0.05, score=0.5),
        Holding(ticker="ZEROENTRY", weight=0.05, score=0.5, entry_price=0.0),
        # a trend_add so that *both* rules are stopped by the one missing price
        Holding(ticker="NOPRICE", weight=0.05, score=0.5, entry_price=100.0, setup_type="trend_add"),
    ]
    prices = {"WATCHED": 50.0, "NOENTRY": 50.0, "ZEROENTRY": 50.0}
    cards = propose(holdings, [], make_ips(), "us", prices=prices)

    assert [c.details["ticker"] for c in decides(cards)] == ["WATCHED"]
    gaps = [c for c in cards if c.details.get("unmonitored")]
    assert len(gaps) == 1
    # TASK-20: NOPRICE (a trend_add with an entry_price — a rule that could have run) is
    # dropped from the coverage line entirely and named on its own missing-price ALERT
    # instead (below).
    assert set(gaps[0].details["unmonitored"]) == {"NOENTRY", "ZEROENTRY"}
    assert gaps[0].details["partially_monitored"] == ["WATCHED"]  # judged on its loss only
    assert (
        "NOENTRY (no setup_type; no entry_price, so the loss from entry is not watched)"
        in gaps[0].reason
    )
    # 0.0 is not "unrecorded": the card says what it found rather than what it wishes for
    assert "ZEROENTRY (no setup_type; entry_price 0.0 is not a price," in gaps[0].reason
    assert "NOPRICE" not in gaps[0].reason

    missing = next(c for c in cards if c.details.get("missing") is not None)
    # PR39 R3: counted over all 4 holdings — WATCHED, NOENTRY and ZEROENTRY are priced,
    # only NOPRICE is not, regardless of any of the four having an entry_price/setup_type.
    assert missing.details == {"missing": ["NOPRICE"], "total": 4}
    assert missing.reason == (
        "Price data missing for 1 of 4 positions this session — no stop, trend or loss "
        "rule was compared for: NOPRICE. Their last ratcheted stops stay in force but "
        "were not checked today."
    )

    # one gate, both rules: a 0.0 entry reads as "not recorded" on the thesis card too,
    # and reaches details as None rather than as a price the run divided by (T43).
    zero = propose(
        [Holding(ticker="Z", weight=0.05, score=0.5, setup_type="trend_add", entry_price=0.0)],
        [], make_ips(), "us", prices={"Z": 90.0}, ma50={"Z": 100.0},
    )
    assert "entry price not recorded" in thesis_alerts(zero)["Z"].reason
    assert thesis_alerts(zero)["Z"].details["entry_price"] is None


def test_a_position_watched_only_by_the_mae_rule_is_not_called_unwatched():
    """The contradiction guard. Before T6 nothing watched a `setup_type: other`, and the
    coverage card said so. It is watched now, so it moves to the partly-watched group —
    one run must not claim both that a position is unwatched and that it must be decided
    on today."""
    holdings = [
        Holding(ticker="OPTOUT", weight=0.05, score=0.5, setup_type="other", entry_price=100.0),
        Holding(ticker="LEGACY", weight=0.05, score=0.5),
    ]
    cards = propose(holdings, [], make_ips(), "us", prices={"OPTOUT": 50.0, "LEGACY": 50.0})

    assert [c.details["ticker"] for c in decides(cards)] == ["OPTOUT"]
    gap = next(c for c in cards if c.details.get("unmonitored") or c.details.get("partially_monitored"))
    assert gap.details["unmonitored"] == ["LEGACY"]
    assert gap.details["partially_monitored"] == ["OPTOUT"]
    assert gap.reason.startswith("2 position(s) are not fully monitored.")  # both groups counted
    blanket, partly = gap.reason.split("Partly watched")
    assert "OPTOUT" not in blanket

    # and with nothing unwatched, the card is the partly-watched sentence alone
    only_partial = next(
        c for c in propose(holdings[:1], [], make_ips(), "us", prices={"OPTOUT": 50.0})
        if c.details.get("partially_monitored")
    )
    assert only_partial.reason == (
        "1 position(s) are not fully monitored. Partly watched: one of the two rules ran "
        "on each of these this session and the other could not — OPTOUT (setup_type 'other')."
    )


def test_a_breached_exit_level_is_an_exit_order_not_a_decision():
    """A position past the MAE threshold AND through the invalidation price it was opened
    with: the exit was written down in advance, so the run says execute it — one EXIT,
    first in the list, and no three-way DECIDE for the same ticker. With the level intact
    the MAE DECIDE still ships and quotes what monitoring concluded."""
    breached = [h for h in thesis_portfolio() if h.ticker == "DIP"]  # entry 100, invalidation 85
    cards = propose(breached, [], make_ips(), "us", prices={"DIP": 84.0}, ma50=MA50)
    assert [(c.action, c.sell) for c in cards if c.action in ("EXIT", "DECIDE")] == [("EXIT", "DIP")]
    assert cards[0].action == "EXIT"
    assert cards[0].reason.endswith("sell the whole position. Nothing to decide — execute it.")
    assert "### EXIT DIP" in cards[0].to_markdown()

    intact = [Holding(
        ticker="DIP", weight=0.05, score=0.2, setup_type="value_dip",
        entry_price=100.0, invalidation_price=70.0,
    )]
    cards = propose(intact, [], make_ips(), "us", prices={"DIP": 84.0}, ma50=MA50)
    assert thesis_alerts(cards) == {}
    assert decides(cards)[0].reason.endswith(
        " Monitoring checked DIP this run: it is a value_dip and its invalidation price "
        "of 70.00 is not breached — at 84.00."
    )


def test_a_pre_t3_portfolio_still_gets_no_cards_at_all():
    """No entry_price anywhere -> the MAE rule is not in use either, so the coverage
    card stays off exactly as it did before T6."""
    holdings = [Holding(ticker="OK", weight=0.05, score=0.5)]
    assert propose(holdings, [], make_ips(), "us", prices={"OK": 10.0}) == []


# --- PR #10 round 1 repairs ----------------------------------------------------


@pytest.mark.parametrize(
    "entry,level",
    [(6.60, 5.61), (9.00, 7.65), (13.00, 11.05), (18.00, 15.30), (3.40, 2.89), (100.00, 85.00),
     (0.20, 0.17), (0.60, 0.51)],  # sub-dollar, where a half-cent of slop is percentage points
)
def test_a_price_exactly_at_the_threshold_decides(entry, level):
    """R1: `entry x 0.85` lands a hair under the exact -15% price for most entries —
    6.60 gives 5.609999999999999 — so a position sitting exactly on its own threshold was
    silently held. The comparison is exact decimal arithmetic, so these all decide."""
    holdings, prices = loser(level, entry=entry)
    assert len(decides(propose(holdings, [], make_ips(), "us", prices=prices))) == 1, (
        f"{entry} -> {level} is exactly -15% from entry and must decide"
    )
    # and not by widening the rule: a cent above the level is short of it
    holdings, prices = loser(round(level + 0.01, 2), entry=entry)
    assert decides(propose(holdings, [], make_ips(), "us", prices=prices)) == []


def test_a_decided_incumbent_is_not_told_to_add_and_sold_in_the_same_run():
    """R4: the same position getting "add to it per the plan" and "sell it to fund NEW"
    from one run, with neither card mentioning the other. Selling is one of the three
    options, not a fourth — the SWAP card has to say which."""
    holdings = [
        Holding(ticker="LOSER", weight=0.05, theme="t", score=0.2, entry_price=100.0),
        Holding(ticker="OK", weight=0.05, score=0.9),
    ]
    cards = propose(
        holdings, [cand("NEW", 0.9)], make_ips(), "us",
        verdicts={"NEW": "buy"}, themes={"NEW": "t"}, prices={"LOSER": 70.0},
    )
    decide = decides(cards)[0]
    swap = next(c for c in cards if c.action == "SWAP")
    assert swap.sell == "LOSER"
    assert cards.index(decide) < cards.index(swap)  # "above" is true
    assert swap.reason.endswith(
        " LOSER is also -30.0% from its entry price and has a DECIDE card above: this "
        "SWAP is the 'kill it' option on that card, not a fourth one."
    )
    assert swap.details["incumbent_decided"] is True
    # and an incumbent nobody decided on says nothing of the sort
    plain = propose(
        [Holding(ticker="LOSER", weight=0.05, theme="t", score=0.2, entry_price=100.0),
         Holding(ticker="OK", weight=0.05, score=0.9)],
        [cand("NEW", 0.9)], make_ips(), "us",
        verdicts={"NEW": "buy"}, themes={"NEW": "t"}, prices={"LOSER": 95.0},
    )
    plain_swap = next(c for c in plain if c.action == "SWAP")
    assert "DECIDE" not in plain_swap.reason
    assert plain_swap.details["incumbent_decided"] is False


# --- PR #10 round 2 repair -----------------------------------------------------


@pytest.mark.parametrize(
    "entry,price,pct,loss",
    [
        (0.03, 0.030, -15, "+0.0%"),    # breakeven: the exact level is 0.0255
        (0.03, 0.029, -15, "-3.3%"),
        (0.10, 0.090, -15, "-10.0%"),
        (0.20, 0.180, -15, "-10.0%"),
        (1.10, 0.940, -15, "-14.5%"),   # exact level 0.935 — the cent above it is not past it
        (1.00, 0.670, -33.3, "-33.0%"),
    ],
)
def test_a_position_short_of_the_threshold_is_never_decided(entry, price, pct, loss):
    """R7: rounding the trigger *up* to the cent widened the rule by half a cent, which is
    a fixed absolute slop and therefore unbounded in percentage terms as the entry price
    falls — a position at breakeven was handed a card reading "+0.0% ... at or past your
    IPS max adverse excursion of -15.0%". The trigger may never be above the exact level."""
    ips = make_ips(**{"caps.max_adverse_excursion_pct": pct})
    holdings, prices = loser(price, entry=entry)
    cards = decides(propose(holdings, [], ips, "us", prices=prices))
    assert cards == [], f"{loss} is short of {pct}% and must not be decided"

    # the rule is still live at this entry: the next cent down is past the level
    holdings, prices = loser(round(price - 0.01, 2), entry=entry)
    assert len(decides(propose(holdings, [], ips, "us", prices=prices))) == 1


# --- PR #10 round 3 repair -----------------------------------------------------


@pytest.mark.parametrize(
    "entry,price,loss,fires",
    [
        # R8: the panel hands `propose` float64 closes, not prices a market printed —
        # providers/yf.py fetches with auto_adjust=True. A level rounded to any grid
        # cannot judge these, and every one of the first three is past the threshold.
        (3.77, 3.2044, "-15.003%", True),   # exact level 3.2045
        (1.10, 0.9349, "-15.009%", True),   # exact level 0.935
        (0.03, 0.0255, "-15.000%", True),   # exact level 0.0255 — sub-cent, and exactly on it
        (3.77, 3.2046, "-14.997%", False),
        (1.10, 0.9351, "-14.991%", False),
        (0.03, 0.0256, "-14.667%", False),
        # a hair *above* the level, not on it: 5.61 * (1 + 1e-15). Its loss is
        # -14.999999999999982%, so it is short of the threshold and must not fire —
        # making it fire needs a tolerance, which is the slop rounds 1-3 were about.
        (6.60, 5.610000000000001, "-15.000%", False),
        (6.60, 5.61, "-15.000%", True),     # the same level, exactly
    ],
)
def test_a_non_cent_price_is_judged_against_the_exact_level(entry, price, loss, fires):
    holdings, prices = loser(price, entry=entry)
    cards = decides(propose(holdings, [], make_ips(), "us", prices=prices))
    assert bool(cards) is fires, f"entry {entry}, price {price} ({loss} from entry)"


# --- book vol target (TASK-9) -----------------------------------------------


def test_book_vol_over_target_emits_one_scale_card():
    ips = make_ips(**{"caps.book_vol_target_pct": 15})
    cards = propose([], [], ips, "us", book_vol=24.0)
    scales = [c for c in cards if c.action == "SCALE"]
    assert len(scales) == 1
    card = scales[0]
    assert card.sell is None and card.buy is None
    assert "24.0" in card.reason
    assert "20" in card.reason
    assert "15" in card.reason
    assert "62%" in card.reason
    assert card.ips_clauses == ["caps.book_vol_target_pct"]
    assert card.details == {
        "book_vol_pct": 24.0, "target_pct": 15, "window": 20, "scale": 15 / 24.0,
    }


def test_book_vol_at_or_under_target_emits_no_scale_card():
    ips = make_ips(**{"caps.book_vol_target_pct": 15})
    cards = propose([], [], ips, "us", book_vol=12.0)
    assert [c for c in cards if c.action == "SCALE"] == []
    # exactly at target is not "exceeds" either
    cards = propose([], [], ips, "us", book_vol=15.0)
    assert [c for c in cards if c.action == "SCALE"] == []


def test_no_scale_card_when_target_unset_even_at_high_vol():
    ips = make_ips()  # book_vol_target_pct defaults to None
    cards = propose([], [], ips, "us", book_vol=40.0)
    assert [c for c in cards if c.action == "SCALE"] == []


def test_no_scale_card_when_book_vol_is_none():
    ips = make_ips(**{"caps.book_vol_target_pct": 15})
    cards = propose([], [], ips, "us", book_vol=None)
    assert [c for c in cards if c.action == "SCALE"] == []

# --- T7: position sizing -------------------------------------------------------
#
# A target weight is min(base position cap, percent-risk cap); inverse-vol parity is
# deliberately not here (backlog task-1 defers it). Each cap gets a test as the binding
# one, because a min() that silently always picks the same operand passes any single case.


def test_trim_card_states_a_target_weight_set_by_the_base_cap():
    holdings = [Holding(ticker="OVER", weight=0.30, score=0.5)]  # over the 25% hard cap
    ips = make_ips(**{"caps.position_pct": 8})

    trim = next(c for c in propose(holdings, [], ips, "us") if c.action == "TRIM")

    assert trim.details["target_weight"] == pytest.approx(0.08)
    assert trim.details["binding_cap"] == "caps.position_pct"
    assert "8.0%" in trim.reason
    assert "caps.position_pct" in trim.ips_clauses


def test_trim_target_weight_takes_the_percent_risk_cap_when_it_is_tighter():
    # 0.5% of NAV risked over a 100 -> 90 stop (10% of the entry price) sizes the
    # position at 5% of NAV, half the 10% base cap.
    holdings = [
        Holding(ticker="OVER", weight=0.30, score=0.5, entry_price=100.0, invalidation_price=90.0)
    ]
    ips = make_ips(**{"caps.position_pct": 10, "caps.risk_budget_pct": 0.5})

    trim = next(c for c in propose(holdings, [], ips, "us") if c.action == "TRIM")

    assert trim.details["target_weight"] == pytest.approx(0.05)
    assert trim.details["binding_cap"] == "caps.risk_budget_pct"
    assert "5.0%" in trim.reason
    assert "caps.risk_budget_pct" in trim.ips_clauses


def test_swap_card_names_the_percent_risk_cap_when_it_binds():
    holdings = [
        Holding(ticker="WEAK", weight=0.05, score=0.40, entry_price=100.0, invalidation_price=90.0)
    ]
    ips = make_ips(**{
        "turnover.hurdle": 0.15, "caps.position_pct": 10, "caps.risk_budget_pct": 0.5,
    })

    cards = propose(holdings, [cand("GOOD", 0.60)], ips, "us", verdicts={"GOOD": "buy"})

    swap = next(c for c in cards if c.action == "SWAP")
    assert swap.details["target_weight"] == pytest.approx(0.05)
    assert swap.details["binding_cap"] == "caps.risk_budget_pct"
    assert "5.0%" in swap.reason
    assert "caps.risk_budget_pct" in swap.ips_clauses


@pytest.mark.parametrize("invalidation", [100.0, 110.0])
def test_an_invalidation_at_or_above_entry_leaves_the_base_cap_binding(invalidation):
    # Not a stop: the entry-to-invalidation distance is zero or negative, which would
    # divide by zero or size the position negatively rather than cap it.
    holdings = [
        Holding(
            ticker="OVER", weight=0.30, score=0.5,
            entry_price=100.0, invalidation_price=invalidation,
        )
    ]
    ips = make_ips(**{"caps.position_pct": 10, "caps.risk_budget_pct": 0.5})

    trim = next(c for c in propose(holdings, [], ips, "us") if c.action == "TRIM")

    assert trim.details["target_weight"] == pytest.approx(0.10)
    assert trim.details["binding_cap"] == "caps.position_pct"


def test_theme_caps_override_replaces_theme_pct_for_the_named_theme_only():
    ips = make_ips()
    ips.caps.theme_caps = {"space": 15}  # tighter than the 20% theme_pct
    holdings = [
        Holding(ticker="SPCX", weight=0.16, theme="space", score=0.5),   # over its own 15% budget
        Holding(ticker="AAA", weight=0.16, theme="ai", score=0.5),      # under the 20% default
    ]
    cards = propose(holdings, [], ips, "us")
    alerts = [c for c in cards if c.action == "ALERT" and c.details.get("theme")]
    assert [c.details["theme"] for c in alerts] == ["space"]
    assert alerts[0].details["cap"] == 0.15 and alerts[0].ips_clauses == ["caps.theme_caps.space"]


# --- TASK-11: the ATR ratchet on invalidation_price ---------------------------
#
# One tape for all of them: a running high of 150.00 and an ATR14 of 5.00, so the
# default caps.trail_atr_mult of 3 puts the trail at 150 - 15 = 135.00.

TRAIL_HIGH = {"T": 150.0}
TRAIL_ATR = {"T": 5.0}


def ratchets(cards) -> list[ProposalCard]:
    return [c for c in cards if c.details.get("ratchet")]


def trailed(ticker: str, **kw) -> Holding:
    kw.setdefault("score", 0.5)
    return Holding(ticker=ticker, weight=0.05, entry_date="2026-01-05", **kw)


def test_a_trend_add_ratchets_its_stop_to_the_atr_trail():
    """#2, trend_add half: the trail applies with no 2R gate and with no recorded
    level to start from — a trend_add's stop is the trail."""
    holdings = [trailed("T", setup_type="trend_add", entry_price=100.0)]
    cards = propose(
        holdings, [], make_ips(), "us", prices={"T": 140.0}, ma50={"T": 120.0},
        running_high=TRAIL_HIGH, atr14=TRAIL_ATR,
    )
    move = ratchets(cards)
    assert len(move) == 1
    assert move[0].details["old_invalidation"] is None
    assert move[0].details["new_invalidation"] == pytest.approx(135.0)
    assert move[0].ips_clauses == ["caps.trail_atr_mult"]
    assert "135.00" in move[0].reason


def test_a_trend_add_below_its_trailed_stop_is_alerted():
    """DRAFT-28's missing drawdown trigger: the trend is intact against the MA50 and
    the position is still stopped, because the trail is above the MA."""
    holdings = [trailed("T", setup_type="trend_add", entry_price=100.0)]
    cards = propose(
        holdings, [], make_ips(), "us", prices={"T": 130.0}, ma50={"T": 120.0},
        running_high=TRAIL_HIGH, atr14=TRAIL_ATR,
    )
    breach = [c for c in cards if c.details.get("ticker") == "T" and not c.details.get("ratchet")]
    assert len(breach) == 1
    assert breach[0].details["invalidation_price"] == pytest.approx(135.0)
    assert "trailing stop" in breach[0].reason


def test_a_pullback_add_ratchets_only_once_the_running_high_clears_entry_plus_two_r():
    """#2, pullback_add half: entry 100 over a recorded 90 is R = 10, so the gate is
    120. A 115 high does not open it; a 150 high does."""
    holding = trailed("T", setup_type="pullback_add", entry_price=100.0, invalidation_price=90.0)
    below = propose(
        [holding], [], make_ips(), "us", prices={"T": 115.0},
        running_high={"T": 115.0}, atr14=TRAIL_ATR,
    )
    assert ratchets(below) == []

    cleared = propose(
        [holding], [], make_ips(), "us", prices={"T": 140.0},
        running_high=TRAIL_HIGH, atr14=TRAIL_ATR,
    )
    assert len(ratchets(cleared)) == 1
    assert ratchets(cleared)[0].details["old_invalidation"] == pytest.approx(90.0)
    assert ratchets(cleared)[0].details["new_invalidation"] == pytest.approx(135.0)


def test_the_ratchet_never_lowers_a_recorded_invalidation():
    """#2, the never-lower rule: the trail sits below the level the user recorded, so
    the recorded one stays live and nothing moves."""
    holdings = [trailed("T", setup_type="trend_add", entry_price=100.0, invalidation_price=140.0)]
    cards = propose(
        holdings, [], make_ips(), "us", prices={"T": 145.0}, ma50={"T": 120.0},
        running_high=TRAIL_HIGH, atr14=TRAIL_ATR,   # trail = 135.00, under the recorded 140
    )
    assert ratchets(cards) == []
    # and the recorded level is still the one being watched
    breached = propose(
        holdings, [], make_ips(), "us", prices={"T": 139.0}, ma50={"T": 120.0},
        running_high=TRAIL_HIGH, atr14=TRAIL_ATR,
    )
    stop = [c for c in breached if c.details.get("ticker") == "T"]
    assert len(stop) == 1
    assert stop[0].details["invalidation_price"] == pytest.approx(140.0)


def test_the_trail_multiple_is_read_from_the_ips():
    holdings = [trailed("T", setup_type="trend_add", entry_price=100.0)]
    cards = propose(
        holdings, [], make_ips(**{"caps.trail_atr_mult": 1}), "us",
        prices={"T": 146.0}, ma50={"T": 120.0}, running_high=TRAIL_HIGH, atr14=TRAIL_ATR,
    )
    assert ratchets(cards)[0].details["new_invalidation"] == pytest.approx(145.0)


def test_a_value_dip_and_an_other_never_ratchet():
    """The two setups the rule does not name keep the level the user recorded."""
    for setup in ("value_dip", "other", None):
        holdings = [trailed("T", setup_type=setup, entry_price=100.0, invalidation_price=90.0)]
        cards = propose(
            holdings, [], make_ips(), "us", prices={"T": 140.0}, ma50={"T": 120.0},
            running_high=TRAIL_HIGH, atr14=TRAIL_ATR,
        )
        assert ratchets(cards) == [], setup


def test_a_stopless_pullback_trails_and_exits_on_the_trail():
    """A pullback_add whose rating had no stop_loss had no rule watching it however far it
    fell. No recorded level -> it trails, no 2R gate;
    with no entry_date the trail starts from today's price and the ledger carries it."""
    held = trailed("T", setup_type="pullback_add", entry_price=100.0)
    move = ratchets(propose([held], [], make_ips(), "us", prices={"T": 140.0},
                            running_high=TRAIL_HIGH, atr14=TRAIL_ATR))
    assert [m.details["new_invalidation"] for m in move] == [pytest.approx(135.0)]

    undated = Holding(ticker="T", weight=0.05, score=0.5, setup_type="pullback_add")
    move = ratchets(propose([undated], [], make_ips(), "us", prices={"T": 140.0}, atr14=TRAIL_ATR))
    assert [m.details["new_invalidation"] for m in move] == [pytest.approx(125.0)]

    # the next run reads 125 back from the ledger: a close under it is an EXIT
    cards = propose([undated], [], make_ips(), "us", prices={"T": 110.0}, atr14=TRAIL_ATR,
                    last_stop={"T": 125.0})
    assert [c.sell for c in cards if c.action == "EXIT"] == ["T"]


def test_mae_decides_on_the_minimum_close_since_entry_after_a_recovery():
    """#4 (DRAFT-37): -25% then back to -5%. The excursion happened, so the card is
    still owed — and it names the low it measured, not the price on the screen."""
    holdings, prices = loser(95.0, entry=100.0, entry_date="2026-01-05")
    cards = propose(
        holdings, [], make_ips(), "us", prices=prices, min_close={"LOSER": 75.0},
    )
    assert len(decides(cards)) == 1
    card = decides(cards)[0]
    assert card.details["min_close"] == pytest.approx(75.0)
    assert card.details["drawdown"] == pytest.approx(-0.25)
    assert "-25.0%" in card.reason and "75.00" in card.reason
    # and a position whose worst close never reached the threshold still gets nothing
    assert decides(propose(
        holdings, [], make_ips(), "us", prices=prices, min_close={"LOSER": 90.0},
    )) == []


def test_the_ratchet_reads_back_the_stop_it_logged_and_never_lowers_it():
    """R1: run A trails to 140.50 off a 3.50 ATR14. Run B widens ATR14 to 10.00 under
    the same running high, so the trail *falls* — the live stop does not, and nothing
    is logged for a move that did not happen (R3)."""
    holdings = [trailed("T", setup_type="trend_add", entry_price=100.0, invalidation_price=90.0)]
    run_a = propose(
        holdings, [], make_ips(), "us", prices={"T": 145.0}, ma50={"T": 120.0},
        running_high={"T": 151.0}, atr14={"T": 3.5},
    )
    logged = ratchets(run_a)[0].details["new_invalidation"]
    assert logged == pytest.approx(140.5)

    run_b = propose(
        holdings, [], make_ips(), "us", prices={"T": 145.0}, ma50={"T": 120.0},
        running_high={"T": 151.0}, atr14={"T": 10.0}, last_stop={"T": logged},
    )
    assert ratchets(run_b) == []


def test_a_close_under_the_last_logged_stop_still_breaches():
    """R1: the breach check watches the level read back from the stop ledger, not the
    90.00 the user recorded — a 130.00 close under the logged 140.50 is a breach."""
    holdings = [trailed("T", setup_type="trend_add", entry_price=100.0, invalidation_price=90.0)]
    cards = propose(
        holdings, [], make_ips(), "us", prices={"T": 130.0}, ma50={"T": 120.0},
        running_high={"T": 151.0}, atr14={"T": 28.0}, last_stop={"T": 140.5},
    )
    breach = [c for c in cards if c.details.get("ticker") == "T" and not c.details.get("ratchet")]
    assert len(breach) == 1
    assert breach[0].details["invalidation_price"] == pytest.approx(140.5)
    assert "trailing stop" in breach[0].reason


# --- TASK-20: dedicated missing-price ALERT + exit-3-when-blind -----------------


def test_a_priceless_ruled_holding_gets_a_dedicated_missing_price_alert():
    """AC #1: a holding a rule could run on (a monitored setup_type or a usable
    entry_price) but with no session price is named on its own ALERT card, ahead of the
    coverage line — not folded into it, same voice as "NVDA has no setup_type" — and a
    holding with a price is untouched and not named on it."""
    holdings = [
        trailed("T", setup_type="trend_add", entry_price=100.0),  # priced — unaffected
        Holding(ticker="GAP1", weight=0.05, score=0.5, setup_type="value_dip", invalidation_price=80.0),
        Holding(ticker="GAP2", weight=0.05, score=0.5, entry_price=50.0),  # mae-only rule
    ]
    cards = propose(
        holdings, [], make_ips(), "us", prices={"T": 140.0}, ma50={"T": 120.0},
        running_high=TRAIL_HIGH, atr14=TRAIL_ATR,
    )
    missing = next(c for c in cards if c.details.get("missing") is not None)
    assert missing.action == "ALERT"
    assert missing.ips_clauses == []
    assert missing.details == {"missing": ["GAP1", "GAP2"], "total": 3}
    assert missing.reason == (
        "Price data missing for 2 of 3 positions this session — no stop, trend or loss "
        "rule was compared for: GAP1, GAP2. Their last ratcheted stops stay in force but "
        "were not checked today."
    )
    assert "T" not in missing.details["missing"]
    assert ratchets(cards)  # T has a price — its own ratchet still fires normally


def test_ratchet_and_monitoring_rules_skip_a_priceless_holding_even_with_trail_data():
    """AC #3: running_high/atr14/last_stop can be sitting there from an earlier fetch —
    or fed straight to `propose` the way this test does — while this session simply has
    no price for the ticker. The ratchet must not move on stale trail data with nothing
    to compare it to today ("last ratcheted stops stay in force" is the missing-price
    card's own promise), and the thesis/MAE rules must not fire either."""
    holdings = [trailed("T", setup_type="trend_add", entry_price=100.0)]
    cards = propose(
        holdings, [], make_ips(), "us",
        running_high=TRAIL_HIGH, atr14=TRAIL_ATR, last_stop={"T": 130.0},
        # task-20 R4: an explicit empty dict, not an omitted kwarg -> a panel WAS
        # fetched this session (a rate limit, say) and T just came back with no price,
        # distinct from a run that never attempted one at all.
        prices={},
    )
    assert ratchets(cards) == []
    assert decides(cards) == []
    assert not [c for c in cards if c.details.get("ticker") == "T"]  # no thesis ALERT either
    missing = next(c for c in cards if c.details.get("missing") is not None)
    assert missing.details == {"missing": ["T"], "total": 1}
    assert "no stop, trend or loss rule was compared for: T." in missing.reason


# --- PR #39 round 1 repairs (pr39.json) -----------------------------------------


def test_r1_a_priceless_holdings_other_gap_still_names_it_on_the_coverage_card():
    """R1: dropping a priceless ticker from the coverage line for *every* reason hides
    its other gaps. OTH (setup_type 'other') and SNAP (a trend_add with a
    snapshot_first_seen entry_date) each have a second, independent gap that has
    nothing to do with price — the coverage card must still name it. Only the
    "no price for this session" clause is suppressed, and P (priced, no other gap)
    stays off both cards."""
    holdings = [
        trailed("P", setup_type="trend_add", entry_price=100.0),
        Holding(ticker="OTH", weight=0.05, score=0.5, setup_type="other", entry_price=50.0),
        Holding(
            ticker="SNAP", weight=0.05, score=0.5, setup_type="trend_add",
            entry_price=50.0, entry_date="2026-01-05", entry_date_source="snapshot_first_seen",
        ),
    ]
    cards = propose(
        holdings, [], make_ips(), "us", prices={"P": 140.0}, ma50={"P": 120.0},
    )
    gaps = next(
        c for c in cards
        if c.action == "ALERT"
        and (c.details.get("unmonitored") or c.details.get("partially_monitored"))
    )
    named = set(gaps.details["unmonitored"]) | set(gaps.details["partially_monitored"])
    assert named == {"OTH", "SNAP"}
    oth_item = next(s for s in gaps.reason.split(". ") if "OTH" in s)
    snap_item = next(s for s in gaps.reason.split(". ") if "SNAP" in s)
    assert "setup_type 'other'" in oth_item and "no price for this session" not in oth_item
    assert (
        "entry date is a tracking start, not a fill" in snap_item
        and "no price for this session" not in snap_item
    )
    assert "P" not in named


def test_r2_propose_exits_3_when_a_fully_unpriced_book_monitors_nothing():
    """R2: a book where no holding is 'ruled' (no monitored setup_type, no entry_price)
    and every holding is unpriced must still count as blind — price coverage is
    counted over ALL holdings, not just the ones a rule could have run on."""
    holdings = [
        Holding(ticker="1103", weight=0.05, score=0.5, setup_type="other"),
        Holding(ticker="1104", weight=0.05, score=0.5),
    ]
    cards = propose(holdings, [], make_ips(), "us", prices={})
    missing = next(c for c in cards if c.details.get("missing") is not None)
    assert missing.details == {"missing": ["1103", "1104"], "total": 2}


def test_r2_propose_never_counts_an_empty_holdings_book_as_blind():
    """The other half of R2: an empty book has nothing to be blind about."""
    cards = propose([], [], make_ips(), "us", prices={})
    assert not [c for c in cards if c.details.get("missing") is not None]


def test_r3_the_coverage_denominator_is_the_holdings_count_not_the_ruled_count():
    """R3: M in "N of M positions" must be every holding, not only the ruled ones —
    a two-position book where one has no setup_type and no entry_price must not print
    "1 of 1"."""
    holdings = [
        trailed("TREND", setup_type="trend_add", entry_price=100.0, invalidation_price=90.0),
        Holding(ticker="OTH", weight=0.05, score=0.5, setup_type="other"),
    ]
    cards = propose(holdings, [], make_ips(), "us", prices={})
    missing = next(c for c in cards if c.details.get("missing") is not None)
    assert missing.details == {"missing": ["TREND", "OTH"], "total": 2}
    assert "Price data missing for 2 of 2 positions" in missing.reason

    holdings.append(trailed("PRICED", setup_type="trend_add", entry_price=100.0))
    cards = propose(
        holdings, [], make_ips(), "us", prices={"PRICED": 140.0}, ma50={"PRICED": 120.0},
    )
    missing = next(c for c in cards if c.details.get("missing") is not None)
    assert missing.details == {"missing": ["TREND", "OTH"], "total": 3}
    assert "Price data missing for 2 of 3 positions" in missing.reason


# --- TASK-16: a held Sell/Underweight rating is a veto, never an automatic swap -----


def rating_row(rating: str, **kw) -> dict:
    row = {
        "date": "2026-08-20", "market": "us", "ticker": "T", "rating": rating,
        "stop_loss": 42.0, "price_target": 55.0, "close": None,
        "source": "claude-session", "model": "claude-opus-4",
    }
    row.update(kw)
    return row


def test_a_held_sell_or_underweight_rating_gets_one_decide_card():
    """Acceptance #1: a Sell or Underweight rating on a held name (case-insensitive)
    gets exactly one DECIDE card quoting the rating, date, source, model and the
    report's own stop."""
    for rating in ("Sell", "Underweight", "sell", "UNDERWEIGHT"):
        holdings = [Holding(ticker="T", weight=0.05, score=0.5)]
        cards = decides(
            propose(
                holdings, [], make_ips(), "us",
                ratings_held={"T": rating_row(rating)},
            )
        )
        assert len(cards) == 1, rating
        card = cards[0]
        assert card.details["ticker"] == "T"
        assert card.details["rating"] == rating
        assert card.details["rating_date"] == "2026-08-20"
        assert card.details["source"] == "claude-session"
        assert card.details["model"] == "claude-opus-4"
        assert card.details["report_stop"] == 42.0
        assert card.details["kind"] == "rating"
        assert card.reason == (
            f"T's newest rating is {rating} (2026-08-20, claude-session/claude-opus-4): "
            "decide — kill it, rewrite the thesis, or hold with a written reason. "
            "The report's stop was 42.00."
        )


def test_a_held_hold_overweight_or_buy_rating_gets_no_decide_card():
    """Acceptance #1: Hold/Overweight/Buy is not a veto — nothing new."""
    for rating in ("Hold", "Overweight", "Buy", "hold"):
        holdings = [Holding(ticker="T", weight=0.05, score=0.5)]
        cards = propose(
            holdings, [], make_ips(), "us", ratings_held={"T": rating_row(rating)},
        )
        assert decides(cards) == [], rating


def test_a_held_name_with_no_rating_gets_no_decide_card():
    """Acceptance #1: no ledger rating for the ticker -> nothing, whether the dict is
    absent (default None) or simply has no entry for it."""
    holdings = [Holding(ticker="T", weight=0.05, score=0.5)]
    assert decides(propose(holdings, [], make_ips(), "us")) == []
    assert decides(propose(holdings, [], make_ips(), "us", ratings_held={})) == []


def test_the_rating_veto_reads_no_price():
    """A priceless holding still gets the rating DECIDE card (TASK-20's missing-price
    gap is a price problem; the rating veto never reads a price at all)."""
    holdings = [Holding(ticker="T", weight=0.05, score=0.5)]
    cards = propose(
        holdings, [], make_ips(), "us", prices={},
        ratings_held={"T": rating_row("Sell")},
    )
    assert len(decides(cards)) == 1


def test_a_challenger_that_clears_the_hurdle_still_swaps_on_the_score_gap_not_the_rating():
    """Acceptance #2: the rating veto never enters the swap hurdle or verdict floor —
    a challenger that clears the hurdle against a rated incumbent still produces a
    SWAP card that quotes the score gap, and the veto's own DECIDE card ships
    alongside it rather than blocking or altering the SWAP."""
    holdings = [
        Holding(ticker="LOSER", weight=0.05, theme="t", score=0.2),
        Holding(ticker="OK", weight=0.05, score=0.9),
    ]
    cards = propose(
        holdings, [cand("NEW", 0.9)], make_ips(), "us",
        verdicts={"NEW": "buy"}, themes={"NEW": "t"},
        ratings_held={"LOSER": rating_row("Underweight")},
    )
    swap = next(c for c in cards if c.action == "SWAP")
    assert swap.sell == "LOSER"
    assert swap.score_gap == pytest.approx(0.9 - 0.2)
    assert "a gap of" in swap.reason
    assert "newest rating" not in swap.reason

    decide = next(c for c in cards if c.action == "DECIDE" and c.details["ticker"] == "LOSER")
    assert "newest rating is Underweight" in decide.reason


def test_mae_and_rating_veto_fold_into_one_decide_card():
    """Acceptance #3: when MAE and the rating veto both fire on the same ticker in the
    same run, exactly one DECIDE card ships — the rating sentence folds into the MAE
    card rather than a second card."""
    holdings = [Holding(ticker="LOSER", weight=0.05, score=0.2, entry_price=100.0)]
    cards = decides(
        propose(
            holdings, [], make_ips(), "us", prices={"LOSER": 80.0},
            ratings_held={"LOSER": rating_row("Sell")},
        )
    )
    assert len(cards) == 1
    card = cards[0]
    assert card.details["kind"] == "mae+rating"
    assert card.details["rating"] == "Sell"
    assert card.details["drawdown"] == pytest.approx(-0.20)
    assert card.reason.startswith("LOSER is -20.0% from your entry price of 100.00")
    assert card.reason.endswith(
        "LOSER's newest rating is Sell (2026-08-20, claude-session/claude-opus-4): "
        "decide — kill it, rewrite the thesis, or hold with a written reason. The "
        "report's stop was 42.00."
    )


def test_ips_exclude_is_never_offered_as_a_swap():
    holdings = [Holding(ticker="AAA", weight=0.05, score=0.10)]
    challengers = [cand("XXX", 0.95), cand("YYY", 0.90)]
    ips = make_ips(**{"universe.exclude": ["xxx"]})
    swaps = [c for c in propose(holdings, challengers, ips, "us", verdicts={"XXX": "buy", "YYY": "buy"})
             if c.action == "SWAP"]
    assert [c.buy for c in swaps] == ["YYY"]
