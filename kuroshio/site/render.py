"""`kuroshio site` — a static tree for one book directory and one report tree.

Page types share the design system `docs/index.html` uses (`style.css`, shipped as
package data next to this module and asserted byte-identical to the docs copy by
tests/test_site.py, plus `site.css` for what only the generated pages need):

* `index.html`    — the book: stats, holdings, concentration + IPS, propose cards, the cuts
* `alloc.html`    — the book in money on the NAV the positions file carried
* `track.html`    — the raw-return record of every saved book (when `track.json` is there)
* `methodology.html` — the owner's own methodology document (`--methodology`), rendered as is
* `reports.html`  — every research report, newest first
* `reports/<TICKER>/<date>.html` — one report

Every page is written once per language: the book's language at the root, each other one under
`<lang>/` with the same layout, and a header toggle on each page links to its counterpart.

Relative links only, so the tree works over `file://`, any static server, or a mount. The
build happens in a sibling `<out>.new-*` directory of its own and is swapped in at the end, so a server
never sees a half-written tree. No user data is read from anywhere but the two input
directories, and nothing is written outside `out_dir`.
"""

from __future__ import annotations

import datetime as dt
import html
import json
import re
import shutil
import tempfile
from importlib import resources
from pathlib import Path

from kuroshio.site import webapp
from kuroshio.site.labels import LABELS, labels
from kuroshio.site.overview import overview

GITHUB = "https://github.com/HaoweiChan/kuroshio"
RATINGS = ("Buy", "Overweight", "Hold", "Underweight", "Sell")


def _script(name: str) -> str:
    return "<script>" + resources.files("kuroshio.site").joinpath(name).read_text() + "</script>"


TRACK_JS = r"""
<script>
function trackDraw(box){
  const D = JSON.parse(box.dataset.series), L = JSON.parse(box.dataset.lines);
  const on = new Set([...box.querySelectorAll('.chip[aria-pressed=true]')].map(b => b.dataset.k));
  const host = box.querySelector('.tc-plot'), NS = 'http://www.w3.org/2000/svg';
  const W = host.clientWidth || 720, H = W < 520 ? 250 : 340, m = {l: 50, r: 42, t: 12, b: 28};
  const shown = L.filter(l => on.has(l.k));
  const vals = [0];
  shown.forEach(l => D.forEach(d => d[l.k] != null && vals.push(d[l.k] * 100)));
  const vmin = Math.min(...vals), vmax = Math.max(...vals);
  const step = [1, 2, 5, 10, 20, 25, 50, 100].find(s => (vmax - vmin) / s <= 6) || 100;
  const lo = Math.floor(vmin / step) * step, hi = Math.ceil(vmax / step) * step;
  const T = D.map(d => Date.parse(d.date)), t0 = T[0], t1 = T[T.length - 1];
  const x = t => m.l + (t - t0) / ((t1 - t0) || 1) * (W - m.l - m.r);
  const y = v => m.t + (hi - v) / ((hi - lo) || 1) * (H - m.t - m.b);
  const pct = v => (v >= 0 ? '+' : '-') + Math.abs(v).toFixed(1) + '%';
  const css = 'font:11px var(--mono)';
  let s = '';
  for (let v = lo; v <= hi + 1e-9; v += step) {
    s += `<line x1="${m.l}" x2="${W - m.r}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)" ` +
         `stroke-width="${v === 0 ? 1.5 : 1}" ${v === 0 ? '' : 'stroke-dasharray="2 4"'}/>` +
         `<text x="${m.l - 8}" y="${y(v) + 4}" text-anchor="end" fill="var(--muted)" style="${css}">` +
         `${v > 0 ? '+' : ''}${v}%</text>`;
  }
  const days = (t1 - t0) / 864e5;
  const long = days > 300;
  const ticks = Math.max(1, Math.min(days, Math.floor((W - m.l - m.r) / (long ? 96 : 64))));
  for (let i = 0; i <= ticks; i++) {
    const t = t0 + Math.round(i * days / ticks) * 864e5;
    const iso = new Date(t).toISOString().slice(0, 10);
    s += `<line x1="${x(t)}" x2="${x(t)}" y1="${H - m.b}" y2="${H - m.b + 4}" stroke="var(--muted)"/>` +
         `<text x="${x(t)}" y="${H - 8}" text-anchor="middle" fill="var(--muted)" style="${css}">` +
         `${long ? iso : iso.slice(5)}</text>`;
  }
  [...shown].reverse().forEach(l => {  // book last, so it sits on top
    const pts = D.map((d, i) => d[l.k] == null ? null : `${x(T[i]).toFixed(1)},${y(d[l.k] * 100).toFixed(1)}`)
      .filter(Boolean);
    s += `<polyline fill="none" stroke="${l.color}" stroke-width="${l.k === 'book' ? 2.5 : 1.75}" ` +
         `stroke-linejoin="round" stroke-linecap="round" ${l.dash ? `stroke-dasharray="${l.dash}"` : ''} ` +
         `points="${pts.join(' ')}"/>`;
    const e = pts[pts.length - 1];
    if (e) s += `<circle cx="${e.split(',')[0]}" cy="${e.split(',')[1]}" r="3.5" fill="${l.color}"/>`;
  });
  host.innerHTML = `<svg width="${W}" height="${H}" role="img" aria-label="${box.dataset.label}">${s}` +
    `<line class="xh" y1="${m.t}" y2="${H - m.b}" stroke="var(--muted)" style="display:none"/>` +
    `<g class="dots"></g><rect x="${m.l}" y="${m.t}" width="${W - m.l - m.r}" height="${H - m.t - m.b}" ` +
    `fill="transparent" style="touch-action:pan-y"/></svg><div class="tc-tip" style="display:none"></div>`;
  const svg = host.firstChild, xh = svg.querySelector('.xh'), dots = svg.querySelector('.dots');
  const tip = host.querySelector('.tc-tip');
  const hide = () => { xh.style.display = tip.style.display = 'none'; dots.innerHTML = ''; };
  svg.querySelector('rect').addEventListener('pointermove', ev => {
    const px = ev.clientX - svg.getBoundingClientRect().left;
    let i = 0;
    T.forEach((t, j) => { if (Math.abs(x(t) - px) < Math.abs(x(T[i]) - px)) i = j; });
    const d = D[i], rows = shown.filter(l => d[l.k] != null).sort((a, b) => d[b.k] - d[a.k]);
    xh.setAttribute('x1', x(T[i])); xh.setAttribute('x2', x(T[i])); xh.style.display = '';
    dots.innerHTML = rows.map(l => `<circle cx="${x(T[i])}" cy="${y(d[l.k] * 100)}" r="4" ` +
      `fill="${l.color}" stroke="var(--panel)" stroke-width="1.5"/>`).join('');
    tip.innerHTML = `<b>${d.date}</b>` + rows.map(l => `<div><i style="background:${l.color}"></i>` +
      `<span>${l.label.replaceAll('&', '&amp;').replaceAll('<', '&lt;')}</span>` +
      `<b>${pct(d[l.k] * 100)}</b></div>`).join('');
    tip.style.display = '';
    const w = tip.offsetWidth;
    const right = x(T[i]) + 14;
    tip.style.left = Math.max(0, right + w > W ? x(T[i]) - 14 - w : right) + 'px';
  });
  svg.querySelector('rect').addEventListener('pointerleave', hide);
}
function trackToggle(btn){
  btn.setAttribute('aria-pressed', btn.getAttribute('aria-pressed') === 'true' ? 'false' : 'true');
  trackDraw(btn.closest('.trackchart'));
}
document.querySelectorAll('.trackchart').forEach(box => {
  let w = 0;
  new ResizeObserver(() => {
    const n = box.querySelector('.tc-plot').clientWidth;
    if (n !== w) { w = n; trackDraw(box); }
  }).observe(box);
});
</script>"""

