"""Independent Bell-block checks and a rational bracket for the fixed-pair optimum."""
from fractions import Fraction as F
from itertools import product

import pytest
import sympy as sp

from nonlocalgames.protocols.cycle_flagged import fixed_pair_bracket, flagged_cycle_strategy
from nonlocalgames.protocols.cycle_parity import cycle_parity_target
from nonlocalgames.protocols.parity_search import find_wiring_parity
from nonlocalgames.protocols.quantum import ExactQuantumWiringStrategy
from nonlocalgames.protocols.wiring_parity import verify_wiring_parity


_LOW = F(73_398_959_235, 10**11)
_HIGH = F(73_398_959_236, 10**11)


def test_exact_bracket_via_sine_triple_angle():
    assert fixed_pair_bracket() == (_LOW, _HIGH)
    # r = sin(arcsin(t)/3) increases from 0 to 1/2. The three-step
    # ceiling minus t has the sign of sqrt(3(1-r²)) - t(2+r).
    r = F(271_283_142_916, 10**12)
    assert 0 < r < F(1, 2)
    assert _LOW < 3*r - 4*r**3 < _HIGH
    assert (_LOW*(2+r))**2 < 3*(1-r*r) < (_HIGH*(2+r))**2


def _matrix(value):
    assert not any(entry for row in value.imag for entry in row)
    return sp.Matrix(value.real)


def _bell(left, right):
    return (left.T * right).trace() / 2


def _check_blocks(strategy, t):
    p, q = (1+t)/2, (1-t)/2
    assert strategy.keep_sizes == strategy.send_sizes == (2, 4, 2)
    alice, bob, charlie = map(_matrix, strategy.preparations)
    ket = sp.Matrix([1, 0, 0, 1])
    assert alice == ket * ket.T / 2
    expected = sp.zeros(16)
    for flag, weight in enumerate((p, q)):
        for mask in (0, 1):
            j = 5*(2*flag+mask)
            expected[j, j] = weight/2
    assert bob == expected
    assert charlie == sp.diag(1, 0, 0, 1)/2

    signs = {}
    assert set(strategy.responses) == set(product(range(3), repeat=2))
    for key, (povm,) in strategy.responses.items():
        plus, minus = map(_matrix, povm)
        assert plus + minus == sp.eye(plus.rows)
        signs[key] = plus - minus
    for i, size in enumerate(strategy.keep_sizes):
        assert signs[i, i] == sp.eye(size**2)

    # Read the unmasked qubit blocks and reconstruct all signs, including
    # the blocks where the mask flips and the off-block zero entries.
    z = sp.diag(1, -1)
    v = -signs[2, 0][:2, :2]
    a = [signs[0, 1][i::4, i::4] for i in (0, 2)]
    d = [-signs[1, 0][i:i+2, i:i+2] for i in (0, 4)]
    assert signs[0, 2] == sp.kronecker_product(z, z)
    assert signs[2, 0] == sp.diag(-v, v)
    assert signs[0, 1] == (sp.kronecker_product(a[0], sp.diag(1, -1, 0, 0))
                           + sp.kronecker_product(a[1], sp.diag(0, 0, 1, -1)))
    assert signs[1, 0] == sp.diag(-d[0], d[0], -d[1], d[1])
    assert signs[1, 2] == -sp.kronecker_product(sp.diag(z, z), z)
    assert signs[2, 1] == sp.kronecker_product(z, sp.diag(z, -z))
    for op in (v, *a, *d):
        assert op.T == op and op.trace() == 0
        assert op[0, 0]**2 + op[0, 1]**2 <= 1

    assert _bell(v, z) == p-q == t
    for flag, sign in enumerate((1, -1)):
        # ACB, AB and ABC, with the desired parity included in each bias.
        assert (_bell(v, a[flag]) == _bell(a[flag], d[flag])
                == _bell(d[flag], -sign*z))
    assert p*_bell(v, a[0]) + q*_bell(v, a[1]) == t


@pytest.mark.parametrize("t", [F(11, 15), _LOW])
def test_exact_point_and_classical_parity_exclusion(t):
    strategy = flagged_cycle_strategy() if t == F(11, 15) else flagged_cycle_strategy(str(t))
    assert isinstance(strategy, ExactQuantumWiringStrategy)
    _check_blocks(strategy, t)
    target = strategy.evaluate()
    error = (1-t)/2
    assert target == cycle_parity_target(error)
    assert len(target.behaviors) == 5
    for route, branch in zip(target.arena.routes, target.behaviors, strict=True):
        idle = [i for i, j in enumerate(route) if i == j]
        for output, value in zip(product((0, 1), repeat=3), branch.probabilities, strict=True):
            bias = -t if idle else t
            expected = (1 + (-1)**sum(output)*bias) / 2**(3-len(idle))
            assert value == (0 if any(output[i] for i in idle) else expected)
    result = find_wiring_parity(target)
    assert result.truth == "disproved" and result.errors == (error,)*5
    assert result.total_error == 5*error < 1
    assert verify_wiring_parity(target, result.certificate.to_dict()) == result


@pytest.mark.parametrize("bad", [
    str(_HIGH), F(3, 4), F(1, 2)-F(1, 2**100), 1, 2, -1, False, True, None, 0.7, "1/0", "1e999999",
])
def test_no_false_witness_above_fixed_pair_cap_or_outside_domain(bad):
    with pytest.raises((TypeError, ValueError)):
        flagged_cycle_strategy(bad)


@pytest.mark.parametrize("bad", [True, False, 0, -1, 257, 1.0, "64", None])
def test_precision_is_a_bounded_integer(bad):
    with pytest.raises((TypeError, ValueError)):
        flagged_cycle_strategy(precision=bad)


def test_low_precision_failure_does_not_exclude_the_half_bias():
    with pytest.raises(ValueError, match="contraction bound"):
        flagged_cycle_strategy("1/2", precision=1)
    strategy = flagged_cycle_strategy("1/2", precision=256)
    assert strategy.evaluate() == cycle_parity_target(F(1, 4))
