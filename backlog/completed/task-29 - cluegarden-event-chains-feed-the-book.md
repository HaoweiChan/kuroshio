---
id: TASK-29
title: 'cluegarden event chains feed the book'
status: Done
assignee: []
created_date: '2026-12-05'
labels: []
dependencies: [TASK-28]
references: []
ordinal: 29000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
**Why.** cluegarden ingests 50–110 sources a day (tinboker episodes, hermes TradingAgents
reports), but none of it reaches the book unless someone hand-edits `~/.kuroshio/events.json`.
The money is in the second and third links of a chain: "AI may soon break encryption" →
post-quantum migration spend → cybersecurity vendors. By the time a podcast says it, the
first-order names have usually moved, while the second- and third-order names often have not.
This task builds a daily job that reads new sources, reasons event → mechanism → beneficiaries
and losers, saves the reasoning in cluegarden, and puts the names in front of the desk. Each
chain carries a falsifier and a horizon, so the desk can tell later whether chains work.

### 1. Detect (deterministic, no model)

`~/.kuroshio/bin/event-chains.sh` opens `~/.local/share/cluegarden/manifest.sqlite`
read-only (`mode=ro`). It lists revisions recorded since the cursor in
`~/.kuroshio/chains/cursor`, limited to tinboker `· summary_content` revisions (about one per
episode, ~7 a day) and hermes `…:news_report` sections. Raw transcript chunks are skipped,
because the summary already points into them. Each row gives revision id, title and
`available_at`. **Zero new rows → the job exits before any model call.**

### 2. Reason, save (one scheduled Claude Code run)

`claude -p --model opus` with a fixed prompt (`~/.kuroshio/bin/event-chains.prompt.md`) and
only the `cluegarden` and `kuroshio` MCP servers plus web search. The prompt receives the new
rows and the open chains, so it does not raise the same event twice. The run:

1. `read_source` each new row. Keep only events that are **new information** (a policy, a
   technical result, a supply shock, a guidance change) with a plausible US-equity chain. Drop
   price recaps and opinions. **At most 3 events per run.**
2. For each event: `research_context` / `find_passages` for prior coverage and opposing claims,
   plus a web search for the primary source. Sources it reads are persisted per cluegarden's
   rules (`stage_web_source` → `accept_web_source`).
3. Reason the chain: event → mechanism → 1st-order names (obvious, probably already moved) →
   2nd/3rd-order beneficiaries **and** losers. Each leg gets `side` (long/short), `order`
   (1/2/3) and one line of why. `kuroshio get_stock_data` supplies each leg's 5-day move, so a
   leg that has already run is marked as such and not presented as early.
