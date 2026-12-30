"""Offline TW/US v2.1 research. See docs/BOOK-SOP.md for the adapter contract."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext

from kuroshio.core.portfolio import CURRENCY, symbol

D = Decimal
SLOTS = {"core": 15, "attack": 3}
SINGLE = {"core": D(".08"), "attack": D(".05")}
WEIGHT = {"core": D(".75"), "attack": D(".15")}
LOSS = {"core": D(".12"), "attack": D(".012")}
NAME_LOSS = {"core": D(".015"), "attack": D(".0045")}


def _check(ok, reason):
    if not ok:
        raise ValueError(reason)


def _object(value, key):
    _check(isinstance(value, dict), key)
    return value


def _array(obj, key):
    value = obj.get(key)
    _check(isinstance(value, list), key)
    return value


def _text(obj, key):
    value = obj.get(key)
    _check(isinstance(value, str) and value.strip(), key)
    return " ".join(value.split())


def _evidence(obj, key, *, allow_unknown=False):
    value = _text(obj, key).casefold()
    _check(allow_unknown or value != "unknown", key)
    _check(value not in ("none", "null", "n/a", "missing", "tbd", "-"), key)
    return value


def _date(obj, key):
    value = _text(obj, key)
    try:
        day = date.fromisoformat(value)
    except ValueError:
        raise ValueError(key) from None
    _check(day.isoformat() == value, key)
    return day


def _number(obj, key, *, zero=False):
    value = obj.get(key)
    _check(type(value) in (int, float, Decimal), key)
    n = D(str(value))
    _check(n.is_finite() and (n > 0 or (zero and n == 0)), key)
    # Bound input precision and exponents before multiplication, division or JSON export.
    _check(n == 0 or (-18 <= n.adjusted() <= 18 and len(n.as_tuple().digits) <= 19), key)
    return n if n else D(0)


def _sleeve(row):
    sleeve = row.get("sleeve")
    _check(sleeve in ("core", "attack"), "sleeve")
    return sleeve


def _capital(snapshot, market):
    """N is spot NAV before reserve. Never add a futures balance to it."""
    account = _object(snapshot.get("account"), "account")
    _check(account.get("identity_verified") is True, "identity_unverified")
    _check(account.get("market") == market, "account_market")
    _check(account.get("currency") == CURRENCY[market], "currency")
    _check(account.get("spot_only") is True, "spot_futures_segregation")
    _check(account.get("reserve_verified") is True, "reserve_unverified")
    nav = _number(account, "nav")
    cash = _number(account, "settled_cash", zero=True)
    reserve = _number(account, "futures_reserve", zero=True)
    locks = {symbol(market, name) for name in _array(snapshot, "locked_symbols")}
    positions = {}
    marks = {}
    for row in _array(account, "positions"):
        name = symbol(market, _object(row, "position").get("symbol"))
        _check(name not in marks, "duplicate_position")
        marks[name] = _number(row, "market_value")
        if name not in locks:
            positions[name] = row
    _check(locks <= marks.keys(), "missing_locked_mark")
    _check(sum(marks.values(), cash) == nav, "unreconciled_spot_nav")
    locked = sum((marks[name] for name in locks), D(0))
    unlocked = nav - locked
    managed = max(D(0), unlocked - reserve)
    capital = dict(N=nav, X=locked, U=unlocked, R=reserve, M=managed, settled_cash=cash)
    display = [
        dict(symbol=name, account_weight=value / nav, nav_only=name in locks)
        for name, value in marks.items()
    ]
    return capital, display, locks, positions


@dataclass(frozen=True)
class Risk:
    sleeve: str
    sector: str
    cluster: str
    sigma: Decimal
    distance: Decimal
    stop: Decimal | None
    breached: bool

    def size(self, q):
        risk_size = NAME_LOSS[self.sleeve] / self.distance
        if self.sleeve == "core":
            risk_size = min(D(".016") / self.sigma, risk_size)
        return min(SINGLE[self.sleeve], q * risk_size)


def _risk(value, sleeve):
    row = _object(value, "missing_risk")
    _check(_number(row, "leverage") == 1, "leverage")
    _check(row.get("cluster_verified") is True, "unverified_cluster")
    cluster = _evidence(row, "cluster")
    sector = _evidence(row, "sector", allow_unknown=True)
    sigma = max(_number(row, "annual_vol"), _number(row, "vol_floor"))
    stress = _number(row, "downside")
    gap = _number(row, "gap", zero=True)
    stop = None
    breached = False
    if sleeve == "attack" or "structural_stop" in row:
        stop = _number(row, "structural_stop")
        price = _number(row, "price")
        breached = price <= stop
        stress = max(stress, 1 - stop / price)
    distance = max(stress + gap, _number(row, "stress_floor"))
    _check(distance <= 1, "invalid_stress_distance")
    return Risk(sleeve, sector, cluster, sigma, distance, stop, breached)


def _admission(row, sleeve, asof, session):
    """Only called for prospective new risk, including every increase."""
    _check(row.get("veto") is False, "veto_unverified")
    _evidence(row, "reason")
    _check(_date(row, "rated_on") <= asof <= _date(row, "valid_until"), "stale_or_future_rating")
    primary = _object(row.get("primary"), "primary")
    other = _object(row.get("corroboration"), "corroboration")
    for key in ("source", "evidence_cluster"):
        _check(_evidence(primary, key) != _evidence(other, key), "dependent_evidence")
    for key in ("quality", "valuation", "portfolio"):
        gate = _object(row.get(key), key)
        _check(gate.get("pass") is True, key)
        try:
            _evidence(gate, "evidence")
        except ValueError:
            raise ValueError(f"{key}_evidence") from None
    q = _number(row, "q")
    _check(q in (D(".50"), D(".75"), D(1)), "q")
    if sleeve == "attack":
        _check(q >= D(".75"), "attack_q")
        _check(row.get("fresh") is True, "fresh")
        _evidence(row, "catalyst")
        _check(asof <= _date(row, "catalyst_date") <= _date(row, "deadline"), "catalyst_window")
        _check(_date(row, "trend_session") == session, "trend_session")
        for key in ("trend_pass", "blackout_clear", "liquidity_verified"):
            _check(row.get(key) is True, key)
    rank = row.get("rank")
    _check(type(rank) is int and rank > 0 and rank <= 2**53 - 1, "rank")
    return rank, q


class Budget:
    """Charge actual inventory first. Only positive increments consume remaining room."""

    def __init__(self):
        self.count = Counter()
        self.used = defaultdict(Decimal)
        self.breaches = set()

    @staticmethod
    def limits(name, risk):
        s = risk.sleeve
        sector_cap = D(".10") if risk.sector == "unknown" else D(".30")
        # (budget key, cap, charge per unit of managed weight)
        return (
            ("gross", D(".90"), 1),
            (f"name:{name}", SINGLE[s], 1),
            (f"name_loss:{name}", NAME_LOSS[s], risk.distance),
            (s, WEIGHT[s], 1),
            (f"{s}_loss", LOSS[s], risk.distance),
            (f"sector:{risk.sector}", sector_cap, 1),
            (f"cluster:{risk.cluster}", D(".20"), 1),
            (f"cluster_loss:{risk.cluster}", D(".036"), risk.distance),
        )

    def breaches_for(self, name, risk):
        keys = {key for key, _, _ in self.limits(name, risk)}
        keys.add(f"{risk.sleeve}_slots")
        return sorted(keys & self.breaches)

    def room(self, name, risk, held):
        if not held and self.count[risk.sleeve] >= SLOTS[risk.sleeve]:
            return D(0), "slots"
        return min(
            ((cap - self.used.get(key, 0)) / rate, key)
            for key, cap, rate in self.limits(name, risk)
        )

    def charge(self, name, risk, weight, *, new):
        if new:
            self.count[risk.sleeve] += 1
            if self.count[risk.sleeve] > SLOTS[risk.sleeve]:
                self.breaches.add(f"{risk.sleeve}_slots")
        for key, cap, rate in self.limits(name, risk):
            self.used[key] += weight * rate
            if self.used[key] > cap:
                self.breaches.add(key)


def _inventory(positions, inputs, managed):
    """Review hard risk before any candidate can consume room or claim Hold."""
    budget = Budget()
    blockers = set() if managed else {"no_managed_capital"}
    decisions = {}
    inventory = {}
    for name, holding in positions.items():
        current = _number(holding, "market_value") / managed if managed else None
        result = decisions[name] = dict(
            symbol=name, existing=True, status="review", reason="unrated_existing", current_weight=current,
        )
        try:
            risk = _risk(inputs.get(name), _sleeve(holding))
        except ValueError as exc:
            blockers.add("incomplete_inventory_risk")
            result["reason"] = str(exc)
            continue
        inventory[name] = risk
        result.update(sleeve=risk.sleeve, D=risk.distance)
        if risk.stop is not None:
            result["structural_stop"] = risk.stop
        if managed:
            budget.charge(name, risk, current, new=True)
        if risk.breached:
            result.update(reason="structural_stop_breached", status="reduce_review")
            blockers.add("hard_risk_review")

    blockers.update(budget.breaches)
    for name, risk in inventory.items():
        violations = budget.breaches_for(name, risk)
        if violations:
            result = decisions[name]
            result["violations"] = violations
            if not risk.breached:
                result.update(reason="inventory_limit", status="reduce_review")

    return budget, blockers, decisions, inventory


def _screen(candidates, inputs, decisions, inventory, asof, session):
    """Record non-admissions and return only eligible names for ranking."""
    pending = []
    for name, rows in candidates.items():
        held = name in decisions
        if held:
            result = decisions[name]
            if name not in inventory or result["status"] == "reduce_review":
                continue
        else:
            result = decisions[name] = dict(symbol=name, existing=False, status="abstain")
        if len(rows) > 1:
            result["reason"] = "duplicate_candidate"
            continue
        row = rows[0]
        rating = row.get("rating")
        rating = rating.strip().casefold() if isinstance(rating, str) else ""
        if row.get("veto") is True or rating in ("sell", "underweight", "veto"):
            result.update(status="reduce_review" if held else "abstain",
                          reason="veto" if row.get("veto") is True else rating)
            continue
        if rating != "overweight":
            if rating == "hold" and held and row.get("veto") is False:
                result.update(status="hold_existing", reason="hold")
            else:
                result["reason"] = rating if rating in ("hold", "watch", "abstain") else "rating"
            continue
        try:
            sleeve = _sleeve(row)
            _check(not held or sleeve == inventory[name].sleeve, "sleeve_conflict")
            rank, q = _admission(row, sleeve, asof, session)
            risk = inventory[name] if held else _risk(inputs.get(name), sleeve)
            _check(not risk.breached, "structural_stop_breached")
        except ValueError as exc:
            result["reason"] = str(exc)
            continue
        pending.append((rank, name, risk, q, result.get("current_weight")))

    return pending


def evaluate(snapshot: dict) -> dict:
    """Validate one snapshot and return research only. No clock, provider or ledger."""
    with localcontext() as ctx:
        ctx.prec = 60
        return _evaluate(_object(snapshot, "snapshot"))


def _evaluate(snapshot):
    market = snapshot.get("market")
    _check(market in ("tw", "us"), "market")
    asof = _date(snapshot, "asof")
    session = _date(snapshot, "completed_session")
    _check(session <= asof, "future_session")
    capital, display, locks, positions = _capital(snapshot, market)
    managed = capital["M"]
    candidates = defaultdict(list)
    for row in _array(snapshot, "candidates"):
        name = symbol(market, _object(row, "candidate").get("symbol"))
        if name not in locks:
            candidates[name].append(row)

    inputs = {}
    for raw, value in _object(snapshot.get("risk"), "risk").items():
        name = symbol(market, raw)
        if name not in locks:
            _check(name not in inputs, "duplicate_risk")
            inputs[name] = value

    budget, blockers, decisions, inventory = _inventory(positions, inputs, managed)
    pending = _screen(candidates, inputs, decisions, inventory, asof, session)
    for rank, name, risk, q, current in sorted(pending):
        result = decisions[name]
        if blockers:
            result["reason"] = "portfolio_blocked"
            continue
        current = current or D(0)
        size = risk.size(q)
        if size <= current:
            result.update(reason="at_or_above_model", model_weight=size)
            continue
        room, limit = budget.room(name, risk, bool(current))
        if room <= 0:
            result["reason"] = limit
            continue
        increment = min(room, size - current)
        budget.charge(name, risk, increment, new=not current)
        target = current + increment
        row = candidates[name][0]
        result.update(
            status="research_target", reason=limit if room < size - current else "model",
            sleeve=risk.sleeve, rank=rank, q=q, sigma=risk.sigma, D=risk.distance,
            target_weight=target, target_account_weight=target * managed / capital["N"],
            stress_loss=target * risk.distance, rationale=_text(row, "reason"),
            valid_until=_text(row, "valid_until"), sector=risk.sector, cluster=risk.cluster,
        )
        if risk.stop is not None:
            result["structural_stop"] = risk.stop
        if risk.sleeve == "attack":
            result.update(catalyst=_text(row, "catalyst"), catalyst_date=_text(row, "catalyst_date"),
                          deadline=_text(row, "deadline"))

    complete = managed and "incomplete_inventory_risk" not in blockers
    return dict(
        methodology="2.1", market=market, asof=asof.isoformat(), research_only=True,
        actionable=False, orders=[], capital=capital, account_positions=display,
        blockers=sorted(blockers), decisions=[decisions[k] for k in sorted(decisions)],
        managed_usage=dict(budget.used) if complete else None,
        cash_weight=1 - budget.used["gross"] if complete else None,
    )