REPORT_JS = """
<script>
function showTab(btn, id){
  const page = btn.closest('.report');
  page.querySelectorAll('.tab-btn').forEach(b => {
    b.classList.toggle('active', b === btn);
    b.setAttribute('aria-pressed', b === btn);
  });
  page.querySelectorAll('.tab-body').forEach(s => s.classList.toggle('on', s.dataset.tab === id));
}
function toggleCard(btn){
  const off = btn.closest('.report-card').classList.toggle('collapsed');
  btn.setAttribute('aria-expanded', !off);
  btn.querySelector('.chev').textContent = off ? '\u2192' : '\u2193';
}
</script>"""
# the report tree `kuroshio research` writes, in reading order: the coverage grid is this list
ROLES = (
    ("market", "1_analysts/market.md"),
    ("sentiment", "1_analysts/sentiment.md"),
    ("news", "1_analysts/news.md"),
    ("fundamentals", "1_analysts/fundamentals.md"),
    ("bull", "2_research/bull.md"),
    ("bear", "2_research/bear.md"),
    ("manager", "2_research/manager.md"),
    ("trader", "3_trading/trader.md"),
    ("aggressive", "4_risk/aggressive.md"),
    ("neutral", "4_risk/neutral.md"),
    ("conservative", "4_risk/conservative.md"),
    ("decision", "5_portfolio/decision.md"),
)
TONE = {"Buy": "tone-buy", "Overweight": "tone-buy", "Hold": "tone-hold",
        "Underweight": "tone-sell", "Sell": "tone-sell"}

esc = html.escape


def _css() -> str:
    files = resources.files("kuroshio.site")
    return (files.joinpath("style.css").read_text() + files.joinpath("site.css").read_text()
            + webapp.ASSETS.joinpath("install.css").read_text())


def _logo() -> str:
    """The brand mark, byte-identical to docs/logo.svg (tests/test_site.py asserts it)."""
    return resources.files("kuroshio.site").joinpath("logo.svg").read_text()


def _markdown(text: str) -> str:
    try:
        import markdown
    except ImportError as exc:  # one optional dependency, one clear hint
        raise SystemExit(
            'error: `kuroshio site` renders markdown reports. Run: pip install "kuroshio[site]"'
        ) from exc
    return markdown.markdown(text, extensions=["tables", "fenced_code"])


def _pct(x, sign: bool = False, na: str = "n/a") -> str:
    if x is None:
        return na
    return f"{x:+.0%}" if sign else f"{x:.1%}"


def _money(x, na: str = "n/a") -> str:
    return f"{x:,.2f}" if x is not None else na


def _flag(rating: str) -> str:
    cls = rating if rating in RATINGS else "na"
    return f"<span class='flag {esc(cls)}'>{esc(rating)}</span>"


def _kv_panel(title: str, items: list[tuple[str, str]]) -> str:
    rows = "".join(f"<div class='kv'><span>{esc(k)}</span><span>{v}</span></div>" for k, v in items)
    return f"<div class='panel'><h4>{esc(title)}</h4>{rows}</div>"


def _chips(values: list[tuple[str, str]], attr: str) -> str:
    return "".join(
        f"<button class='chip tab' aria-pressed='{'true' if v == 'all' else 'false'}' "
        f"data-v='{esc(v)}' onclick=\"chipFilter(this,'{attr}')\">{esc(label)}</button>"
        for v, label in values
    )


def _section(kicker: str, title: str, lede: str, inner: str) -> str:
    kick = f" aria-label='{esc(kicker)}'" if kicker else ""
    return (
        f"<section{kick}><div class='sec-head'>"
        f"<h2>{esc(title)}</h2><p>{esc(lede)}</p></div>{inner}</section>"
    )


def _shell(title: str, body: str, css: str, lb: dict, depth: int = 0, active: str = "",
           page: str = "index.html", tree: tuple[str, str] = ("", ""),
           pages: set[str] | None = None) -> str:
    """`depth` is the page's depth in its language tree; `tree` is (this tree's dir, the other
    language's dir), "" meaning the site root, and `page` its path in the tree for the toggle."""
    here, there = tree
    up = "../" * depth
    site = up + ("../" if here else "")  # the site root: logo.svg, and the other language's tree
    switch = f"<a class='lang' href='{site}{there + '/' if there else ''}{page}'>{esc(lb['lang_switch'])}</a>"
    nav = "".join(
        f"<a href='{up}{href}' class='{'on' if key == active else ''}'>{esc(lb[label])}</a>"
        for key, href, label in (
            ("book", "index.html", "book_page_title"),
            ("alloc", "alloc.html", "nav_page_title"),
            ("track", "track.html", "track_page_title"),
            ("reports", "reports.html", "reports_page_title"),
            ("method", "methodology.html", "methodology_page_title"),
        ) if pages is None or href in pages
    )
    when = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    return (
        f"<!doctype html><html lang='{lb['html_lang']}'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<title>{esc(title)}</title><link rel='icon' href='{site}logo.svg'>"
        f"{webapp.head(site)}<style>{css}</style></head>"
        f"<body data-page='{active}' data-empty='{esc(lb['no_match'])}'>"
        f"<header><div class='wrap'><a class='brand' href='{up}index.html'>"
        f"<img src='{site}logo.svg' alt=''>Kuroshio</a>"
        f"<nav>{nav}</nav>{webapp.install(lb, switch)}</div></header>"
        f"<div class='wrap'>{body}</div>"
        f"<footer><div class='wrap'><a href='{GITHUB}'>GitHub ↗</a><p>{esc(lb['disclaimer'])}</p>"
        f"<p class='disc'>{esc(lb['generated'].format(when=when))}</p></div></footer>"
        f"{_script('site.js')}</body></html>"
    )


# --- reports ------------------------------------------------------------------


def _decision_meta(report_dir: Path) -> dict:
    """The PM decision fields `kuroshio research` writes, or {} when there is no decision."""
    path = report_dir / "5_portfolio" / "decision.md"
    if not path.exists():
        return {}
    text = path.read_text()

    def grab(pattern: str) -> str | None:
        m = re.search(pattern, text)
        return m.group(1).strip() if m else None

    return {
        "rating": grab(r"\*\*Rating\*\*:\s*(\w+)"),
        "stop": grab(r"\*\*Stop Loss\*\*:\s*([\d.]+)"),
        "target": grab(r"\*\*Price Target\*\*:\s*([\d.]+)"),
        "market": grab(r"\*\*Market:\*\*\s*([^·\n]+)"),
        "close": grab(r"Last close:\*\*\s*\$([\d.,]+)"),
        "earnings": grab(r"Next earnings:\*\*\s*([^·\n]+)"),
        "risk": grab(r"\*\*Risk\*\*:\s*(.+)"),
        "summary": grab(r"\*\*Executive Summary\*\*:\s*(.+)"),
    }


