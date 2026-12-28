"""Pure, single-currency research preview. Inputs are incremental, pre-capped buys.

The caller checks mandates, theme/position limits, stop/entry conditions and
funding. Never infer sale proceeds here. All money is in minor currency units.
"""
from dataclasses import dataclass
from decimal import Decimal
from itertools import groupby


@dataclass(frozen=True)
class Candidate:
    symbol: str
    quantity: int
    unit_cost: int
    rating: str
    screen: float  # percentile in [0,1], not an analyst rating
    thesis: tuple[int, int, int]  # demand, earnings quality, visibility
    eligible: bool = False

    @property
    def priority(self) -> Decimal:
        grade = {"Hold": 50, "Overweight": 75, "Buy": 100}.get(self.rating)
        score = Decimal(str(self.screen))
        if grade is None or not score.is_finite() or not 0 <= score <= 1:
            raise ValueError("unsupported rating or invalid screen")
        if len(self.thesis) != 3 or any(type(i) is not int or not 0 <= i <= 4 for i in self.thesis):
            raise ValueError("three reviewed thesis components required")
        return sum(self.thesis) * 5 + Decimal(grade) / 4 + score * 15


def allocate_cash(candidates: list[Candidate], available: int) -> tuple[dict[str, int], int]:
    """Reserve by descending priority. Split exact ties by requested notional.

    Floor tied allocations simultaneously to whole units. Do not jump past
    an affordable tied request just to spend the rounding residual.
    """
    if type(available) is not int or available < 0:
        raise ValueError("invalid cash")
    if len({x.symbol for x in candidates}) != len(candidates):
        raise ValueError("duplicate symbol")
    approved = []
    for x in candidates:
        if x.eligible is not True:
            continue
        if not x.symbol or any(type(n) is not int or n < 1 for n in (x.quantity, x.unit_cost)):
            raise ValueError("positive integer units and cost required")
        approved.append(x)
    result = {}
    approved.sort(key=lambda x: x.priority, reverse=True)
    for _, group in groupby(approved, key=lambda x: x.priority):
        tier = list(group)
        total = sum(x.quantity * x.unit_cost for x in tier)
        budget = min(available, total)
        for x in tier:
            qty = x.quantity * budget // total
            if qty:
                result[x.symbol] = qty
                available -= qty * x.unit_cost
        if budget < total and any(x.unit_cost <= available for x in tier):
            break
    return result, available
