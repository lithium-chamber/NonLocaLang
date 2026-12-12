"""Audit the five-cycle endpoint grid using a single integer scale for every box."""
from itertools import product
from math import gcd, lcm, prod

from nonlocalgames.protocols.cycle_boundary import boundary_certificate


def test_integer_grid_lower_bound_and_minimizers():
    n = 24
    # [6/24,18/24] covers the full p(1-p) >= 1/5 interval.
    assert 5*6*(n-6) < n*n
    scale = 5*lcm(*range(7, 19))
    unit = scale**3
    bounds = {}
    impossible = set()
    for box in product(range(6, 18), repeat=3):
        # For the edge i -> j, the largest endpoint masses in this box
        # are (box[i]+1)/n and (n-box[j])/n. Bound both required shares.
        x, y = [0]*3, [0]*3
        for i, j in ((0, 1), (1, 2), (2, 0)):
            left, right = box[i]+1, n-box[j]
            x[i], rx = divmod(n*scale, 5*right)
            y[j], ry = divmod(n*scale, 5*left)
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
        assert 5*total > unit
        bounds[box] = total

    low = min(bounds.values())
    divisor = gcd(low, unit)
    minimizers = sorted(box for box, score in bounds.items() if score == low)
    assert len(impossible) == 12 and not impossible.intersection(minimizers)
    assert minimizers == [(10, 10, 10), (13, 13, 13)]
    certificate = boundary_certificate()
    assert certificate.subdivisions == n
    assert certificate.eligible_boxes == len(bounds) == 366
    assert certificate.minimizer == minimizers[0]
    assert certificate.lower_bound.numerator == low//divisor == 2_296_944
    assert certificate.lower_bound.denominator == unit//divisor == 11_413_325