def _collect_reports(reports_dir: Path | None) -> dict[str, list[tuple[str, dict]]]:
    """{ticker: [(date, meta), ...]} newest first, over `<reports>/<TICKER>/<date>/`."""
    found: dict[str, list[tuple[str, dict]]] = {}
    for complete in sorted((reports_dir or Path("/nonexistent")).glob("*/*/complete_report.md")):
        ticker, date = complete.parent.parent.name, complete.parent.name
        found.setdefault(ticker, []).append((date, _decision_meta(complete.parent)))
    for lst in found.values():
        lst.sort(reverse=True)
    return found


# --- pages --------------------------------------------------------------------


def _book_page(book: dict, propose: str, lb: dict, link, hero: str) -> str:
    holdings = [dict(x, sleeve="attack") for x in book["attack"]]
    holdings += [dict(x, sleeve=x.get("sleeve", "core")) for x in book["core"]]
    alloc = book.get("alloc") or {}
    lock_w = sum(x["weight"] for x in book["locked"])
    stats = [
        (f"{alloc['nav']:,.0f}" if alloc.get("nav") else lb["na"], lb["sizing_nav"]),
        (f"{book['gross']:.1%}", lb["gross_capital"] if "exposure" in book else lb["gross"]),
        *([(f"{book['exposure']:.1%}", lb["exposure"])] if "exposure" in book else []),
        (f"{book['cash']:.1%}", lb["cash"]),
        (str(len(holdings) + len(book["locked"])), lb["book_names"]),
        (f"{lock_w:.1%}", lb["locked_weight"]),
    ]

    rows = []
    for x in holdings:
        e, s, tg = x["entry"], x.get("stop"), x.get("target")
        stop_d = (s - e) / e if s else None
        rr = (tg - e) / (e - s) if s and tg and e > s else None
        cls = "flag hi" if x["sleeve"] == "attack" else "flag"
        vehicle = f" <small class='flag'>2x {esc(x['vehicle'])}</small>" if x.get("vehicle") else ""
        exposure = (f" <small>{esc(lb['exposure'])}: {x['exposure']:.1%}</small>"
                    if x.get("vehicle") else "")
        rows.append(
            f"<tr data-sleeve='{esc(x['sleeve'])}'><td>{x['rank']}</td>"
            f"<td class='tk'>{link(x['ticker'])}{vehicle}</td>"
            f"<td><span class='{cls}'>{esc(lb[x['sleeve']])}</span></td>"
            f"<td style='text-align:left'>{esc(x['industry'] or '')}</td><td>{_flag(x['rating'])}</td>"
            f"<td class='bar' data-v='{x['weight']}'><i style='--weight:{x['weight']}'></i>"
            f"<span>{x['weight']:.1%}{exposure}</span></td>"
            f"<td style='text-align:left'><span class='meta'>{esc(x['cap'])}</span></td>"
            f"<td>{e:,.2f}</td><td>{s if s else lb['na']}</td>"
            f"<td class='{'neg' if stop_d else ''}'>{_pct(stop_d, True, lb['na'])}</td>"
            f"<td>{tg if tg else lb['na']}</td><td>{f'{rr:.1f}' if rr else lb['na']}</td>"
            f"<td>{_pct(x.get('mom'), True, lb['na'])}</td><td>{_pct(x.get('vol'), na=lb['na'])}</td></tr>"
        )
    for x in book["locked"]:
        rows.append(
            f"<tr data-sleeve='locked'><td>—</td><td class='tk'>{esc(x['ticker'])}</td>"
            f"<td><span class='flag wa'>{esc(lb['locked'])}</span></td>"
            f"<td style='text-align:left'>{esc(x['theme'])}</td>"
            f"<td><span class='flag na'>{esc(lb['owner'])}</span></td>"
            f"<td class='bar' data-v='{x['weight']}'><i style='--weight:{x['weight']}'></i>"
            f"<span>{x['weight']:.1%}</span></td>"
            f"<td style='text-align:left'><span class='meta'>{esc(lb['locked_not_resized'])}</span></td>"
            f"<td>{_money(x['avg_cost'], lb['na'])}</td>" + f"<td>{lb['na']}</td>" * 6 + "</tr>"
        )
    heads = ["rank", "ticker", "sleeve", "industry", "rating", "weight", "cap", "entry", "stop",
             "stop_dist", "target", "rr", "mom", "vol"]
    th = "".join(f"<th data-sort>{esc(lb[h])}</th>" for h in heads)
    holdings_panel = (
        "<div class='panel holdings compact'><div class='toolbar'>"
        + _chips([("all", lb["all"]), ("core", lb["core"]), ("attack", lb["attack"]),
                  ("locked", lb["locked"])], "sleeve")
        + f"<span class='spacer'></span><span class='meta'>"
        f"{esc(lb['sort_hint'].format(asof=book['asof']))}</span>"
        f"<button class='more-cols' aria-expanded='false' data-less='{esc(lb['compact'])}'>"
        f"{esc(lb['details'])}</button></div>"
        f"<div class='tablebox'><table><thead><tr>{th}</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div></div>"
    )

    by_sector, by_industry = _concentration(book)
    conc = _kv_panel(lb["sector"], [(k, f"{v:.1%}") for k, v in by_sector])
    conc += _kv_panel(lb["industry"], [(k, f"{v:.1%}") for k, v in by_industry])
    ips = book.get("ips") or {}
    ips_items = [
        (lb["position_cap"], f"{ips.get('position_pct', 10)}%"),
        (lb["hard_cap"], f"{ips.get('position_hard_pct', 25)}%"),
        (lb["theme_budget"], f"{ips.get('theme_pct', 20)}%"),
    ]
    ips_items += [
        (lb["theme_cap"].format(theme=k), f"{v}%") for k, v in (ips.get("theme_caps") or {}).items()
    ]
    ips_items += [
        (lb["risk_budget"], f"{ips.get('risk_budget_pct', 1)}%"),
        (lb["forced_decision"], f"{ips.get('max_adverse_excursion_pct', -15)}%"),
        (lb["turnover_hurdle"], f"{ips.get('hurdle', 0.15)}"),
        (lb["verdict_floor"], str(ips.get("verdict_floor", "neutral"))),
        (lb["max_swaps"], str(ips.get("max_swaps_per_week", 2))),
    ]
    ips_panel = _kv_panel(lb["ips_head"].format(name=ips.get("name") or "IPS"), ips_items)

    cards = []
    for block in re.split(r"^### ", propose, flags=re.M):
        if not block.strip():
            continue
        head, _, rest = block.partition("\n")
        bullets = [ln[2:] for ln in rest.splitlines() if ln.startswith("- ")]
        text = " ".join(ln for ln in rest.splitlines() if ln.strip() and not ln.startswith("- "))
        cards.append(
            f"<div class='card {esc(head.split()[0])}'><div class='act'>{esc(head)}</div>"
            f"<p>{esc(text)}</p>"
            + (f"<ul>{''.join(f'<li>{esc(b)}</li>' for b in bullets)}</ul>" if bullets else "")
            + "</div>"
        )
    if not cards:
        cards = [f"<div class='card ALERT'><div class='act'>{esc(lb['no_proposals'])}</div></div>"]

    def kind(reason: str) -> str:
        if reason in ("Underweight", "Sell"):
            return "veto"
        return "unrated" if "not researched" in reason else "cut"

    skipped_rows = "".join(
        f"<tr data-kind='{kind(str(r[3]))}'><td>{r[0]}</td><td class='tk'>{link(r[1])}</td>"
        f"<td style='text-align:left'>{esc(str(r[2]))}</td>"
        f"<td style='text-align:left'><span class='meta'>{esc(str(r[3]))}</span></td></tr>"
        for r in book["skipped"]
    )
    left = " style='text-align:left'"  # the text columns' cells are left-aligned; so are their heads
    skipped_heads = "".join(
        f"<th data-sort{left if h in ('industry', 'rating') else ''}>{esc(lb[h])}</th>"
        for h in ("rank", "ticker", "industry", "rating")
    )
    skipped_panel = (
        "<div class='panel'><div class='toolbar'>"
        + _chips([("all", lb["all"]), ("veto", lb["filter_veto"]),
                  ("unrated", lb["filter_unrated"]), ("cut", lb["filter_cut"])], "kind")
        + f"<span class='spacer'></span></div><div class='tablebox'><table><thead><tr>"
        f"{skipped_heads}</tr></thead><tbody>{skipped_rows}</tbody></table></div></div>"
    )

    return (
        hero
        + _section(lb["step_holdings"], lb["book_targets"], "",
                   (f"<p class='stale'>{esc(lb['rule_leverage'])}</p>" if "exposure" in book else "")
                   + holdings_panel)
        + f"<p class='note'>{esc(lb['holdings_lede'])}</p>"
        + "<div class='book-stats'><div class='stats'>"
        + "".join(f"<div class=stat><b>{v}</b><span>{esc(label)}</span></div>" for v, label in stats)
        + "</div></div>"
        + _section(lb["step_policy"], lb["policy_head"], lb["policy_lede"],
                   f"<div class='two'><div>{conc}{ips_panel}</div>"
                   f"<div class='cards'>{''.join(cards)}</div></div>")
        + _section(lb["step_vetoes"], lb["skipped_head"], lb["skipped_lede"], skipped_panel)
    )


