# Kuroshio Book research SOP v2.1

**Scope** — One TW or US cash-equity Book per snapshot, with the same research policy for both.
The owner-approved policy governs research. The command always emits `research_only: true`,
`actionable: false` and `orders: []`. It has no execution mode.

Keep [the existing Book and proposal workflow](../README.md) in place pending actual adapter
integration and staging validation. Never pass this report to `book`, `propose`, reconciliation,
a broker, or a scheduled job. This command does no fetching, ledger writes or account discovery.

## Run one review

From the repository root, use the [synthetic snapshot](../examples/book-sop.json).

```sh
kuroshio book-sop --input examples/book-sop.json
python -m kuroshio.cli book-sop --input - --out review.json < examples/book-sop.json
```

The example has 120,000 of spot NAV, 20,000 locked and a 10,000 reserve. The managed base
is 90,000. The single research target weighs 3.375% of that base and 2.53125% of account NAV.
The remaining 96.625% of managed capital stays in cash.

Input and output are UTF-8 JSON. Use `-` for stdin or stdout. Output defaults to stdout.
File output requires an existing parent directory and uses a same-directory temporary file
and atomic replacement. A malformed snapshot, duplicate JSON key, invalid account, ambiguous
inventory, or I/O failure exits 2 with a diagnostic on stderr. A previous output file can
therefore belong to an older run. Check exit status and `asof` before reading it.
Exit 0 means the review completed, including any abstentions or portfolio blockers.

## 1. Establish the account boundary

The adapter supplies `market` (`tw` or `us`), `asof`, and the latest fully closed trading
session `completed_session` on or before that date. All dates use local market calendar
dates in `YYYY-MM-DD`. Use separate inputs and outputs per market. The command neither
guesses the session from the clock nor resolves accounts from symbols or filenames.

- `account.market` must match. Supply `currency` as `TWD` for TW or `USD` for US.
  `identity_verified`, `spot_only` and `reserve_verified` must each be JSON true.
  The adapter verifies the intended account privately. Supply no identity strings or credentials.
- `account.nav` is **N**, gross spot NAV before reserve. This implementation accepts only
  fully reconciled snapshots where N equals gross `settled_cash` plus all spot position
  marks. Unsettled receivables, borrowing, and other unreconciled balances require a future
  adapter. Do not force a balance by changing cash.
- `account.positions` contains one positive `market_value` per `symbol`. Each unlocked position
  also needs `sleeve` (`core` or `attack`) and a matching risk record. Existing positions are
  determined solely by this inventory.
- Provide the owner's complete per-market `locked_symbols` list privately on every run.
  An explicit empty list means no locks. Each lock needs a mark. The adapter must also
  exclude locks **before** collecting research, ranking, and forming risk clusters. The
  command normalizes case and TW exchange suffixes, then ignores locked candidate and
  risk records. Locked marks appear only in account reporting. They consume no slots,
  evidence reviews, concentration budgets or stress budgets.
- `account.futures_reserve` is **R**, separately verified and still included in gross cash
  when funded. Explicit zero also requires verification. TW futures equity, margin balances,
  collateral already transferred and derivatives P&L stay in a separate inventory. Never
  add futures assets to spot NAV or reserve the same transfer twice.

| Quantity | Calculation | Use |
| --- | --- | --- |
| X | Sum of locked spot marks | NAV only |
| U | N − X | Unlocked capital before reserve |
| M | max(0, U − R) | Sole sizing, concentration and stress denominator |
| Account weight | Mark / N | Account display, including locks |
| Target account weight | Target managed weight × M / N | Comparison only |

A change in a locked mark with the same change in N leaves M and all managed weights
invariant. R enters the calculation once. Gross managed usage already includes unlocked
holdings, so the cash constraint also respects available settled cash without another
reserve deduction. M of zero blocks sizing. If current holdings exceed a cap, report the
breach and block additions. Existing exposures can exceed limits in the report until reviewed.

## 2. Admit evidence before ranking

Use one `candidates` row per canonical symbol. Duplicate candidates abstain together, even
across sleeves. Duplicate positions or ambiguous normalized risk records invalidate a snapshot.
Every row receives a reason. A missing target never means zero shares.

| Disposition | Existing holding | No holding |
| --- | --- | --- |
| Veto, Underweight, Sell | Reduction review | Abstain |
| Hold | Retain only, no increase | Abstain |
| Watch, Abstain, missing or invalid admission data | Review without adding | Abstain |
| Overweight | Evaluate increase under the full entry contract | Evaluate entry |

Only `Overweight` with explicit `veto: false` can add risk. Require a nonempty `reason`,
`rated_on ≤ asof ≤ valid_until`, one sleeve, and an explicit positive integer `rank`.
Process qualified candidates by ascending rank, then canonical symbol for ties. Display
decisions by symbol. No score, rating or rank supplies conviction. The adapter must provide
`q` as 0.50, 0.75 or 1.00.

Require a `primary` record and independent `corroboration`. Both need a `source` reference and
an `evidence_cluster` identifying the underlying origin. Two reports repeating one release
share an origin. Both source and origin must differ after whitespace and case normalization.
Independently document each gate with `{"pass": true, "evidence": "specific reference"}`.

| Gate | Required review |
| --- | --- |
| `quality` | Primary operating and financial evidence supporting the thesis |
| `valuation` | Dated valuation work, assumptions and downside supporting the price assessment |
| `portfolio` | Portfolio fit, existing exposures and incremental risk |

