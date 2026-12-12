"""Five-route quantum output laws and an exact classical parity exclusion."""
from fractions import Fraction as F
from itertools import product

import pytest
import sympy as sp

from nonlocalgames.protocols import assess_wiring, target_id
from nonlocalgames.protocols.cycle_parity import cycle_parity_target
from nonlocalgames.protocols.cycle_quantum import cycle_parity_quantum_strategy
from nonlocalgames.protocols.parity_search import find_wiring_parity
from nonlocalgames.protocols.quantum import ExactQuantumWiringStrategy
from nonlocalgames.protocols.wiring_parity import verify_wiring_parity
from nonlocalgames.quantum.exact import RationalMatrix


_AB, _AC, _BC = (1, 0, 2), (2, 1, 0), (0, 2, 1)
_ABC, _ACB = (2, 0, 1), (1, 2, 0)
_R = F(39, 50)


def _bracket():
    lo, hi = F(0), F(1)
    for _ in range(100):
        mid = (lo + hi) / 2
        if mid**4 + mid**2 < 1:
            lo = mid
        else:
            hi = mid
    return lo, hi


_INSIDE, _OUTSIDE = _bracket()


def _matrix(m):
    return sp.Matrix(m.real) + sp.I * sp.Matrix(m.imag)


def _check_laws(target, r, flipped=()):
    # Idle outputs are fixed. On a moving cycle of length k, each string
    # has mass (1 + (-1)^parity * correlator) / 2^k.
    signs = {_AB: -1, _AC: -1, _BC: -1, _ABC: 1, _ACB: 1}
    assert set(target.arena.routes) == signs.keys()
    for route, behavior in zip(target.arena.routes, target.behaviors, strict=True):
        mean = signs[route] * r**2 * (-1 if route in flipped else 1)
        idle = tuple(i for i in range(3) if i == route[i])
        for output, p in zip(product((0, 1), repeat=3), behavior.probabilities, strict=True):
            expected = (1 + (-1)**sum(output) * mean) / 2**(3 - len(idle))
            assert p == (0 if any(output[i] for i in idle) else expected)


def test_exact_sources_and_conditional_signs_in_each_local_view():
    strategy = cycle_parity_quantum_strategy()
    assert strategy.keep_sizes == strategy.send_sizes == (2, 2, 2)
    a, b, c = map(_matrix, strategy.preparations)
    ket = sp.Matrix([1, 0, 0, 1])
    assert a == ket * ket.H / 2
    assert b == c == sp.diag(1, 0, 0, 1) / 2
    assert set(strategy.responses) == set(product(range(3), repeat=2))
    signs = {}
    for key, (povm,) in strategy.responses.items():
        plus, minus = map(_matrix, povm)
        assert plus + minus == sp.eye(4)
        signs[key] = plus - minus
    for i in range(3):
        assert signs[i, i] == sp.eye(4)

    # Project onto the classical bit value. The remaining 2×2 block
    # acts on one of A's two qubits. All cross-bit coherences vanish.
    x, z = sp.Matrix([[0, 1], [1, 0]]), sp.diag(1, -1)
    for bit in range(2):
        sign = (-1)**bit
        for i, observable in ((1, z), (2, x)):
            assert signs[0, i][bit::2, bit::2] == sign * observable
            assert signs[0, i][bit::2, 1-bit::2] == sp.zeros(2)
        rows = slice(2*bit, 2*bit+2)
        for i, observable in ((1, -_R**2*z - _R*x), (2, _R*z - _R**2*x)):
            assert signs[i, 0][rows, rows] == sign * observable
            assert signs[i, 0][rows, slice(2-2*bit, 4-2*bit)] == sp.zeros(2)
    assert signs[1, 2] == -signs[2, 1] == sp.diag(_R, -_R, -_R, _R)


def test_default_quantum_witness_and_classical_exclusion_share_one_target():
    strategy = cycle_parity_quantum_strategy()
    target = strategy.evaluate()
    _check_laws(target, _R)
    delta = F(979, 5000)
    assert target == cycle_parity_target(delta)
    assert delta < F(1, 5)
    exclusion = find_wiring_parity(target)
    assert exclusion.truth == "disproved"
    assert exclusion.target_id == target_id(target)
    assert exclusion.errors == (delta,) * 5
    assert exclusion.total_error == F(979, 1000)
    assert verify_wiring_parity(target, exclusion.certificate.to_dict()) == exclusion
    assert assess_wiring(target, strategy=strategy).execution == "invalid_evidence"


@pytest.mark.parametrize("r", [F(0), F(1, 3), F(3, 4), _INSIDE])
def test_all_40_cells_from_unbiased_noise_to_the_contraction_bound(r):
    target = cycle_parity_quantum_strategy(r).evaluate()
    _check_laws(target, r)
    assert target == cycle_parity_target((1 - r*r) / 2)


def test_bell_phase_and_directed_output_sign_have_different_route_signatures():
    strategy = cycle_parity_quantum_strategy()
    bell_minus = RationalMatrix([["1/2", 0, 0, "-1/2"], [0]*4, [0]*4, ["-1/2", 0, 0, "1/2"]])
    phase = ExactQuantumWiringStrategy(
        strategy.arena, strategy.keep_sizes, strategy.send_sizes,
        (bell_minus, *strategy.preparations[1:]), dict(strategy.responses))
    _check_laws(phase.evaluate(), _R, flipped=(_AC, _ABC))

    responses = dict(strategy.responses)
    responses[1, 2] = (responses[1, 2][0][::-1],)
    swapped = ExactQuantumWiringStrategy(strategy.arena, strategy.keep_sizes, strategy.send_sizes,
                                         strategy.preparations, responses)
    _check_laws(swapped.evaluate(), _R, flipped=(_BC, _ACB))


def test_contraction_uses_exact_inequality_even_with_a_subprecision_bracket():
    assert _INSIDE**4 + _INSIDE**2 < 1 < _OUTSIDE**4 + _OUTSIDE**2
    assert _OUTSIDE - _INSIDE == F(1, 2**100)
    with pytest.raises(ValueError):
        cycle_parity_quantum_strategy(_OUTSIDE)


@pytest.mark.parametrize("bad", [False, True, 0.78, None, -1, F(-1, 10), F(4, 5), 1, 2,
                                "1/0", "1e999999"])
def test_exact_contraction_check_rejects_inexact_and_out_of_range_values(bad):
    with pytest.raises((ValueError, TypeError)):
        cycle_parity_quantum_strategy(bad)