def _concentration(book: dict) -> tuple[list[tuple[str, float]], list[tuple[str, float]]]:
    by_sector: dict[str, float] = {}
    by_industry: dict[str, float] = {}
    for x in book["core"] + book["attack"]:
        by_sector[x["sector"] or "?"] = by_sector.get(x["sector"] or "?", 0) + x["weight"]
        by_industry[x["industry"]] = by_industry.get(x["industry"], 0) + x["weight"]
    for x in book["locked"]:
        key = f"{'locked'} · {x['theme']}"
        by_sector[key] = by_sector.get(key, 0) + x["weight"]
        by_industry[key] = by_industry.get(key, 0) + x["weight"]
    order = lambda d: sorted(d.items(), key=lambda kv: -kv[1])  # noqa: E731
    return order(by_sector), order(by_industry)


def _chip_list(title: str, items: list[str], lb: dict) -> str:
    chips = ("".join(f"<span class='chip'>{esc(n)}</span>" for n in items)
             or f"<span class='meta'>{esc(lb['none'])}</span>")
    return f"<h4>{esc(title)}</h4><div class='chips'>{chips}</div>"


def _alloc_page(book: dict, lb: dict, link) -> str | None:
    alloc = book.get("alloc")
    if not alloc:
        return None
    nav = alloc["nav"]
    rows = "".join(
        f"<tr><td><span class='flag {'hi' if r['sleeve'] == 'attack' else ''}'>"
        f"{esc(lb[r['sleeve']])}</span></td><td class='tk'>{link(r['ticker'])}"
        + (f" <small class='flag'>2x {esc(r['vehicle'])}</small>" if r.get("vehicle") else "")
        + "</td>"
        f"<td class='bar' data-v='{r['weight']}'><i style='--weight:{r['weight']}'></i>"
        f"<span>{r['weight']:.1%}"
        + (f" <small>{esc(lb['exposure'])}: {r['exposure']:.1%}</small>" if r.get("vehicle") else "")
        + f"</span></td><td>{nav * r['weight']:,.0f}</td>"
        f"<td>{r['shares'] if r['shares'] is not None else lb['na']}</td>"
        f"<td>{amount:,.0f}</td><td>{r['have']:,.0f}</td>"
        f"<td class='{'pos' if diff >= 0 else 'neg'}'>{diff:+,.0f}</td></tr>"
        for r in sorted(alloc["rows"], key=lambda row: row["sleeve"] != "attack")
        for amount in [r["amount"] if "amount" in r else r["usd"]]
        for diff in [amount - r["have"]]
    )
    lock_mv = sum(x["market_value"] for x in book["locked"])
    stats = [
        (f"{nav:,.0f}", lb["nav"]),
        (f"{alloc['cash']:,.0f}" if alloc["cash"] is not None else lb["na"], lb["cash_now"]),
        (f"{alloc['invested']:,.0f}", lb["invested"]), (f"{lock_mv:,.0f}", lb["locked_weight"]),
        (f"{nav - alloc['invested'] - lock_mv:,.0f}", lb["cash_after"]),
    ]
    heads = ["sleeve", "ticker", "weight", "target_usd", "shares", "actual_usd", "held_usd", "delta_usd"]
    locked_rows = "".join(
        f"<tr><td class='tk'>{esc(x['ticker'])}</td><td style='text-align:left'>{esc(x['theme'])}</td>"
        f"<td>{x['qty']:.0f}</td><td>{x['market_value']:,.0f}</td><td>{x['weight']:.1%}</td>"
        f"<td>{_money(x['avg_cost'], lb['na'])}</td></tr>"
        for x in book["locked"]
    )
    lheads = ["symbol", "theme", "qty", "market_value", "weight", "avg_cost"]
    sells = "".join(
        f"<tr><td class='tk'>{esc(s)}</td><td style='text-align:left'>{esc(a or '')}</td>"
        f"<td>{v:,.0f}</td></tr>"
        for s, v, a in alloc["sells"]
    )
    unrated = [f"{r[0]} {r[1]}" for r in book["skipped"] if str(r[3]).startswith("not researched")]
    review = [
        f"{x['ticker']} ({x['rating_date']}, {x['age']}d)" for x in book["review"]
    ]
    rules = book["rules"]
    return (
        f"<div class='hero small'><h1>{esc(lb['nav_page_title'])}</h1></div>"
        "<div class='panel'><div class='stats'>"
        + "".join(f"<div class=stat><b>{v}</b><span>{esc(label)}</span></div>" for v, label in stats)
        + "</div></div>"
        + _section("", lb["portfolio_head"],
                   lb["alloc_vehicle_note"] if any(r.get("vehicle") for r in alloc["rows"]) else "",
                   "<div class='panel'><div class='tablebox'><table><thead><tr>"
                   + "".join(f"<th data-sort>{esc(lb[h])}</th>" for h in heads)
                   + f"</tr></thead><tbody>{rows}</tbody></table></div></div>")
        + _section("", lb["locked_head"], lb["locked_lede"],
                   "<div class='panel'><div class='tablebox'><table><thead><tr>"
                   + "".join(f"<th>{esc(lb[h])}</th>" for h in lheads)
                   + "</tr></thead><tbody>"
                   + (locked_rows or f"<tr><td colspan=6>{esc(lb['none'])}</td></tr>")
                   + "</tbody></table></div></div>")
        + _section("", lb["disposals_head"],
                   lb["disposals_lede"].format(total=sum(v for _, v, _ in alloc["sells"])),
                   "<div class='panel'><div class='tablebox'><table><thead><tr>"
                   + "".join(f"<th data-sort>{esc(lb[h])}</th>"
                             for h in ("symbol", "asset_type", "market_value"))
                   + "</tr></thead><tbody>"
                   + (sells or f"<tr><td colspan=3>{esc(lb['none'])}</td></tr>")
                   + "</tbody></table></div></div>")
        + _section("", lb["queue_head"], "",
                   "<div class='panel'>"
                   + _chip_list(lb["unrated_head"], unrated, lb)
                   + _chip_list(
                       lb["review_head"].format(days=rules["review_days"],
                                                warn=rules["earnings_warn_days"]),
                       review, lb)
                   + (_chip_list(lb["nominated_head"],
                                 [f"{n['ticker']} ({n['event']['id']})" for n in book["nominated"]], lb)
                      if book.get("nominated") else "")
                   + (_chip_list(lb["unmapped_attack_head"], book["unmapped_attack"], lb)
                      if "unmapped_attack" in book else "")
                   + "</div>")
    )


