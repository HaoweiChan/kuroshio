from dataclasses import replace
from itertools import permutations

import pytest

from kuroshio.core.cash_priority import Candidate, allocate_cash


def test_thesis_beats_alphabet_and_screen_when_cash_is_short():
    weak = Candidate("AAA", 3, 31, "Hold", 1, (1, 1, 2), True)
    best = Candidate("ZZZ", 2, 45, "Hold", .91, (3, 3, 3), True)
    veto = replace(best, symbol="XXX", rating="Buy", eligible=False)
    for rows in permutations([weak, best, veto]):
        assert allocate_cash(list(rows), 121) == ({"ZZZ": 2, "AAA": 1}, 0)
        assert allocate_cash(list(rows), 89) == ({"ZZZ": 1, "AAA": 1}, 13)
        assert allocate_cash(list(rows), 1000) == ({"ZZZ": 2, "AAA": 3}, 817)
        assert allocate_cash(list(rows), 0) == ({}, 0)


def test_equal_scores_never_break_ties_by_symbol():
    a = Candidate("AAA", 4, 10, "Hold", .96, (4, 4, 3), True)
    b = replace(a, symbol="ZZZ", unit_cost=20, quantity=2)
    for pair in [[a, b], [b, a]]:
        assert allocate_cash(pair, 40) == ({"AAA": 2, "ZZZ": 1}, 0)
        assert allocate_cash(pair, 10) == ({}, 10)
    assert allocate_cash([a, replace(b, rating="Overweight")], 40) == ({"ZZZ": 2}, 0)


def test_reject_incomplete_or_unsafe_inputs():
    x = Candidate("A", 2, 10, "Hold", .99, (2, 2, 2))
    assert allocate_cash([x], 99) == ({}, 99)
    for change in [dict(unit_cost=0), dict(quantity=-1), dict(thesis=(5, 2, 2)),
                   dict(rating="Sell"), dict(screen=float("nan")), dict(thesis=())]:
        with pytest.raises(ValueError):
            allocate_cash([replace(x, eligible=True, **change)], 100)
    with pytest.raises(ValueError):
        allocate_cash([x, x], 100)
    with pytest.raises(ValueError):
        allocate_cash([], -1)
