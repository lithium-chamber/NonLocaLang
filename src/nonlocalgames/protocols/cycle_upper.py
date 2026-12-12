"""Integer certificate for the five-route bound with at most one entangled origin.

After conditioning on the two independent separable labels, let a = cos(alpha)
and d = cos(beta) denote the two pair biases involving the entangled origin.
The report bounds the mean of the two triangle biases by H, where H is
sin((alpha+beta)/2) if the remaining pair succeeds and cos((alpha-beta)/2)
if it fails.  For the failure indicator I this module certifies

    H <= .6775 + .449 I + g(a)(d-.737) + g(d)(a-.737),
    g(a) <= -.05 - .1 a.

All decimals here are exact.  The entries of _G are the coefficients of
1000 g in ascending order.  The checker uses no floating-point arithmetic.
"""
from fractions import Fraction
from itertools import combinations_with_replacement

_G = (-237, -476, -447, 361, 605)
_THRESHOLD = 737  # thousandths
_INTERVALS = 32


def _multiply(left, right):
    """Univariate multiplication with the constant coefficient first."""
    result = [0] * (len(left) + len(right) - 1)
    for i, a in enumerate(left):
        for j, b in enumerate(right):
            result[i + j] += a*b
    return result


def _angle_polynomials(i):
    """Clear denominators on interval i of u = tan(alpha/4) in [0,1].

    Write u = N/D = (i + (i+1)x)/(32(1+x)), with x nonnegative.
    The upper endpoint is the limit at infinity.  For R = D^2 + N^2
    return R^8 times (1, a, 1000 g(a), cos(alpha/2), sin(alpha/2)).
    Each polynomial has degree at most 16.
    """
    n, d = [i, i+1], [_INTERVALS, _INTERVALS]
    nn, dd = _multiply(n, n), _multiply(d, d)
    r = [x + y for x, y in zip(dd, nn, strict=True)]
    c = [x - y for x, y in zip(dd, nn, strict=True)]
    s = [2*x for x in _multiply(n, d)]
    # cos(alpha) = (c^2 - s^2) / R^2.
    numerator = [x - y for x, y in zip(_multiply(c, c), _multiply(s, s), strict=True)]
    powers = [[1]]
    for _ in range(8):
        powers.append(_multiply(powers[-1], r))
    terms = [powers[8]]
    power = [1]
    for j in range(1, 5):
        power = _multiply(power, numerator)
        terms.append(_multiply(power, powers[8-2*j]))
    g = [sum(k*v for k, v in zip(_G, column, strict=True))
         for column in zip(*terms, strict=True)]
    return terms[0], terms[1], g, _multiply(c, powers[7]), _multiply(s, powers[7])


def one_entangled_ceiling() -> Fraction:
    """Return a strict upper bound on the minimum of the five signed biases."""
    rows = []
    for i in range(_INTERVALS):
        for w, a, g, c, s in zip(*_angle_polynomials(i), strict=True):
            if w <= 0 or -50*w - 100*a - g <= 0:
                raise ArithmeticError("Failed affine bound for g")
            rows.append((w, 1000*a - _THRESHOLD*w, g, c, s))

    # Every product of two rows is one bivariate coefficient on one box.
    # Symmetry covers the reversed order.  Positive coefficients prove
    # positivity for all nonnegative x,y, including the scaled endpoint limits.
    scale = 2 * 1000**2
    base, bonus = 1_355_000, 898_000  # scale times .6775 and .449
    for (w, a, g, ca, sa), (v, d, h, cb, sb) in combinations_with_replacement(rows, 2):
        bound = base*w*v + 2*(g*d + h*a)
        if bound <= scale*(sa*cb + ca*sb):
            raise ArithmeticError("Failed sine bound for opposite signs")
        if bound + bonus*w*v <= scale*(ca*cb + sa*sb):
            raise ArithmeticError("Failed cosine bound for equal signs")

    # If all five biases reached t, independence of a,d would make the
    # expectations of both g terms nonpositive, and E[I] <= (1-t)/2.
    t = Fraction(_THRESHOLD, 1000)
    if base + bonus*(1-t)/2 >= scale*t:
        raise ArithmeticError("Triangle estimate does not contradict the assumed minimum")
    return t


def check_one_entangled_origin(target, *, max_scalar_bits=4096):
    """Exclude models with at most one entangled source on the five fixed parity tests.

    The two remaining sources may be independent separable quantum states.
    No additional common random selector or route-dependent preparation is allowed.
    """
    from ..core.scalar_wire import scalar_string
    from .cycle_boundary import _cycle_errors
    from .serialization import target_id

    biases = tuple(1-2*error for error in _cycle_errors(target, max_scalar_bits))
    ceiling = one_entangled_ceiling()
    return {"schema": "nonlocalgames.one_entangled_origin_result.v1",
            "resource": "independent_tensor_wiring_at_most_one_entangled_origin.v1",
            "target_id": target_id(target), "biases": list(map(scalar_string, biases)),
            "minimum_bias": scalar_string(min(biases)), "strict_ceiling": scalar_string(ceiling),
            "truth": "disproved" if min(biases) >= ceiling else "unknown"}