TRACK_LINES = (("book", "var(--fg)", ""), ("core", "var(--warn)", ""),
               ("attack", "var(--accent)", ""), ("bench", "var(--muted)", "5 4"))
INDEX_LINES = (("^SOX", "var(--t-cold)", "5 4"), ("^IXIC", "#a78bfa", "5 4"))


def _ret(x, na: str = "n/a") -> str:
    """A return to one decimal — `_pct(sign=True)` rounds a +0.4% day to +0%."""
    return f"{x:+.1%}" if x is not None else na


def _track_chart(series: list[dict], lb: dict, benchmark: str = "-", indexes=()) -> str:
    """Cumulative raw return: the data and line styles ride on the container and `trackDraw`
    (TRACK_JS) draws axes, gridlines, lines and the hover readout at the container's width.
    Each legend entry is a button that hides its line and rescales the rest."""
    if len(series) < 2:
        return ""
    lines = TRACK_LINES + tuple(x for x in INDEX_LINES if x[0] in indexes)
    spec = [{"k": k, "color": c, "dash": d, "label": lb["track_" + k].format(bench=benchmark)}
            for k, c, d in lines]
    data = [{"date": s["date"], **{k: s.get(k) for k, _, _ in lines}} for s in series]
    legend = "".join(
        f"<button class='chip' aria-pressed='true' data-k='{esc(sp['k'])}' onclick='trackToggle(this)'>"
        f"<b style='color:{sp['color']}'>—</b> {esc(sp['label'])} {_ret(series[-1].get(sp['k']))}</button>"
        for sp in spec
    )
    attr = lambda v: esc(json.dumps(v, ensure_ascii=False))  # noqa: E731
    return (
        f"<div class='trackchart' data-series='{attr(data)}' data-lines='{attr(spec)}' "
        f"data-label='{esc(lb['track_chart'])}'><div class='tc-plot'></div>"
        f"<div class='chips'>{legend}</div>"
        f"<div class='meta'>{esc(series[0]['date'])} → {esc(series[-1]['date'])}</div></div>{TRACK_JS}"
    )


def _track_page(tr: dict, book: dict, lb: dict, link) -> str:
    from kuroshio.core.track import summary

    s = summary(tr)
    benchmark = "S&P 500 (SPY)" if tr["benchmark"] == "SPY" else tr["benchmark"] or "-"
    stats = [
        (_ret(s["book"], lb["na"]), lb["track_book"]),
        (_ret(s["core"], lb["na"]), lb["track_core"]),
        (_ret(s["attack"], lb["na"]), lb["track_attack"]),
        (_ret(s["bench"], lb["na"]), lb["track_bench"].format(bench=benchmark)),
    ] + [
        (_pct(s[f"hit_{k}"], na=lb["na"]),
         lb["track_hit"].format(sleeve=lb[k] if k != "all" else lb["all"], n=s[f"n_{k}"],
                                avg=_ret(s[f"avg_{k}"], lb["na"])))
        for k in ("all", "core", "attack")
    ]
    eps = sorted(tr["episodes"], key=lambda e: (not e["open"], e["entry_date"]))
    rows = "".join(
        f"<tr data-s='{'attack' if 'attack' in e['sleeves'] else 'core'}'>"
        f"<td class='tk'>{link(e['ticker'])}</td>"
        f"<td style='text-align:left'>{' → '.join(esc(lb[x]) for x in e['sleeves'])}</td>"
        f"<td>{esc(e['entry_date'])}</td><td>{_money(e['entry'], lb['na'])}</td>"
        f"<td>{esc(lb['track_open']) if e['open'] else esc(e['exit_date'] or '')}</td>"
        f"<td>{_money(e['exit'], lb['na'])}</td><td>{e['books']}</td>"
        f"<td class='{'pos' if (e['ret'] or 0) >= 0 else 'neg'}' "
        f"data-v='{e['ret'] if e['ret'] is not None else ''}'>"
        f"{_ret(e['ret'], esc(lb['na']))}</td></tr>"
        for e in eps
    )
    heads = ["ticker", "track_sleeve", "track_entry_date", "track_entry", "track_exit_date",
             "track_exit", "track_books", "track_ret"]
    r = book["rules"]
    rules = [
        (lb["track_rule_slots"], f"{r['attack_n']}"),
        (lb["track_rule_budget"], f"{r['attack_budget_pct']:.0f}%"),
        (lb["track_rule_floor"], esc(r["attack_floor"].capitalize())),
        (lb["track_rule_double"], esc(lb["track_rule_double_v"].format(
            cap=min(2 * r["base_pct"], book["ips"]["position_pct"])))),
        (lb["track_rule_risk"], esc(lb["track_rule_risk_v"].format(risk=2 * book["ips"]["risk_budget_pct"]))),
        # a book written before attack_buffer existed had no hysteresis: say 1, not the default
        (lb["track_rule_buffer"], esc(lb["track_rule_buffer_v"].format(mult=r.get("attack_buffer", 1)))),
        (lb["track_rule_hold"], esc(lb["track_rule_hold_v"])),
    ]
    chart = _track_chart(tr["series"], lb, benchmark, tr.get("indexes", ()))
    return (
        f"<div class='hero small'><h1>{esc(lb['track_page_title'])}</h1></div>"
        "<div class='panel'><div class='stats'>"
        + "".join(f"<div class=stat><b>{v}</b><span>{esc(label)}</span></div>" for v, label in stats)
        + "</div></div>"
        + _section("", lb["track_chart"], lb["track_chart_lede"],
                   "<div class='panel chart'>"
                   f"{chart or esc(lb['track_empty'])}</div>")
        + _section("", lb["track_eps_head"], lb["track_eps_lede"],
                   "<div class='panel'><div class='toolbar'>"
                   + _chips([("all", lb["all"]), ("core", lb["core"]), ("attack", lb["attack"])], "s")
                   + "</div><div class='tablebox'><table><thead><tr>"
                   + "".join(f"<th data-sort>{esc(lb[h])}</th>" for h in heads)
                   + f"</tr></thead><tbody>{rows}</tbody></table></div></div>")
        + _section("", lb["track_rules_head"], lb["track_rules_lede"],
                   _kv_panel(lb["attack"], rules))
    )


