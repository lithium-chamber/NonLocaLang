"""Biased marks with a single copied local coin and exact irrational-boundary controls."""
from collections import Counter
from fractions import Fraction as F
from itertools import product
from math import prod

import pytest

from nonlocalgames.protocols import assess_wiring, classical_from_dict, classical_to_dict
from nonlocalgames.protocols.cycle_parity import cycle_parity_biased_strategy, cycle_parity_target


def _toward_boundary(start):
    # The increasing map x -> 1/(3-x) preserves either side of its
    # smaller fixed point. Keep the two brackets closer than binary64 precision.
    for _ in range(32):
        start = 1 / (3 - start)
    return start


_ABOVE = _toward_boundary(F(13, 34))
_BELOW = _toward_boundary(F(8, 21))


def _expected(target, p):
    # Solve for the two coin trigger probabilities directly from the forward
    # triangle error and the probability of an error with all marks equal.
    q = 1 - p
    delta = p * q
    u = ((1 - 3*delta)/2 - p*delta) / (q - p)
    v = delta - u
    assert 0 <= u <= q*q and 0 <= v <= p*p
    triggers = u / (q*q), v / (p*p)
    mass = Counter()
    for marks in product(range(2), repeat=3):
        neighbors = tuple((i + (1 if s else -1)) % 3 for i, s in enumerate(marks))
        weight = prod(p if s else q for s in marks)
        trigger = triggers[marks[0]]
        for coin, *bits in product(range(2), repeat=4):
            w = coin if marks[0] == marks[1] else 0
            for route in target.arena.routes:
                outputs = []
                for i, j in enumerate(route):
                    if i == j:
                        outputs.append(0)
                        continue
                    reverse = (i, j) in ((0, 1), (1, 2), (2, 0))
                    mutual = neighbors[i] == j and neighbors[j] == i
                    value = bits[i] ^ bits[j] ^ int(reverse and not mutual)
                    outputs.append(value ^ w if i + j == 1 else value)
                mass[route, tuple(outputs)] += weight * (trigger if coin else 1 - trigger) / 8
    return mass


@pytest.mark.parametrize("p", [F(2, 5), F(13, 34), _ABOVE, F(499, 1000)])
def test_exact_full_behavior_and_independent_copied_laws(p):
    target = cycle_parity_target(p*(1-p))
    strategy = cycle_parity_biased_strategy(p)
    assert strategy.arena == target.arena
    assert strategy.send_sizes == strategy.keep_sizes == (8, 4, 4)
    for law, n in zip(strategy.preparations, strategy.keep_sizes, strict=True):
        assert all(mass == 0 for i, mass in enumerate(law) if i % (n + 1))
        diagonal = law[::n+1]
        assert sum(diagonal[n//2:]) == p
        assert diagonal[::2] == diagonal[1::2]
    # A encodes (mark, coin, bit). Multiply the two coin-on masses
    # by the independent probability that B has the corresponding mark.
    alice = strategy.preparations[0][::9]
    u, v = (1-p) * sum(alice[2:4]), p * sum(alice[6:8])
    assert u + v == p*(1-p)
    assert 2 * ((1-p)*u + p*v) == (1-p)**3 + p**3
    assert all(v in (0, 1) for table in strategy.responses.values() for v in table)
    expected = _expected(target, p)
    actual = strategy.evaluate()
    for route, row in zip(actual.arena.routes, actual.behaviors, strict=True):
        assert row.probabilities == tuple(expected[route, a] for a in product(range(2), repeat=3))
    assert actual == target


def test_default_witness_replays_only_at_its_own_error_rate():
    strategy = cycle_parity_biased_strategy()
    assert strategy == cycle_parity_biased_strategy("2/5")
    target = cycle_parity_target("6/25")
    witness = classical_from_dict(target.arena, classical_to_dict(strategy))
    result = assess_wiring(target, strategy=witness)
    assert result.truth == "proved" and result.execution == "completed"
    check = assess_wiring(cycle_parity_target("1/5"), strategy=witness)
    assert check.truth == "unknown" and check.rule == "candidate_differs.v1"
    assert cycle_parity_biased_strategy("1/2").evaluate() == cycle_parity_target("1/4")


def test_exact_brackets_for_the_limiting_error():
    assert 0 < _ABOVE - _BELOW < F(1, 10**27)
    for p, sign in ((_ABOVE, 1), (_BELOW, -1)):
        delta = p * (1-p)
        assert sign * (delta*(5-2*p) - 1) > 0
        assert sign * ((delta + 2)**2 - 5) > 0
    with pytest.raises(ValueError):
        cycle_parity_biased_strategy(_BELOW)


@pytest.mark.parametrize("p", [False, True, 0.4, None, 0, -1, 1, "1/0", "3/8",
                               F(8, 21), F(1, 2) + F(1, 2**120), "1e99999999"])
def test_reject_inexact_or_unsupported_mark_probabilities(p):
    with pytest.raises((TypeError, ValueError)):
        cycle_parity_biased_strategy(p)
