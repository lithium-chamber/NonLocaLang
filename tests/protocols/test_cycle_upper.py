"""Independent angle evaluations for the one-entangled-origin bound."""
from fractions import Fraction
from itertools import product
from math import atan, cos, sin

import pytest

from nonlocalgames.protocols import cycle_upper


def test_strict_ceiling_and_failure_on_coarse_subdivision(monkeypatch):
    assert cycle_upper.one_entangled_ceiling() == Fraction(737, 1000)
    monkeypatch.setattr(cycle_upper, "_INTERVALS", 1)
    with pytest.raises(ArithmeticError, match="bound"):
        cycle_upper.one_entangled_ceiling()


def _g(a):
    return -.237 - .476*a - .447*a**2 + .361*a**3 + .605*a**4


def test_transformed_polynomials_and_direct_trigonometric_slacks():
    angles = []
    for i in (0, 2, 3, 6, 7, 13, 20, 31):
        columns = cycle_upper._angle_polynomials(i)
        for x in (0, 1, 3, None):  # None selects the leading coefficient at infinity
            u = (i + (1 if x is None else x/(1+x))) / 32
            alpha = 4*atan(u)
            angles.append(alpha)
            a = cos(alpha)
            w, z, g, c, s = (p[16] if x is None else sum(k*x**j for j, k in enumerate(p))
                             for p in columns)
            assert (z/w, g/(1000*w), c/w, s/w) == pytest.approx(
                (a, _g(a), cos(alpha/2), sin(alpha/2)), abs=1e-13)
            assert _g(a) < -.05 - .1*a

    for alpha, beta in product(angles, repeat=2):
        a, d = cos(alpha), cos(beta)
        upper = .6775 + _g(a)*(d-.737) + _g(d)*(a-.737)
        assert sin((alpha+beta)/2) < upper
        assert cos((alpha-beta)/2) < upper + .449


def test_every_univariate_transform_by_exact_interpolation():
    # Each column has degree at most 16. Check 17 distinct points per
    # interval in a different coordinate convention, with no tolerances.
    for interval in range(32):
        columns = cycle_upper._angle_polynomials(interval)
        assert len(columns) == 5 and all(len(p) == 17 for p in columns)
        for point in range(17):
            den = 32*(point+1)
            num = interval*(point+1) + point
            element = Fraction(num, den)
            c = (1-element**2)/(1+element**2)
            s = 2*element/(1+element**2)
            a = 2*c**2-1
            g = -237 + a*(-476 + a*(-447 + a*(361 + a*605)))
            expected = (1, a, g, c, s)
            scale = (den**2 + num**2)**8
            for column, value in zip(columns, expected, strict=True):
                assert sum(v*point**i for i, v in enumerate(column)) == value*scale


def test_scope_is_the_minimum_over_five_conditional_biases():
    from nonlocalgames.protocols import WiringTarget, target_id
    from nonlocalgames.protocols.cycle_parity import cycle_parity_target

    threshold = cycle_parity_target("263/2000")
    result = cycle_upper.check_one_entangled_origin(threshold)
    assert result["truth"] == "disproved"
    assert result["strict_ceiling"] == result["minimum_bias"] == "737/1000"
    assert result["target_id"] == target_id(threshold)
    below = cycle_parity_target(Fraction(263, 2000) + Fraction(1, 2**180))
    perfect = cycle_parity_target(0)
    branches = dict(zip(perfect.arena.routes, perfect.behaviors, strict=True))
    branches[perfect.arena.routes[0]] = below.behaviors[0]
    asymmetric = WiringTarget(perfect.arena, branches)
    scoped = cycle_upper.check_one_entangled_origin(asymmetric)
    assert scoped["truth"] == "unknown"
    assert Fraction(scoped["minimum_bias"]) < Fraction(737, 1000)
    assert sum(map(Fraction, scoped["biases"]))/5 > Fraction(737, 1000)