# --- one report page ----------------------------------------------------------


def _rr(close, stop, target) -> float | None:
    """Reward-to-risk measured from the reference close; None when a leg is missing."""
    try:
        ref = float(str(close).replace(",", ""))
        return (float(target) - ref) / (ref - float(stop))
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _strip_leading_h1(text: str) -> str:
    """Drop a role file's own `# Title` line (and any blank lines right after it) — the card
    header already shows the eyebrow and role title, so the body repeating it as an h1 is
    redundant. A body with no leading `# ` line is returned unchanged."""
    lines = text.split("\n")
    if not lines or not lines[0].startswith("# "):
        return text
    i = 1
    while i < len(lines) and not lines[i].strip():
        i += 1
    return "\n".join(lines[i:])


def _is_wide(part: str) -> bool:
    """A markdown table or fenced code block runs wider than a 260px grid column."""
    return bool(re.search(r"^\s*\|.*\|\s*$", part, re.M)) or "```" in part


def _panelized(text: str) -> str:
    """The viewer's PanelizedMarkdown: two or more `## ` sections become a grid of blocks."""
    text = _strip_leading_h1(text)
    parts = [p for p in re.split(r"^(?=## )", text, flags=re.M) if p.strip()]
    if len(parts) > 1 and not parts[0].startswith("## "):
        parts[:2] = [parts[0] + parts[1]]  # a lead-in rides along with the first section
    if len(parts) > 1:
        blocks = "".join(
            f"<div class='content-block{' wide' if _is_wide(p) else ''} md'>{_markdown(p)}</div>"
            for p in parts
        )
        return f"<div class='report-body-grid'>{blocks}</div>"
    return f"<div class='report-body-single md'>{_markdown(text)}</div>"


def _report_card(eyebrow: str, title: str, body: str, tone: str = "") -> str:
    return (
        f"<div class='report-card {tone}'><div class='card-header'>"
        "<button class='card-toggle' aria-expanded='true' onclick='toggleCard(this)'>"
        f"<span class='eyebrow'>{esc(eyebrow)}</span><strong>{esc(title)}</strong>"
        "<span class='chev'>↓</span></button></div>"
        f"<div class='card-body'>{body}</div></div>"
    )


def _role_card(files: dict, key: str, eyebrow: str, lb: dict, tone: str = "") -> str:
    return _report_card(eyebrow, lb[f"role_{key}"], _panelized(files[key]), tone)


def _intro(num: str, title: str, lede: str) -> str:
    return (f"<div class='section-intro'><span class='badge-num'>{esc(num)}</span>"
            f"<div><h2>{esc(title)}</h2><p>{esc(lede)}</p></div></div>")


def _empty(lb: dict) -> str:
    return ("<div class='panel empty-panel'><div class='glyph'>◇</div>"
            f"<h3>{esc(lb['empty_head'])}</h3><p>{esc(lb['empty_lede'])}</p></div>")


def _overview_tab(ticker: str, date: str, meta: dict, files: dict, held: set[str],
                  lb: dict, extra: str) -> str:
    rating = meta.get("rating") or "?"
    close, stop, target = meta.get("close"), meta.get("stop"), meta.get("target")
    rr = _rr(close, stop, target)
    summary = meta.get("summary")
    thesis = (f"<div class='md'>{_markdown(summary)}</div>" if summary
              else f"<p class='no-summary'>{esc(lb['no_summary'])}</p>")
    tiles = "".join(
        f"<div class='coverage-tile{' on' if key in files else ''}'>"
        f"<span class='idx mono'>{i:02d}</span><strong>{esc(lb[f'role_{key}'])}</strong>"
        f"<small>{esc(lb['included'] if key in files else lb['not_included'])}</small></div>"
        for i, (key, _) in enumerate(ROLES, 1)
    )
    main = (
        f"<div class='panel thesis-card'><div class='kicker'>{esc(lb['executive_thesis'])}</div>"
        f"{thesis}</div>"
        f"<div class='panel coverage-panel'><div class='kicker'>{esc(lb['coverage'])}</div>"
        f"<div class='coverage-grid'>{tiles}</div></div>"
    )
    cells = "".join(
        f"<div class='cell'><strong>{esc(value)}</strong><small>{esc(label)}</small></div>"
        for label, value in ((lb["stop"], stop or lb["na"]), (lb["target"], target or lb["na"]),
                             (lb["rr_from_close"], f"{rr:.1f}" if rr else lb["na"]))
    )
    rail = (
        f"<div class='verdict-card'><small>{esc(lb['final_posture'])}</small>"
        f"<strong class='{TONE.get(rating, '')}'>{esc(rating)}</strong>"
        f"<span class='mono'>{esc(ticker)} · {esc(date)}</span>"
        f"<span class='mono'>{esc(lb['reference_close'])}: {esc(close or lb['na'])}</span></div>"
        f"<div class='signal-strip'>{cells}</div>"
        + _kv_panel(lb["sizing_dates"], [
            (lb["next_earnings"], esc(meta.get("earnings") or lb["na"])),
            (lb["rating_date"], esc(date)),
            (lb["in_book"], "✔" if ticker in held else "—"),
        ])
        + extra
    )
    return f"<div class='overview-layout'><div>{main}</div><div>{rail}</div></div>"


def _research_tab(files: dict, lb: dict) -> str:
    keys = [k for k in ("market", "sentiment", "news", "fundamentals") if k in files]
    if not keys:
        return _empty(lb)
    cards = "".join(_role_card(files, k, f"{lb['lens']} {i:02d}", lb)
                    for i, k in enumerate(keys, 1))
    return (_intro("01", lb["analyst_lenses"], lb["lenses_lede"])
            + f"<div class='report-stack'>{cards}</div>")


def _debates_tab(files: dict, lb: dict) -> str:
    groups = ""
    for num, kicker, title, members in (
        ("01", lb["research_desk"], lb["bull_vs_bear"],
         (("bull", "tone-bull"), ("bear", "tone-bear"), ("manager", "tone-decision"))),
        ("02", lb["risk_committee"], lb["risk_postures"],
         (("aggressive", "tone-bull"), ("neutral", "tone-neutral"),
          ("conservative", "tone-bear"), ("decision", "tone-decision"))),
    ):
        cards = "".join(_role_card(files, key, f"{kicker} {i:02d}", lb, tone)
                        for i, (key, tone) in enumerate(members, 1) if key in files)
        if not cards:
            continue
        groups += (
            f"<div><div class='group-heading'><span class='badge-num sm'>{esc(num)}</span>"
            f"<div><small>{esc(kicker)}</small><h2>{esc(title)}</h2></div></div>"
            f"<div class='report-stack'>{cards}</div></div>"
        )
    return f"<div class='debate-layout'>{groups}</div>" if groups else _empty(lb)