4. Write a falsifier: an observable, dated fact that kills the chain ("no NIST/CISA PQC mandate
   or vendor guidance raise by 2027-01-31"). Pick a horizon (default 20 sessions).
5. `save_research`: host analysis with citations, `known_at` = now. The resulting `report_id`
   goes into the chain.
6. The final message is a JSON array of chains. The model never writes kuroshio files and
   never runs a shell.

**Why not `freeze_trading_analysis`.** It freezes absolute price conditions on *one*
instrument, against a market-snapshot manifest. A chain is a long/short basket judged
*relative to a benchmark*. Freezing each leg would add a snapshot and a manifest per ticker and
still not measure what we care about. The prospective record is the saved cluegarden report
(immutable, `known_at`-stamped) plus the chain row below, written before its horizon. Scoring
is deterministic, in kuroshio.

### 3. Record and reach the book (kuroshio, this PR)

- `kuroshio chains add --ledger DIR --events FILE < chains.json` validates each chain and
  appends it to `DIR/chains.jsonl`, stamping `entry` closes at `known_at` from the provider.
  It then upserts one event per chain into `events.json` by id, leaving hand-written events
  alone. Each such event is `{id, date, driver, tickers: legs, until: known_at + horizon}`.
  A malformed chain is rejected with a message and nothing is written.
- `book --events`: an event that carries `until` (asof ≤ until) also **nominates** its tickers
  that the book does not hold and that have no rating dated on or after the event.
  `needs_research.json` (row carries `event`) and the alloc.md / site list carry them with
  reason `event <id> (<date>)`. The rule is `chains.nominate`, shared with the job. Order: held reviews first, then event nominations, then unrated
  names by rank. Nominated names outside the screen get `rank: null`. An event without `until`
  (hand-written) behaves exactly as before, so a broad hand-written list does not flood the
  queue. **Weights, sleeves and stops do not change** (rule of 2026-11-10).
- `kuroshio chains score --ledger DIR` is deterministic and uses provider prices only. For each
  chain whose horizon has passed, it computes the mean of `side × (leg return − benchmark
  return)` over the 2nd/3rd-order legs from the `entry` close. A **hit** is a mean above 0.
  It prints each chain plus `n matured · hit rate · mean excess`. 1st-order legs are recorded
  but not scored, because they measure speed and the desk wants early calls. The falsifier
  text and date stay on the row for the human or model review.

Chain row:
`{id, known_at, event_date, driver, mechanism, report_id, falsifier, falsify_by,
benchmark: "SPY", horizon_days: 20, legs: [{ticker, side, order, why, moved_5d}],
entry: {ticker: close}}`.

### 4. Research the nominations (owner decision 2026-12-05: option B)

The owner chose B: *nominate and auto-research*. After `chains add`, the same job runs the
`research` skill (session mode, subscription) on **at most 2** nominated 2nd/3rd-order names a
day, newest chain first. It records each rating with `source="event-chain:<event id>"`, so the
owner can audit those rows or move them to `ratings.withheld.jsonl`. A withheld rating also
takes the name out of the queue. **The rating still gates entry** exactly as for any other name
(core: rating + stop; attack: Overweight/Buy, a stop, ≤21 days). The 2026-11-10 rule holds:
cluegarden output never sizes, voids or upsizes anything. The rejected alternative C (a capped
event sleeve without a rating) is to be revisited only after ≥20 matured chains with a hit rate
≥60% and positive mean excess from `chains score`.

### 5. When, model, cost

- **When:** cron, 05:40 CST Mon–Sat (originally planned as launchd `com.kuroshio.event-chains`; see the probe findings). That is after the US close
  and the evening tinboker drops, and 50 min before the 06:30 `daily-book.sh`, which then reads
  the fresh `events.json`. Monday's run covers weekend sources before Monday's US session.
- **Why launchd, not cron:** `claude -p` reads the subscription login from the login keychain,
  which a cron job cannot reliably reach. A LaunchAgent runs in the user's session. The script
  runs kuroshio from `~/.kuroshio/cron-main` (TCC, see the cron notes) and needs no git itself.
  The MCP servers start from their own venvs. Their reachability under launchd is the
  **probe**. If TCC blocks them, the fallback is a Claude desktop scheduled task with the same
  prompt.
- **Probe finding (2026-12-05):** the first launchd run hung 6h43m in `openat` before any model
  call. From a git cwd, `claude` opens the `projectPath`s of project-scoped plugin installs in
  `~/.claude/plugins/installed_plugins.json` (under `~/Documents`), and under launchd that
  TCC-protected open never returns. Bisected with one-turn runs: a non-git cwd or an isolated
  `CLAUDE_CONFIG_DIR` starts cleanly. The runner therefore uses `CLAUDE_CONFIG_DIR=~/.kuroshio/claude-headless`
  (no desktop plugins/hooks) and authenticates with a `claude setup-token` token read from
  `~/.kuroshio/secrets/claude-oauth-token` (0600; the CLI's own OAuth login had expired, and the
  login keychain is locked in remote sessions, so it can't hold an unattended secret). Each `claude`
  call is wrapped in `timeout` (45m chains, 90m research) so a hang can't outlive the morning.
- **Second probe finding (2026-12-05):** with `claude` fixed, the next hang was the venv python's
  own startup (`open` of `~/Documents/kuroshio/.venv/pyvenv.cfg`), under launchd and then cron
  alike: a background open under `~/Documents` waits on a consent dialog nobody sees. The job
  therefore touches nothing under `~/Documents`: `~/.kuroshio/venv-kuroshio` (editable on
  `cron-main`) runs kuroshio and its MCP server, `~/.kuroshio/venv-cluegarden` holds an installed
  copy of cluegarden for its MCP server (reinstall after cluegarden changes), and the schedule is a
  crontab line next to `daily-screen.sh` (the launchd plist is no longer used).
- **Model:** Opus (both steps; the research skill's analysts run on Sonnet subagents) via the owner's Claude subscription. No API key, **$0 marginal spend**, and
  `kuroshio research` (paid) is never called. Expected usage is ~10–20 summaries read and ≤3
  chains, about 200–400k tokens a day of plan usage for step 2 and roughly the same again for two
  research runs, capped with `--max-turns 80` / `150`. The log records each run's API-equivalent
  cost from `--output-format json` (not billed). If plan
  limits bite, `--model sonnet` is the knob.
- **Log:** `~/.kuroshio/logs/event-chains.log`. A failed run writes nothing and leaves the
  cursor where it was, so the next run retries the same rows.

Probe: `launchctl kickstart gui/$UID/com.kuroshio.event-chains` once, budget 1 run (~300k
tokens of subscription usage, $0 API); the log shows the MCP servers connected and either
"0 new sources" or ≥1 chain in `chains.jsonl` with a readable cluegarden `report_id`, and
`kuroshio book` on a fixture with that `events.json` lists the nominated names.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 `chains add` appends valid chains with entry closes, upserts their events (with `until`) into events.json, keeps hand-written events, and rejects a malformed chain writing nothing — tests.
- [ ] #2 an event with `until` ≥ asof nominates unheld, not-re-rated tickers into needs_research.json and alloc.md with reason `event <id>: …`; weights/sleeves/stops equal the run without it — a test.
- [ ] #3 an event without `until`, past its `until`, or a name rated on/after the event adds no nomination — tests.
- [ ] #4 `chains score` reports hit and mean excess on matured chains only, 2nd/3rd-order legs only — a test on fixed prices.
- [ ] #5 the research skill tags event-nominated ratings `source="event-chain:<id>"`.
- [ ] #6 the scheduled job (cron), script and prompt live under `~/.kuroshio` (not in the repo); the repo documents the interface only, with no local paths or holdings.
<!-- AC:END -->
