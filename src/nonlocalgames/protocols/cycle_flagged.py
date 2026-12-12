"""Equalize five parity biases with one Bell source and a copied flag at Bob."""
from fractions import Fraction
from math import isqrt

from ..core.scalar_wire import parse_rational
from ..quantum.exact import RationalMatrix
from ..quantum.exact.algebra import add, identity, kron, scale
from ..quantum.exact.references import _cat_state, _pauli, _povm
from .cycle_parity import _ARENA
from .quantum import ExactQuantumWiringStrategy


def _third(cosine, denominator):
    """Lower dyadic endpoint for cos(arccos(cosine)/3) on the increasing cubic branch."""
    lo, hi = denominator//2, denominator
    while hi-lo > 1:
        mid = (lo+hi)//2
        if 4*mid**3 - 3*mid*denominator**2 <= cosine*denominator**3:
            lo = mid
        else:
            hi = mid
    return Fraction(lo, denominator)


def _path_mean(t, denominator):
    p = (1+t)/2
    return p*_third(-t, denominator) + (1-p)*_third(t, denominator)


def fixed_pair_bracket() -> tuple[Fraction, Fraction]:
    """Bracket the optimal worst bias when the AC conditional bias is constant.

    The decreasing mean of the two optimal path scores crosses the diagonal
    once. Bound the two cosines by adjacent dyadics, without trigonometric
    floating-point evaluation.
    """
    lo, hi = (Fraction(k, 10**11) for k in (73398959235, 73398959236))
    denom = 2**64
    if _path_mean(lo, denom) <= lo or _path_mean(hi, denom) + Fraction(1, denom) >= hi:
        raise ArithmeticError("Unverified fixed-pair root bracket")
    return lo, hi


def _path(t, s, shrink, sigma, denom):
    # Coordinates in the orthogonal frame (−σZ, X). Set the three consecutive
    # inner products on v → a → d → −σZ to c, solving two linear equations.
    h = _third(-sigma*t, denom)
    c = shrink*h
    u = shrink*(2*h*h-1)
    x = (c+sigma*t*u)/s
    if not x:
        raise ValueError("Degenerate rational path at this precision")
    y = c*(1-u)/x
    if u*u+x*x > 1 or c*c+y*y > 1:
        raise ValueError("Rational path exceeds the contraction bound at this precision")
    return (-sigma*u, x), (-sigma*c, y)


def _copied(masses):
    n = len(masses)
    return RationalMatrix(tuple(tuple(masses[i//n] if i == j and i % (n+1) == 0 else 0
                                       for j in range(n*n)) for i in range(n*n)))


def flagged_cycle_strategy(t="11/15", *, precision=64) -> ExactQuantumWiringStrategy:
    """A rational proposal for the symmetric error (1−t)/2, checked as a physical strategy.

    Only the generator uses dyadic approximations. The returned POVMs and
    their scores are exact. Failure to construct a witness at a particular
    precision does not exclude other realizations of that bias.
    """
    if type(precision) is not int or not 1 <= precision <= 256:
        raise ValueError("precision must be an integer from 1 to 256")
    t = parse_rational(t)
    if not Fraction(1, 2) <= t < 1:
        raise ValueError("This generator requires a rational bias in [1/2, 1)")
    p, q = (1+t)/2, (1-t)/2
    denom = 1 << precision
    square = 1-t*t
    s = Fraction(isqrt(square.numerator*denom**2 // square.denominator), denom)
    mean = _path_mean(t, denom)
    if not s or mean < t:
        raise ValueError("Insufficient path bias at the requested precision")
    first = _path(t, s, t/mean, 1, denom)
    second = _path(t, s, t/mean, -1, denom)

    x, _, z = _pauli(None)

    def direction(zx):
        return add(scale(z, zx[0]), scale(x, zx[1]))

    # For each flag Bob copies one independent fair mask bit. The same flag
    # reaches either Alice or Charlie according to the hidden permutation.
    masks = (RationalMatrix(((1, 0), (0, 0))), RationalMatrix(((0, 0), (0, 1))))
    blocks = tuple(kron(projector, z) for projector in masks)
    ab = [kron(direction(a), block) for (a, _), block in zip((first, second), blocks)]
    ba = [kron(block, scale(direction(d), -1)) for (_, d), block in zip((first, second), blocks)]
    observables = {
        (0, 0): identity(4), (1, 1): identity(16), (2, 2): identity(4),
        (0, 1): add(*ab), (1, 0): add(*ba),
        (0, 2): kron(z, z), (2, 0): kron(z, scale(direction((t, s)), -1)),
        (1, 2): scale(kron(kron(identity(2), z), z), -1),
        (2, 1): kron(z, kron(z, z)),
    }
    responses = {key: (_povm(op, None),) for key, op in observables.items()}
    states = (_cat_state(4, None), _copied((p/2, p/2, q/2, q/2)), _copied((Fraction(1, 2),)*2))
    sizes = (2, 4, 2)
    return ExactQuantumWiringStrategy(_ARENA, sizes, sizes, states, responses)
