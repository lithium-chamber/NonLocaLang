"""Audit the five-cycle endpoint and robust grids with integer box arithmetic."""
from fractions import Fraction as F
from itertools import product
from math import gcd, lcm, prod

from nonlocalgames.protocols.cycle_boundary import boundary_certificate
from nonlocalgames.protocols.cycle_robust import robust_certificate


def _audit_grid(certificate, n, minimum, maximum):
    # [1/4,3/4] covers the full p(1-p) >= minimum interval.
    low_index, high_index = n//4, 3*n//4
    p, q = minimum
    assert n % 4 == 0 and q*low_index*high_index < p*n*n
    scale = q*lcm(*range(low_index+1, high_index+1))
    unit = scale**3
    bounds = {}
    impossible = set()
    for box in product(range(low_index, high_index), repeat=3):
        # For the edge i -> j, the largest endpoint masses in this box
        # are (box[i]+1)/n and (n-box[j])/n. Bound both required shares.
        x, y = [0]*3, [0]*3
        for i, j in ((0, 1), (1, 2), (2, 0)):
            left, right = box[i]+1, n-box[j]
            x[i], rx = divmod(p*n*scale, q*right)
            y[j], ry = divmod(p*n*scale, q*left)
            assert rx == ry == 0
        if any(n*x[i] > (a+1)*scale or n*y[i] > (n-a)*scale for i, a in enumerate(box)):
            continue

        slack = [scale - u - v for u, v in zip(x, y, strict=True)]
        if min(slack) < 0:
            # The pairwise box filter is only necessary. Keep these formal
            # scores in the minimum even though the site cannot fit both shares.
            impossible.add(box)
        m = [min(u, v) for u, v in zip(x, y, strict=True)]
        total = prod(x) + prod(y)
        for i, j, k in ((0, 1, 2), (1, 2, 0), (2, 0, 1)):
            # With the other sites' minima frozen, the slopes in the two
            # shares at i are x_j*x_k - m_j*m_k and y_j*y_k - m_j*m_k.
            weight = m[j]*m[k]
            assert 0 < weight <= min(x[j]*x[k], y[j]*y[k])
            total += slack[i]*weight
        assert maximum[1]*total > maximum[0]*unit
        bounds[box] = total

    low = min(bounds.values())
    divisor = gcd(low, unit)
    minimizers = sorted(box for box, score in bounds.items() if score == low)
    assert not impossible.intersection(minimizers)
    assert certificate.subdivisions == n
    assert certificate.eligible_boxes == len(bounds)
    assert certificate.minimizer == minimizers[0]
    assert certificate.lower_bound.numerator == low//divisor
    assert certificate.lower_bound.denominator == unit//divisor
    return len(impossible), minimizers


def test_integer_grid_lower_bound_and_minimizers():
    certificate = boundary_certificate()
    impossible, minimizers = _audit_grid(certificate, 24, (1, 5), (1, 5))
    assert impossible == 12 and certificate.eligible_boxes == 366
    assert minimizers == [(10, 10, 10), (13, 13, 13)]
    assert certificate.lower_bound.numerator == 2_296_944
    assert certificate.lower_bound.denominator == 11_413_325


def test_robust_trimming_and_strict_grid_clearance():
    proof = robust_certificate()
    epsilon = proof.epsilon
    assert epsilon == F(1, 10**9)
    assert (proof.pair_loss, proof.total_loss) == (F(9, 2000), F(3, 500))
    assert (proof.minimum, proof.maximum) == (F(157, 800), F(161, 800))

    # Each source affects both triangles and two incident pairs. Keep
    # normalization and three of these means fixed. A kernel direction
    # can be signed to make the fourth mean nonincreasing.
    rates = 5
    assert proof.support == 4
    # Three or more failures cost at least two beyond the first.
    ceiling = F(1, 5) + epsilon
    assert proof.threshold == ceiling
    bad_mass = (rates*ceiling-1)/2
    assert bad_mass == 5*epsilon/2
    # Deleting the smallest atom r of a bad triple charges r^3 to that
    # distinct triple. For k deletions the cubed loss is at most k² times
    # the total charge. Thus no site can lose all its mass.
    assert proof.support**2 * bad_mass < 1
    per_site = proof.support - 1
    assert (2*per_site)**2 * bad_mass < proof.pair_loss**3
    assert (3*per_site)**2 * bad_mass < proof.total_loss**3
    # A pair event depends on two sources only. The triangle can depend
    # on all three. Use the corresponding conditioning mass for each.
    floor = 1 - (rates-1)*ceiling
    assert floor == F(1, 5) - 4*epsilon
    assert (floor-proof.pair_loss)/(1-proof.pair_loss) > proof.minimum
    assert ceiling/(1-proof.total_loss) < proof.maximum

    d = proof.minimum
    assert d > F(3, 16)
    capacity = 1 - 4*d*(1-d)
    assert capacity > 0 and d/capacity > F(1, 2)
    assert 2*d/F(3, 4) > F(1, 2)
    impossible, minimizers = _audit_grid(proof.box, 48, (157, 800), (161, 800))
    assert impossible == 18 and proof.box.eligible_boxes == 2244
    assert minimizers == [(20, 20, 20), (27, 27, 27)]
    assert proof.box.lower_bound == F(39_463_049, 196_000_000) > proof.maximum
