"""Exact arithmetic for the independent-source worst-route error bound.

The support reduction, greedy deletion argument and rectangle estimate are
proved in the report. This module checks the required rational inequalities.
"""
from dataclasses import dataclass
from fractions import Fraction

from ..core.scalar_wire import scalar_string
from .compatibility import RESOURCE
from .cycle_boundary import BoundaryCertificate, _cycle_errors, _FIFTH, _scan
from .serialization import target_id


@dataclass(frozen=True, slots=True)
class RobustCertificate:
    epsilon: Fraction
    support: int
    pair_loss: Fraction
    total_loss: Fraction
    minimum: Fraction
    maximum: Fraction
    box: BoundaryCertificate

    @property
    def threshold(self):
        return _FIFTH + self.epsilon

    def to_dict(self):
        return {"epsilon": scalar_string(self.epsilon), "support": self.support,
                "pair_loss": scalar_string(self.pair_loss), "total_loss": scalar_string(self.total_loss),
                "minimum_pair_error": scalar_string(self.minimum),
                "maximum_triangle_error": scalar_string(self.maximum), "box": self.box.to_dict()}


def robust_certificate() -> RobustCertificate:
    """Recompute the deletion and box bounds for five possibly unequal errors."""
    epsilon = Fraction(1, 10**9)
    support = 4  # normalization and three fixed rates, with the fourth nonincreasing
    bad = 5*epsilon / 2
    pair_loss, total_loss = Fraction(9, 2000), Fraction(3, 500)
    minimum, maximum = Fraction(157, 800), Fraction(161, 800)

    # Each greedy deletion charges the cube of the atom's original mass
    # to a distinct bad triple. Power means control their total mass.
    if (support**2 * bad >= 1 or (2*(support-1))**2 * bad >= pair_loss**3
            or (3*(support-1))**2 * bad >= total_loss**3):
        raise ArithmeticError("Source trimming exceeds the loss estimates")
    if ((_FIFTH - 4*epsilon - pair_loss) / (1-pair_loss) < minimum
            or (_FIFTH + epsilon) / (1-total_loss) > maximum):
        raise ArithmeticError("Conditioned errors do not meet the rectangle premises")

    capacity = 1 - 4*minimum*(1-minimum)
    if (minimum <= Fraction(3, 16) or capacity >= 2*minimum
            or 2*minimum / Fraction(3, 4) < Fraction(1, 2)):
        raise ArithmeticError("Insufficient component density or endpoint mass")
    box = _scan(minimum, 48)
    if box.lower_bound <= maximum:
        raise ArithmeticError("Rectangle bound does not contradict the triangle ceiling")
    return RobustCertificate(epsilon, support, pair_loss, total_loss, minimum, maximum, box)


def check_cycle_radius(target, *, max_scalar_bits=4096):
    """Exclude a finite independent-source strategy when every rate is at most the threshold."""
    errors = _cycle_errors(target, max_scalar_bits)
    certificate = robust_certificate()
    worst = max(errors)
    return {"schema": "nonlocalgames.cycle_radius_result.v1", "resource": RESOURCE,
            "target_id": target_id(target), "rule": "independent_five_route_radius.v1",
            "truth": "disproved" if worst <= certificate.threshold else "unknown",
            "errors": list(map(scalar_string, errors)), "worst_error": scalar_string(worst),
            "threshold": scalar_string(certificate.threshold), "arithmetic": certificate.to_dict()}