def _decision_tab(files: dict, lb: dict) -> str:
    stages = (("manager", lb["research_plan"], ""), ("trader", lb["trader_decision"], ""),
              ("decision", lb["final_decision"], "tone-decision"))
    cards = "".join(
        _report_card(f"{lb['stage']} {i:02d}", title, _panelized(files[key]), tone)
        for i, (key, title, tone) in enumerate(stages, 1) if key in files
    )
    if not cards:
        return _empty(lb)
    return (_intro("01", lb["decision_trail"], lb["decision_lede"])
            + f"<div class='decision-layout'>{cards}</div>")


def _report_body(ticker: str, date: str, meta: dict, files: dict, complete: str,
                 held: set[str], lb: dict, extra: str,
                 book_rating: tuple[str, str] | None = None) -> str:
    """The hero, the five tabs and their bodies — the whole page inside `_shell`'s wrap."""
    rating = meta.get("rating") or "?"
    kicker = " · ".join(x for x in (meta.get("market"), lb["synthesis"]) if x)
    hero = (
        f"<div class='report-hero'><div><div class='kicker'>{esc(kicker)}</div>"
        f"<h1>{esc(ticker)}</h1>"
        f"<a class='path' href='../../reports.html'>‹ {esc(lb['reports_page_title'])}</a></div>"
        f"<div class='hero-verdict'><small>{esc(lb['committee_rating'])}</small>"
        f"<strong class='{TONE.get(rating, '')}'>{esc(rating)}</strong>"
        f"<span class='mono'>{esc(date)}</span></div></div>"
    )
    if book_rating and book_rating[1] and book_rating[1] > date:
        hero += ("<div class='panel stale'>"
                 f"{esc(lb['stale_report'].format(rating=book_rating[0], date=book_rating[1]))}</div>")
    tabs = (
        ("overview", lb["tab_overview"],
         _overview_tab(ticker, date, meta, files, held, lb, extra)),
        ("research", lb["tab_research"], _research_tab(files, lb)),
        ("debates", lb["tab_debates"], _debates_tab(files, lb)),
        ("decision", lb["tab_decision"], _decision_tab(files, lb)),
        ("raw", lb["tab_raw"],
         f"<div class='panel'><div class='md'>{_markdown(complete)}</div></div>"),
    )
    bar = "".join(
        f"<button class='tab-btn{' active' if i == 0 else ''}' "
        f"aria-pressed='{'true' if not i else 'false'}' "
        f"onclick=\"showTab(this,'{key}')\">{esc(label)}</button>"
        for i, (key, label, _) in enumerate(tabs)
    )
    bodies = "".join(
        f"<div class='tab-body{' on' if i == 0 else ''}' data-tab='{key}'>{inner}</div>"
        for i, (key, _, inner) in enumerate(tabs)
    )
    return f"<div class='report'>{hero}<div class='tabs'>{bar}</div>{bodies}</div>{REPORT_JS}"


def _preview(ticker, date, meta, lb, held, href, latest):
    stop, target, close = (meta.get(k) for k in ("stop", "target", "close"))
    rr = _rr(close, stop, target)
    scale = ""
    if rr is not None and rr > 0 and float(stop) < float(target):
        scale = f"<div class='range'><i style='left:{100 / (1 + rr):.2f}%'></i></div>"
    warning = ""
    if latest and latest[1] and latest[1] > date:
        warning = f"<p class='stale'>{esc(lb['stale_report'].format(rating=latest[0], date=latest[1]))}</p>"
    levels = "".join(
        f"<div><small>{esc(lb[k])}</small><strong>{esc(v or lb['na'])}</strong></div>"
        for k, v in (("stop", stop), ("rr_from_close", f"{rr:.2f}" if rr else None), ("target", target))
    )
    return (
        f"<button class='back'>‹ {esc(lb['back_list'])}</button>"
        f"<div class='headline'><div><h2>{esc(ticker)}</h2><time>{esc(date)}</time></div>"
        f"{_flag(meta.get('rating') or '?')}</div>{warning}"
        f"<div class='quote'>{esc(close or lb['na'])} <small>{esc(lb['last_close'])}</small></div>"
        f"<div class='levels'>{levels}</div>{scale}"
        f"<div class='ranges'><button aria-pressed='true'>{esc(lb['summary'])}</button>"
        f"<button aria-pressed='false'>{esc(lb['risk'])}</button></div>"
        f"<p>{esc(meta.get('summary') or lb['no_summary'])}</p>"
        f"<p hidden>{esc(meta.get('risk') or lb['na'])}</p>"
        f"<div class='kv'><span>{esc(lb['in_book'])}</span><b>{'✓' if ticker in held else '—'}</b></div>"
        f"<div class='kv'><a href='{href}'>{esc(lb['read_report'])} ↗</a>"
        f"<button class='next'>{esc(lb['next_name'])} ›</button></div>"
    )


def _report_pages(reports: dict, reports_dir: Path, held: set[str], lb: dict, out: Path, css: str,
                  tree: tuple[str, str] = ("", ""),
                  book_ratings: dict[str, tuple[str, str]] | None = None,
                  pages: set[str] | None = None) -> str:
    """Write one page per report and return the rows of the report index."""
    rows = []
    for ticker, dated in sorted(reports.items()):
        for date, meta in dated:
            rating = meta.get("rating") or "?"
            close = meta.get("close")
            report_dir = reports_dir / ticker / date
            files = {key: (report_dir / rel).read_text()
                     for key, rel in ROLES if (report_dir / rel).exists()}
            others = "".join(
                f"<div class='kv'><span>{esc(other)}</span>"
                f"<span><a href='{esc(other)}.html'>{_flag(m.get('rating') or '?')}</a></span></div>"
                for other, m in dated if other != date
            )
            extra = (f"<div class='panel'><h4>{esc(lb['other_dates'])}</h4>{others}</div>"
                     if others else "")
            body = _report_body(ticker, date, meta, files,
                                (report_dir / "complete_report.md").read_text(),
                                held, lb, extra, (book_ratings or {}).get(ticker))
            page = out / "reports" / ticker / f"{date}.html"
            page.parent.mkdir(parents=True, exist_ok=True)
            page.write_text(
                _shell(f"{ticker} {date} — {rating}", body, css, lb, depth=2, active="reports",
                       page=f"reports/{esc(ticker)}/{esc(date)}.html", tree=tree, pages=pages),
                encoding="utf-8",
            )
            href = f"reports/{esc(ticker)}/{esc(date)}.html"
            preview = _preview(ticker, date, meta, lb, held, href, (book_ratings or {}).get(ticker))
            rows.append(
                f"<li data-r='{esc(rating)}' data-symbol='{esc(ticker)}' data-date='{esc(date)}' "
                f"data-held='{int(ticker in held)}' data-close='{esc(close or '')}' "
                f"data-stop='{esc(meta.get('stop') or '')}' data-target='{esc(meta.get('target') or '')}'>"
                f"<a href='{href}'><span><b>{esc(ticker)}</b><time>{esc(date)}</time></span>"
                f"<span>{_flag(rating)}<small>{esc(close or lb['na'])}</small></span></a>"
                f"<template>{preview}</template></li>"
            )
    return "".join(rows)


