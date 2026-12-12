"""Exact finite calculation for the independent-source five-cycle parity boundary.

The mathematical reduction to three interval coordinates is in the report's
five-route section. The scan verifies that reduction's final inequality, not
the graph and probability arguments themselves.
"""
from dataclasses import dataclass
from fractions import Fraction
from itertools import product
from math import prod

from ..core.scalar_wire import parse_rational, scalar_string
from ..networks.behavior_serialization import validate_behavior_scalars
from .compatibility import RESOURCE
from .cycle_parity import _ARENA, _moving
from .serialization import target_id
from .wiring import WiringTarget

_FIFTH = Fraction(1, 5)


@dataclass(frozen=True, slots=True)
class BoundaryCertificate:
    """Minimum of conservative box estimates for the forced triangle failure rate."""
    subdivisions: int
    eligible_boxes: int
    lower_bound: Fraction
    minimizer: tuple[int, int, int]

    def to_dict(self):
        return {"subdivisions": self.subdivisions, "eligible_boxes": self.eligible_boxes,
                "lower_bound": scalar_string(self.lower_bound), "minimizer": list(self.minimizer)}


def _box_bound(left, right, minimum):
    # In edge i -> j the two incident component masses X_i, Y_j
    # have product capacity at least minimum against the opposite mark.
    x = tuple(minimum / (1-left[(i+1) % 3]) for i in range(3))
    y = tuple(minimum / right[i-1] for i in range(3))
    m = tuple(map(min, x, y))
    return prod(x) + prod(y) + sum((1-x[i]-y[i]) * m[i-1]*m[i-2] for i in range(3))


def _scan(minimum, n):
    """Cover [1/4,3/4]^3 by closed boxes, retaining every possible parameter."""
    bounds = []
    for index in product(range(n//4, 3*n//4), repeat=3):
        left = tuple(Fraction(k, n) for k in index)
        right = tuple(Fraction(k+1, n) for k in index)
        if any(right[i] * (1-left[(i+1) % 3]) < minimum for i in range(3)):
            continue
        bounds.append((_box_bound(left, right, minimum), index))
    bound, minimizer = min(bounds)
    return BoundaryCertificate(n, len(bounds), bound, minimizer)


def boundary_certificate() -> BoundaryCertificate:
    """Recompute the fixed 24-grid bound at exact saturation, in rational arithmetic."""
    result = _scan(_FIFTH, 24)
    if result.lower_bound <= _FIFTH:
        raise ArithmeticError("Box estimates do not contradict the proposed common failure rate")
    return result


def _cycle_errors(target, bits):
    if not isinstance(target, WiringTarget):
        raise TypeError("Expected a rational wiring target")
    if target.arena != _ARENA:
        raise ValueError("Expected the five nonidentity routes with singleton inputs and binary outputs")
    errors = []
    for route, branch in zip(_ARENA.routes, target.behaviors, strict=True):
        validate_behavior_scalars(branch, max_entries=8, max_scalar_bits=bits)
        active = _moving(route)
        desired = int(len(active) == 2)
        error = sum((p for a, p in zip(branch.scenario.outputs, branch.probabilities, strict=True)
                     if sum(a[i] for i in active) % 2 != desired), Fraction(0))
        errors.append(parse_rational(error, max_bits=bits))
    return tuple(errors)


def check_cycle_boundary(target, *, max_scalar_bits=4096):
    """Apply the five-route saturation theorem only when all five error rates are 1/5.

    No assumption of uniformity within parity classes is needed. Idle sites
    are summed out. A different error profile lies outside this rule.
    """
    errors = _cycle_errors(target, max_scalar_bits)
    if errors != (_FIFTH,)*5:
        raise ValueError("The saturation argument requires all five error rates to equal 1/5")
    certificate = boundary_certificate()
    return {"schema": "nonlocalgames.cycle_boundary_result.v1", "resource": RESOURCE,
            "target_id": target_id(target), "truth": "disproved",
            "rule": "independent_five_route_saturation.v1",
            "errors": list(map(scalar_string, errors)), "box_check": certificate.to_dict()}
