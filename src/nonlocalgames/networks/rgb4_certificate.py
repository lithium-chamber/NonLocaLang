"""Task-bound classical triangle exclusion conditional on fair-token rigidity."""
from dataclasses import dataclass
from fractions import Fraction
from typing import ClassVar

from ..core.compatibility_serialization import compatibility_id
from ..core.compatibility_tasks import NetworkCompatibilityTask
from ..core.identity import canonical_json
from ..core.resources import Resource, SharedRandomness
from ..core.scalar_wire import parse_rational, scalar_string
from .behavior_serialization import validate_behavior_scalars
from .compatibility import validate_triangle
from .rgb4 import RGB4_EVENTS, RGB4_SCENARIO, _fine_probabilities, has_fair_token_law

_SCHEMA = "nonlocalgames.rgb4_token_counting.v1"
_LHS = Fraction(1, 8)


@dataclass(frozen=True, slots=True)
class RGB4Certificate:
    """The four fine-event probabilities in the fixed cyclic inequality order."""

    task_id: str
    probabilities: tuple[Fraction, ...]

    def to_dict(self):
        return {"schema": _SCHEMA, "task_id": self.task_id,
                "events": [{"outcomes": list(event), "probability": scalar_string(p)}
                           for event, p in zip(RGB4_EVENTS, self.probabilities, strict=True)]}


@dataclass(frozen=True, slots=True)
class RGB4Result:
    """One exact inequality on the fair-token coarse law. Equality is inconclusive."""

    task_id: str
    margin: Fraction
    certificate: RGB4Certificate | None
    method: ClassVar[str] = "rgb4_token_counting"
    resource: ClassVar[str] = "classical_independent_sources"
    guarantee: ClassVar[str] = "exact_conditional_necessary_condition"
    checks: ClassVar[int] = 1
    assumptions: ClassVar[tuple[str, ...]] = (
        "three independent classical pair sources in a triangle",
        "no communication or additional global shared randomness",
        "exact fair-token coarse law with outputs 0, 1_0, 1_1, 2",
        "Renou and Beigi, arXiv:2202.00905v2, Theorem 1 (token-counting rigidity)",
    )

    @property
    def status(self):
        return "incompatible" if self.margin > 0 else "not_ruled_out"

    @property
    def diagnostics(self):
        return {"lhs": _LHS, "rhs": _LHS - self.margin, "margin": self.margin}


def _validate_task(task, max_entries, max_scalar_bits, max_scalar_chars):
    if not isinstance(task, NetworkCompatibilityTask):
        raise TypeError("Expected a NetworkCompatibilityTask")
    if task.resource.kind != Resource.LOCAL or task.resource.shared_randomness != SharedRandomness.FORBIDDEN:
        raise ValueError("RGB4 exclusion requires independent classical sources")
    validate_triangle(task.resource.network)
    if task.behavior.scenario != RGB4_SCENARIO:
        raise ValueError("RGB4 exclusion requires three parties, no inputs and four outcomes each")
    validate_behavior_scalars(task.behavior, max_entries=max_entries, max_scalar_bits=max_scalar_bits,
                              max_scalar_chars=max_scalar_chars)


def check_rgb4_token_counting(task, *, max_entries=1_000_000, max_scalar_bits=4096,
                              max_scalar_chars=8192) -> RGB4Result:
    """Produce a certificate only for a strict violation under the classical premises."""
    _validate_task(task, max_entries, max_scalar_bits, max_scalar_chars)
    if not has_fair_token_law(task.behavior):
        raise NotImplementedError("RGB4 exclusion requires the exact fair-token coarse law")
    values = _fine_probabilities(task.behavior)
    margin = _LHS - sum(values)
    identifier = compatibility_id(task)
    certificate = RGB4Certificate(identifier, values) if margin > 0 else None
    return RGB4Result(identifier, margin, certificate)


def verify_rgb4_certificate(task, certificate, *, max_entries=1_000_000, max_scalar_bits=4096,
                            max_scalar_chars=8192, max_bytes=8_000_000) -> RGB4Result:
    """Recheck the coarse law, event labels, supplied probabilities and strict inequality.

    The certificate never supplies its own resource choice, margin or theorem
    assumptions. Any failed premise or nonpositive margin rejects the proof.
    """
    _validate_task(task, max_entries, max_scalar_bits, max_scalar_chars)
    if not has_fair_token_law(task.behavior):
        raise ValueError("RGB4 exclusion requires the exact fair-token coarse law")
    if isinstance(certificate, RGB4Certificate):
        if type(certificate.probabilities) is not tuple or len(certificate.probabilities) != 4:
            raise ValueError("An RGB4 certificate requires four event probabilities")
        for value in certificate.probabilities:
            parse_rational(value, max_bits=max_scalar_bits, max_chars=max_scalar_chars)
        certificate = certificate.to_dict()
    canonical_json(certificate, max_bytes=max_bytes)
    identifier = compatibility_id(task)
    if (type(certificate) is not dict or set(certificate) != {"schema", "task_id", "events"}
            or certificate["schema"] != _SCHEMA or certificate["task_id"] != identifier):
        raise ValueError("RGB4 certificate schema or task binding differs")
    events = certificate["events"]
    if type(events) is not list or len(events) != len(RGB4_EVENTS):
        raise ValueError("Expected the four RGB4 events")
    # Recover cells by their full outcome triples, independent of the margin routine.
    table = dict(zip(task.behavior.scenario.outputs, task.behavior.probabilities, strict=True))
    values = []
    for item, event in zip(events, RGB4_EVENTS, strict=True):
        if (type(item) is not dict or set(item) != {"outcomes", "probability"}
                or type(item["outcomes"]) is not list or item["outcomes"] != list(event)
                or any(type(x) is not int for x in item["outcomes"])
                or type(item["probability"]) is not str):
            raise ValueError("Invalid RGB4 event record or order")
        p = parse_rational(item["probability"], canonical=True,
                           max_bits=max_scalar_bits, max_chars=max_scalar_chars)
        if p != table[event]:
            raise ValueError("RGB4 event probability differs from the exact behavior")
        values.append(p)
    margin = _LHS - sum(values)
    if margin <= 0:
        raise ValueError("The supplied behavior does not violate the token-counting inequality")
    return RGB4Result(identifier, margin, RGB4Certificate(identifier, tuple(values)))