def _methodology_page(text: str, lb: dict) -> str:
    """One markdown document, one column, a contents list built from its `## ` headings."""
    text = _strip_leading_h1(text)
    heads = re.findall(r"^## (.+)$", text, flags=re.M)
    anchors = [f"m{i}" for i in range(len(heads))]
    for h, a in zip(heads, anchors):
        text = text.replace(f"## {h}", f'<h2 id="{a}">{esc(h)}</h2>', 1)
    toc = "".join(f"<li><a href='#{a}'>{esc(h)}</a></li>" for h, a in zip(heads, anchors))
    return (
        f"<div class='hero small'><h1>{esc(lb['methodology_page_title'])}</h1></div>"
        # <ul>: the document numbers its own headings, an <ol> would number them twice
        + (f"<div class='panel'><h4>{esc(lb['methodology_toc'])}</h4><ul>{toc}</ul></div>" if toc else "")
        + f"<div class='report-body-single md methodology'>{_markdown(text)}</div>"
    )


def _lang_key(lang: str | None) -> str:
    """The LABELS key `labels()` resolves `lang` to: exact, then its base language, then en."""
    lang = (lang or "en").lower().replace("_", "-")
    return lang if lang in LABELS else lang.split("-")[0] if lang.split("-")[0] in LABELS else "en"


def render_site(
    book_dir: str | Path,
    reports_dir: str | Path | None,
    out_dir: str | Path,
    lang: str | None = None,
    methodology: str | Path | None = None,
    portfolios: dict | None = None,
) -> list[Path]:
    """Render `book_dir` (+ an optional report tree) into `out_dir`; returns the pages written.

    `lang` (default: the book's) is the root tree; every other language gets `<lang>/`."""
    book_dir, out_dir = Path(book_dir), Path(out_dir)
    reports_dir = Path(reports_dir) if reports_dir else None
    book = json.loads((book_dir / "book.json").read_text())
    primary = _lang_key(lang or book.get("lang"))
    # ponytail: one toggle target — the first other language; a third language needs a menu
    other = next(k for k in LABELS if k != primary)
    css = _css()
    propose_path = book_dir / "propose.out"
    propose = propose_path.read_text().strip() if propose_path.exists() else ""
    method_text = (Path(methodology).read_text(encoding="utf-8")
                   if methodology and Path(methodology).exists() else None)
    track = json.loads((book_dir / "track.json").read_text()) if (book_dir / "track.json").exists() else None

    nav_path = book_dir / "nav.json"
    history = json.loads(nav_path.read_text()) if nav_path.exists() else None
    pages = {"index.html", "reports.html"}
    if book.get("alloc"):
        pages.add("alloc.html")
    if track is not None:
        pages.add("track.html")
    if method_text is not None:
        pages.add("methodology.html")
    reports = _collect_reports(reports_dir)
    held = {x["ticker"] for x in book["core"] + book["attack"] + book["locked"]}
    book_ratings = {x["ticker"]: (x.get("rating"), x.get("rating_date"))
                    for x in book["core"] + book["attack"] + book["locked"]}

    def link(ticker: str, depth: int = 0) -> str:
        if ticker not in reports:
            return esc(ticker)
        href = f"{'../' * depth}reports/{esc(ticker)}/{esc(reports[ticker][0][0])}.html"
        return f"<a href='{href}'>{esc(ticker)}</a>"

    def write_tree(root: Path, lb: dict, tree: tuple[str, str]) -> None:
        (root / "reports").mkdir(parents=True)

        def shell(title: str, body: str, active: str, page: str) -> str:
            return _shell(title, body, css, lb, active=active, page=page, tree=tree, pages=pages)

        hero = overview(book, track, history, portfolios, lb)
        (root / "index.html").write_text(
            shell(f"{lb['book_page_title']} {book['asof']}",
                  _book_page(book, propose, lb, link, hero), "book", "index.html"),
            encoding="utf-8",
        )
        alloc_body = _alloc_page(book, lb, link)
        if alloc_body:
            (root / "alloc.html").write_text(
                shell(f"{lb['nav_page_title']} {book['asof']}", alloc_body, "alloc", "alloc.html"),
                encoding="utf-8",
            )
        if method_text is not None:
            (root / "methodology.html").write_text(
                shell(lb["methodology_page_title"], _methodology_page(method_text, lb),
                      "method", "methodology.html"),
                encoding="utf-8",
            )
        if track is not None:
            (root / "track.html").write_text(
                shell(lb["track_page_title"], _track_page(track, book, lb, link), "track", "track.html"),
                encoding="utf-8",
            )
        rows = _report_pages(reports, reports_dir, held, lb, root, css, tree, book_ratings, pages)
        sort_menu = "".join(
            f"<option value='{k}'>{esc(lb[label])}</option>"
            for k, label in (("date", "date"), ("symbol", "ticker"), ("r", "rating"), ("close", "last_close"),
                             ("stop", "stop"), ("target", "target"), ("held", "in_book"))
        )
        panel = (
            f"<div class='desk'><div class='library'><input type='search' "
            f"placeholder='{esc(lb['search_symbol'])}' aria-label='{esc(lb['search_symbol'])}'>"
            "<div class='toolbar'>"
            + _chips([("all", lb["all"])] + [(r, r) for r in RATINGS], "r")
            + f"</div><div class='sort-line'><select aria-label='{esc(lb['sort_by'])}'>{sort_menu}</select>"
            f"<button class='direction' aria-label='{esc(lb['sort_by'])}'>↓</button><span class='meta'>"
            f"{esc(lb['reports_count'].format(reports=rows.count('<li '), names=len(reports)))}</span></div>"
            f"<ul>{rows}</ul><p class='empty-list' hidden>{esc(lb['no_match'])}</p></div>"
            "<div class='reader'></div></div>"
        )
        (root / "reports.html").write_text(
            shell(lb["reports_page_title"],
                  f"<div class='hero small'><h1>{esc(lb['reports_page_title'])}</h1></div>{panel}",
                  "reports", "reports.html"),
            encoding="utf-8",
        )

    # a scratch directory of this build's own: two builds at once (cron and a manual run) used to
    # share `<out>.new`, and one wiped the other's half-written tree before it was swapped in
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    build = Path(tempfile.mkdtemp(prefix=out_dir.name + ".new-", dir=out_dir.parent))
    build.chmod(0o755)  # mkdtemp is 0700; the served tree keeps the usual directory mode

    # a failure anywhere in here must not leave `<out>.new` behind
    try:
        (build / "logo.svg").write_text(_logo(), encoding="utf-8")
        webapp.write_assets(build, primary)
        write_tree(build, labels(primary), ("", other))
        write_tree(build / other, labels(other), (other, ""))

        if portfolios is not None:
            from kuroshio.site.positions import attach

            attach(build, portfolios, primary)
        # swap: a server or a mount never sees a half-written tree
        old = build.with_name(build.name.replace(".new-", ".old-"))
        if out_dir.exists():
            out_dir.rename(old)
        build.rename(out_dir)
        shutil.rmtree(old, ignore_errors=True)
    finally:
        shutil.rmtree(build, ignore_errors=True)  # no-op once build.rename(out_dir) succeeded
    return sorted(out_dir.rglob("*.html"))
