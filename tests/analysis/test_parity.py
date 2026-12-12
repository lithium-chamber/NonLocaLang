"""Compare exact parity search with enumeration of all subsets of input equations."""
from collections import Counter
from fractions import Fraction as F
from itertools import combinations, product
from random import Random

import pytest

from nonlocalgames.analysis.parity import (
    ParityBudgetExceeded, ParityEquation, ParityLimits, find_parity_obstruction,
)


def _contradiction_cost(rows, selected):
    # Count literal occurrences in the original equations, independent of
    # binary masks, elimination pivots and path reconstruction.
    if sum(rows[i].parity for i in selected) % 2 != 1:
        return None
    counts = Counter(v for i in selected for v in rows[i].variables)
    if any(n % 2 for n in counts.values()):
        return None
    return sum((F(rows[i].error) for i in selected), F(0))


def _optimum(rows):
    best = None
    for n in range(1, len(rows) + 1):
        for subset in combinations(range(len(rows)), n):
            cost = _contradiction_cost(rows, subset)
            if cost is not None and cost < 1 and (best is None or cost < best):
                best = cost
    return best


def _compare(rows):
    indices = find_parity_obstruction(rows)
    best = _optimum(rows)
    if best is None:
        assert indices is None, rows
    else:
        assert isinstance(indices, tuple) and indices, rows
        assert all(type(i) is int and 0 <= i < len(rows) for i in indices)
        assert len(set(indices)) == len(indices)
        assert _contradiction_cost(rows, indices) == best, (rows, indices)
    return indices


def test_exhaustive_two_variable_systems():
    # Each of the six possible equations is absent, exact or noisy.
    forms = tuple(product(((0,), (1,), (0, 1)), (0, 1)))
    for costs in product((None, F(0), F(1, 4), F(1, 2)), repeat=len(forms)):
        rows = tuple(ParityEquation(variables, bit, cost)
                     for (variables, bit), cost in zip(forms, costs, strict=True) if cost is not None)
        _compare(rows)


def test_random_overlapping_equations_and_permutations():
    rng = Random(28097)
    for _ in range(100):
        count = rng.randint(1, 6)
        rows = []
        for _ in range(rng.randint(1, 9)):
            variables = tuple(rng.sample(range(count), rng.randint(1, count)))
            cost = rng.choice((F(0), F(0), F(1), F(1, 3), F(1, 11), F(5, 8), F(1, 23)))
            rows.append(ParityEquation(variables, rng.randrange(2), cost))
        _compare(tuple(rows))
        _compare(tuple(reversed(rows)))


def test_positive_edges_coincide_only_after_reduction_then_lift_to_original_rows():
    rows = (ParityEquation((0, 1), 1, F(0)),
            ParityEquation((1, 2), 0, F(0)),
            ParityEquation((2, 0), 1, F(0)),
            ParityEquation((2, 3), 1, F(1, 3)),
            ParityEquation((0, 3), 0, F(1, 9)),
            ParityEquation((3, 0), 0, F(1, 2)),
            ParityEquation((3, 2), 0, F(1, 7)))
    selected = _compare(rows)
    assert {i for i in selected if rows[i].error} == {4, 6}
    assert _contradiction_cost(rows, selected) == F(1, 9) + F(1, 7)


def test_cheaper_indirect_contradiction_replaces_the_first_candidate():
    rows = (ParityEquation((0,), 0, F(0)), ParityEquation((0,), 1, F(2, 3)),
            ParityEquation((0, 1), 0, F(1, 11)), ParityEquation((1,), 1, F(1, 13)))
    assert set(_compare(rows)) == {0, 2, 3}


def test_sparse_indices_dependent_duplicates_and_opposing_rhs():
    rows = (ParityEquation((255, 17), 0, F(1, 4)), ParityEquation((17, 255), 0, F(1, 4)),
            ParityEquation((255, 17), 1, F(1, 3)))
    assert _compare(rows[:2]) is None
    selected = _compare(rows)
    assert len(selected) == 2 and 2 in selected
    with pytest.raises(ParityBudgetExceeded, match="max_variables"):
        find_parity_obstruction(rows, limits=ParityLimits(max_variables=255))


def test_strict_cutoff_does_not_round_away_an_arbitrarily_small_violation():
    for offset in (-1, 0, 1):
        cost = F(1, 2) + F(offset, 2**240)
        rows = (ParityEquation((0,), 0, F(1, 2)), ParityEquation((0,), 1, cost))
        assert (_compare(rows) is None) == (offset >= 0)


def test_zero_cost_dependency_needs_no_positive_search_budget():
    rows = (ParityEquation((2, 0), 1, F(0)), ParityEquation((0, 1), 1, F(0)),
            ParityEquation((1, 2), 0, F(0)), ParityEquation((1, 2), 1, F(0)))
    limits = ParityLimits(max_states=1, max_transitions=1)
    assert find_parity_obstruction(rows[:3], limits=limits) is None
    indices = find_parity_obstruction(rows, limits=limits)
    assert _contradiction_cost(rows, indices) == 0


def test_exhausted_search_is_distinct_from_no_strict_violation():
    rows = (ParityEquation((0,), 0, F(1, 3)), ParityEquation((0,), 1, F(1, 5)))
    for name in ("max_equations", "max_states", "max_transitions"):
        with pytest.raises(ParityBudgetExceeded, match=name):
            find_parity_obstruction(rows, limits=ParityLimits(**{name: 1}))
    with pytest.raises(ValueError, match="max_bits"):
        find_parity_obstruction(rows, limits=ParityLimits(max_scalar_bits=2))
    # Both individual costs fit in three bits, their sum 8/15 does not.
    with pytest.raises(ValueError, match="max_bits"):
        find_parity_obstruction(rows, limits=ParityLimits(max_scalar_bits=3))


@pytest.mark.parametrize("field", tuple(ParityLimits.__dataclass_fields__))
def test_invalid_search_limits(field):
    for value in (0, -1, True, 1.5):
        with pytest.raises(ValueError, match=field):
            ParityLimits(**{field: value})


@pytest.mark.parametrize("bad", [
    None, ((0,), 1, 0), ParityEquation([], 1, 0), ParityEquation((), 0, 0),
    ParityEquation((0, 0), 1, 0), ParityEquation((False,), 1, 0),
    ParityEquation((-1,), 1, 0), ParityEquation((1.0,), 1, 0),
    ParityEquation((0,), True, 0), ParityEquation((0,), 2, 0),
    ParityEquation((0,), 1, True), ParityEquation((0,), 1, 0.5),
    ParityEquation((0,), 1, F(-1, 100)), ParityEquation((0,), 1, F(101, 100)),
])
def test_validate_all_rows_even_after_zero_cost_contradiction(bad):
    rows = (ParityEquation((0,), 0, F(0)), ParityEquation((0,), 1, F(0)), bad)
    with pytest.raises((ValueError, TypeError)):
        find_parity_obstruction(rows)


def test_invalid_container_and_policy():
    with pytest.raises(TypeError):
        find_parity_obstruction([])
    with pytest.raises(TypeError):
        find_parity_obstruction((), limits=None)
