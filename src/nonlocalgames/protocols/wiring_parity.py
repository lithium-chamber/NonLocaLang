"""Classical hidden-wiring exclusions from XORs of shared local responses."""
from dataclasses import dataclass
from fractions import Fraction

from ..analysis.parity import ParityBudgetExceeded, ParityLimits
from ..core.identity import canonical_json
from ..core.scalar_wire import parse_rational
from ..networks.behavior_serialization import validate_behavior_scalars
from .compatibility import RESOURCE
from .serialization import target_id
from .wiring import WiringTarget

_SCHEMA = "nonlocalgames.wiring_parity.v1"


@dataclass(frozen=True, slots=True)
class WiringParityTest:
    """One proposed parity of a subset of receivers at a fixed route and input."""
    route: tuple[int, ...]
    questions: tuple[int, ...]
    receivers: tuple[int, ...]
    parity: int


@dataclass(frozen=True, slots=True)
class WiringParityCertificate:
    target_id: str
    tests: tuple[WiringParityTest, ...]

    def to_dict(self):
        return {"schema": _SCHEMA, "target_id": self.target_id, "resource": RESOURCE,
                "tests": [{"route": list(t.route), "questions": list(t.questions),
                           "receivers": list(t.receivers), "parity": t.parity} for t in self.tests]}


@dataclass(frozen=True, slots=True)
class WiringParityResult:
    """Only a strict, verified violation answers the compatibility question."""
    target_id: str
    certificate: WiringParityCertificate | None = None
    errors: tuple[Fraction, ...] = ()

    @property
    def truth(self):
        return "unknown" if self.certificate is None else "disproved"

    @property
    def total_error(self):
        return None if self.certificate is None else sum(self.errors, Fraction(0))


def _admit(target, limits):
    if not isinstance(target, WiringTarget) or not isinstance(limits, ParityLimits):
        raise TypeError("Expected a rational WiringTarget and ParityLimits")
    scenario = target.arena.scenario
    if any(n != 2 for n in scenario.output_sizes):
        raise ValueError("Wiring parity requires binary answers at every party")
    if scenario.entries * len(target.arena.routes) > limits.max_cells:
        raise ParityBudgetExceeded("Wiring target exceeds max_cells")
    for table in target.behaviors:
        validate_behavior_scalars(table, max_entries=limits.max_cells, max_scalar_bits=limits.max_scalar_bits)
    return target_id(target)


def _read_tests(data, target, identifier, limits, max_bytes):
    if isinstance(data, WiringParityCertificate):
        if type(data.tests) is not tuple:
            raise TypeError("Expected a tuple of wiring parity tests")
        if len(data.tests) > limits.max_equations:
            raise ParityBudgetExceeded("Wiring parity proof exceeds max_equations")
        for test in data.tests:
            if type(test) is not WiringParityTest or any(
                    type(v) is not tuple or len(v) > target.arena.scenario.parties
                    for v in (test.route, test.questions, test.receivers)):
                raise TypeError("Malformed wiring parity test")
        data = data.to_dict()
    canonical_json(data, max_bytes=max_bytes)
    if (type(data) is not dict or data.keys() != {"schema", "target_id", "resource", "tests"}
            or data["schema"] != _SCHEMA or data["resource"] != RESOURCE or data["target_id"] != identifier):
        raise ValueError("Wrong wiring parity schema, resource or target")
    if type(data["tests"]) is not list or not data["tests"]:
        raise ValueError("Expected a nonempty array of wiring parity tests")
    if len(data["tests"]) > limits.max_equations:
        raise ParityBudgetExceeded("Wiring parity proof exceeds max_equations")
    scenario = target.arena.scenario
    if len(data["tests"]) * (1 << scenario.parties) > limits.max_cells:
        raise ParityBudgetExceeded("Wiring parity replay exceeds max_cells")
    tests = []
    for item in data["tests"]:
        if (type(item) is not dict or item.keys() != {"route", "questions", "receivers", "parity"}
                or type(item["parity"]) is not int or item["parity"] not in (0, 1)):
            raise ValueError("Invalid wiring parity test")
        for k in ("route", "questions", "receivers"):
            if (type(item[k]) is not list or not 1 <= len(item[k]) <= scenario.parties
                    or any(type(i) is not int for i in item[k])):
                raise ValueError(f"Invalid wiring parity {k}")
        test = WiringParityTest(tuple(item["route"]), tuple(item["questions"]),
                         tuple(item["receivers"]), item["parity"])
        if test.route not in target.arena.routes:
            raise ValueError("Unknown wiring parity route")
        scenario.input_index(test.questions)
        indices = test.receivers
        if tuple(sorted(set(indices))) != indices or indices[0] < 0 or indices[-1] >= scenario.parties:
            raise ValueError("Use distinct increasing receiver indices")
        tests.append(test)
    if len(set(tests)) != len(tests):
        raise ValueError("Repeated wiring parity test")
    return tuple(tests)


def verify_wiring_parity(target, certificate, *, limits=ParityLimits(), max_bytes=8_000_000):
    """Check that every local variable cancels and the total wrong mass is below one."""
    identifier = _admit(target, limits)
    tests = _read_tests(certificate, target, identifier, limits, max_bytes)
    tables = dict(zip(target.arena.routes, target.behaviors, strict=True))
    scenario = target.arena.scenario
    outputs = scenario.outputs
    odd, seen, rhs, errors = set(), set(), 0, []
    total = Fraction(0)
    for test in tests:
        for i in test.receivers:
            key = i, test.route[i], test.questions[i]
            seen.add(key)
            if len(seen) > limits.max_variables:
                raise ParityBudgetExceeded("Wiring parity proof exceeds max_variables")
            odd.symmetric_difference_update((key,))
        rhs ^= test.parity
        offset = scenario.input_index(test.questions) * len(outputs)
        table = tables[test.route].probabilities
        error = Fraction(0)
        for j, a in enumerate(outputs):
            if sum(a[i] for i in test.receivers) % 2 != test.parity:
                error = parse_rational(error + table[offset+j], max_bits=limits.max_scalar_bits)
        errors.append(error)
        total = parse_rational(total + error, max_bits=limits.max_scalar_bits)
    if odd or rhs != 1:
        raise ValueError("Wiring parity tests must sum to 0 = 1 on the shared local views")
    if total >= 1:
        raise ValueError("Total wiring parity error must be strictly below one")
    return WiringParityResult(identifier, WiringParityCertificate(identifier, tests), tuple(errors))
