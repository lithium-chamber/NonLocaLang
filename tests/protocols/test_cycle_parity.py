"""Full branch laws, single-route controls and a shared independent parity strategy."""
from fractions import Fraction as F
from itertools import product

import pytest

from nonlocalgames.protocols import (
    WiringTarget, assess_wiring, classical_from_dict, classical_to_dict, target_from_dict,
    target_to_dict,
)
from nonlocalgames.protocols.cycle_parity import (
    cycle_parity_branch_strategy, cycle_parity_quarter_strategy, cycle_parity_target,
)


_ABC, _ACB = (2, 0, 1), (1, 2, 0)
_PAIRS = {(1, 0, 2): (0, 1), (2, 1, 0): (0, 2), (0, 2, 1): (1, 2)}
_ROUTES = tuple(sorted((_ABC, _ACB, *_PAIRS)))


@pytest.mark.parametrize("error", [F(0), F(1, 7), F(1, 4), F(1, 2), F(1)])
def test_all_40_cells_and_every_shared_view(error):
    target = cycle_parity_target(error)
    assert target.arena.routes == _ROUTES
    assert target.arena.scenario.input_sizes == (1, 1, 1)
    assert target.arena.scenario.output_sizes == (2, 2, 2)
    assert target_from_dict(target_to_dict(target)) == target
    for route, behavior in zip(_ROUTES, target.behaviors, strict=True):
        for (a, b, c), p in zip(product(range(2), repeat=3), behavior.probabilities, strict=True):
            if route in _PAIRS:
                i, j = _PAIRS[route]
                bits = (a, b, c)
                expected = (1 - error if bits[i] != bits[j] else error) / 2
                assert p == (0 if bits[3-i-j] else expected)
            else:
                assert p == (error if a ^ b ^ c else 1 - error) / 4
        for i, sender in enumerate(route):
            marginal = behavior.marginal((i,), (0, 0, 0))
            assert marginal[1,] == (0 if sender == i else F(1, 2))
    result = assess_wiring(target)
    assert result.truth == "unknown" and result.execution == "completed"
    assert result.counterexample is None and result.rule == "local_marginals_consistent.v1"


@pytest.mark.parametrize("error", [0, "3/17", F(1, 4), 1])
def test_branch_specific_witnesses_are_bound_to_singleton_arenas(error):
    target = cycle_parity_target(error)
    for route, behavior in zip(target.arena.routes, target.behaviors, strict=True):
        strategy = cycle_parity_branch_strategy(route, error)
        assert strategy.arena.routes == (route,)
        assert strategy.preparations == ((F(1, 2), 0, 0, F(1, 2)),) * 3
        branch = WiringTarget(strategy.arena, {route: behavior})
        assert strategy.evaluate() == branch
        assert assess_wiring(branch, strategy=strategy).truth == "proved"
        mismatch = assess_wiring(target, strategy=strategy)
        assert mismatch.execution == "invalid_evidence" and mismatch.truth == "unknown"


def test_shared_quarter_strategy_replays_with_all_origins_independent():
    target = cycle_parity_target("1/4")
    strategy = cycle_parity_quarter_strategy()
    assert strategy.keep_sizes == strategy.send_sizes == (4, 4, 4)
    law = tuple(F(1, 4) if i == j else 0 for i, j in product(range(4), repeat=2))
    assert strategy.preparations == (law,) * 3
    assert set(strategy.responses) == set(product(range(3), repeat=2))
    assert strategy.evaluate() == target
    restored = classical_from_dict(target.arena, classical_to_dict(strategy))
    result = assess_wiring(target, strategy=restored)
    assert result.truth == "proved" and result.execution == "completed"
    assert result.strategy_id and result.rule == "joint_strategy_match.v1"
    mismatch = assess_wiring(cycle_parity_target(), strategy=strategy)
    assert mismatch.truth == "unknown" and mismatch.rule == "candidate_differs.v1"


def test_each_private_mark_pattern_selects_the_expected_failed_cycles():
    strategy = cycle_parity_quarter_strategy()
    for marks in product(range(2), repeat=3):
        neighbors = tuple((i + (1 if s else -1)) % 3 for i, s in enumerate(marks))
        failures = {route for route, (i, j) in _PAIRS.items()
                    if neighbors[i] == j and neighbors[j] == i}
        if marks in ((0, 0, 0), (0, 0, 1)):
            failures.add(_ABC)
        if marks in ((1, 1, 1), (0, 0, 1)):
            failures.add(_ACB)
        for bits in product(range(2), repeat=3):
            ports = [2*s + b for s, b in zip(marks, bits, strict=True)]
            observed = set()
            for route in _ROUTES:
                parity = 0
                for i, j in enumerate(route):
                    index = 2 * (4 * ports[i] + ports[j])
                    row = strategy.responses[i, j][index:index+2]
                    assert row in ((1, 0), (0, 1))
                    parity ^= row.index(1)
                if parity != int(route in _PAIRS):
                    observed.add(route)
            assert observed == failures


@pytest.mark.parametrize("error", [True, False, 0.25, None, -1, F(1001, 1000), "1/0", "1e9999999"])
def test_error_must_be_an_exact_probability(error):
    with pytest.raises((TypeError, ValueError)):
        cycle_parity_target(error)
    with pytest.raises((TypeError, ValueError)):
        cycle_parity_branch_strategy(_ABC, error)


@pytest.mark.parametrize("route", [(0, 1, 2), (0, 0, 1), (1, 0), (2, False, 1), (2, 0, 1.0)])
def test_reject_invalid_or_idle_branch(route):
    with pytest.raises(ValueError):
        cycle_parity_branch_strategy(route)