No gate overrides another. A price, technical signal or composite score cannot substitute
for valuation evidence. The command checks references and flags. A reviewer must verify
the underlying work, source independence and freshness before providing them.

**Attack** also needs q ≥ 0.75, `fresh: true` for the Overweight call, a named `catalyst`,
`asof ≤ catalyst_date ≤ deadline`, an unbreached structural stop, `trend_session` equal to
`completed_session`, and true `trend_pass`, `blackout_clear` and `liquidity_verified`.
The adapter checks the earnings blackout, trading calendar and available liquidity.
A passed event requires fresh review. Use identical requirements for every top-up.

## 3. Size and constrain research targets

The `risk` object maps symbols to explicit adapter inputs. Require `leverage` equal to 1,
a sector (use the single label `unknown` for unclassified exposures), and a verified
correlation cluster with a nonempty `cluster` and `cluster_verified: true`. The adapter
must validate coverage and correlation methodology. Never substitute ticker, industry,
evidence origin or a fabricated correlation for a missing risk cluster.

Supply annualized volatility `annual_vol`, model floors `vol_floor` and `stress_floor`,
pre-gap downside fraction `downside` and incremental `gap`. All are positive except gap
may explicitly be zero. For Attack supply `price` and `structural_stop` in the same units.
For Core a supplied stop requires price too. A price at or below stop triggers review.
No stop or price target is generated.

```text
sigma = max(annual_vol, vol_floor)
stress = max(downside, 1 − structural_stop / price)  when a stop is supplied
stress = downside                                    otherwise
D = max(stress_floor, stress + gap)                  required 0 < D ≤ 1
Core   w = min(0.08, q × min(0.016 / sigma, 0.015 / D))
Attack w = min(0.05, q × 0.0045 / D)
stress loss = w × D
```

Use fractions of M. Supply JSON numbers, never numeric strings, booleans, NaN or infinities.
For safe arithmetic the adapter contract limits nonzero numeric amounts and fractions
to 19 significant digits and decimal exponents from −18 through +18 after normalization.
Ranks must be positive integers up to 2⁵³ − 1. Cash and reserve may be zero.

| Budget | Core | Attack | Across both sleeves |
| --- | ---: | ---: | --- |
| Names | 15 | 3 | One sleeve per name |
| Single weight | 8% | 5% | No leverage |
| Aggregate weight | 75% | 15% | At least 10% cash |
| Single stress loss | 1.5% | 0.45% | Charge full downside with gap |
| Aggregate stress loss | 12% | 1.2% | 3.6% per risk cluster |
| Concentration | | | 30% per sector, 10% total unknown sector, 20% per risk cluster |

Charge unlocked inventory first, including unrated holdings. Missing inventory risk blocks
new targets and suppresses incomplete usage totals. Hard stop or cap breaches take precedence
over Hold and routine rebalancing. Check every qualified target against remaining slots,
weight and loss budgets. Charge only an increase above the existing weight. When already
at or above the model, show the model for review and keep the full current exposure in
usage. Never free capital from an assumed sale, normalize weights upward or fill empty slots
just to invest cash.

`decisions` separates `research_target`, `hold_existing`, `review`, `reduce_review` and
`abstain`. A research target describes the whole modeled position. `managed_usage` and
`cash_weight` describe the inventory plus hypothetical increases. Inspect `blockers` and
each `reason` even when the command succeeds.

## 4. Operating procedure and implementation limits

The command evaluates one snapshot. The following controls remain manual or require
future adapters and staging. **Actionability stays disabled.**

- **Daily** — Monitor catalysts, deadlines, earnings, thesis breaks and stops. A hard
  risk exit takes precedence over the routine schedule, costs and no-trade bands.
  Escalate for human review. This evaluator checks only supplied point-in-time prices,
  without historical stop tracking, alerts or automatic exits.
- **Weekly** — Revalidate evidence and ratings, review new events, stale data, liquidity,
  correlations and cap breaches. Escalate vetoes and reductions separately.
- **Monthly** — Review routine rebalancing. Compare drift against a documented no-trade
  band that accounts for spread, slippage, fees, taxes, minimum charges and tradable
  increments. Defer routine changes inside the band or without verified net benefit.
  Band calibration, cost calculations and scheduling are unimplemented.
- **Attack references only** — With verified entry and initial structural stop, one
  trade-risk unit is entry minus that stop, distinct from the futures reserve. At +1R
  review trailing protection. At +2R review a one-third partial reduction. These are
  monitoring references only. The CLI computes no trailing levels, targets or quantities.

| Future adapter | Verification before staging |
| --- | --- |
| TW | TWD spot and futures segregation, transaction tax, broker fees and minimums, board and odd lots, settlement calendar and available cash |
| US | USD account scope, broker fees and applicable sale charges, minimums, whole or supported fractional units, settlement calendar and available cash |
| Both | Private account and lock mapping, marks, evidence provenance, model floors, cluster validation, completed sessions, blackout, liquidity, cost bands and hard-risk history |

Validate each adapter against reconciled snapshots in staging, including lock invariance,
reserve treatment and zero trade output, before considering changes to the legacy workflow.
The [offline tests](../tests/test_book_sop.py) exercise synthetic inputs only.
