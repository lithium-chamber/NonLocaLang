"""Independently verify a shared calibration or a row/parity contradiction."""
from itertools import product

from ..core.numeric_data import positive_budget
from ._calibration_wire import decode_report
from .fermion_reference import (
    REFERENCE_STATISTICS, ReadoutContext, balanced_strategy_target, reference_arena, reference_target,
)
from .five_route_calibration import FiveRouteCalibration, UnmatchedRow
from .quadratic_behavior import QuadraticWiringTarget, _bound, _sum
from .quadratic_wire import target_id


def _matching_rows(target, statistics):
    """List all local swap triples matching each full row, independent of elimination."""
    base = reference_target(statistics=statistics)
    scenario = target.arena.scenario
    flip = (0, 2, 1, 3)
    actions = {}
    for bits in product(range(2), repeat=3):
        actions[bits] = tuple(scenario.output_index(tuple(flip[a] if swap else a
                              for a, swap in zip(output, bits))) for output in scenario.outputs)
    rows = {}
    for route, actual, expected in zip(target.arena.routes, target.behaviors, base.behaviors, strict=True):
        for i, questions in enumerate(scenario.inputs):
            row = actual.probabilities[i*64:(i+1)*64]
            source = expected.probabilities[i*64:(i+1)*64]
            rows[route, questions] = {
                bits for bits, action in actions.items()
                if all(row[j] == source[k] for j, k in enumerate(action))}
    return rows


def _check_conflict(rows, conflict):
    if isinstance(conflict, UnmatchedRow):
        if rows[conflict.route, conflict.questions]:
            raise ValueError("Allegedly unmatched row has a matching sign assignment")
        return
    odd, rhs = set(), 0
    for equation in conflict.equations:
        allowed = rows[equation.route, equation.questions]
        if not allowed or any(sum(bits[v.receiver] for v in equation.contexts) % 2 != equation.parity
                              for bits in allowed):
            raise ValueError("Calibration parity is not implied by the named row")
        odd.symmetric_difference_update(equation.contexts)
        rhs ^= equation.parity
    if odd or rhs != 1:
        raise ValueError("Calibration parities do not sum to a contradiction")


def _check_route(rows, record):
    route = record.route
    views = tuple(ReadoutContext(receiver=i, incoming_sender=j, question=x)
                  for i, j in enumerate(route) for x in range(2))

    def fits(swaps):
        for x in product(range(2), repeat=3):
            bits = tuple(int(views[2*i+q] in swaps) for i, q in enumerate(x))
            if bits not in rows[route, x]:
                return False
        return True

    if record.swap_sign_labels is not None:
        if not fits(record.swap_sign_labels):
            raise ValueError("Per-route calibration witness does not match every row")
    else:
        # A null witness asserts impossibility. Only six contexts occur on
        # one route, so all 64 assignments can be checked independently.
        for flags in product(range(2), repeat=6):
            if fits({v for v, enabled in zip(views, flags) if enabled}):
                raise ValueError("Missing witness for a compatible route")


def _check_marginal(target, conflict, bits):
    # Nonsignalling within each validated branch lets us set remote questions to zero.
    scenario = target.arena.scenario
    outputs = scenario.outputs
    seen = {}
    for route, behavior in zip(target.arena.routes, target.behaviors, strict=True):
        for party, sender in enumerate(route):
            for x in range(2):
                question = tuple(x if i == party else 0 for i in range(3))
                start = 64 * scenario.input_index(question)
                for output in range(4):
                    p = _sum((behavior.probabilities[start+j] for j, a in enumerate(outputs)
                              if a[party] == output), bits)
                    view = party, sender, x, output
                    if conflict is None:
                        if seen.setdefault(view, p) != p:
                            raise ValueError("Missing equal-view marginal conflict")
                    else:
                        seen[view, route] = p
    if conflict is not None:
        c = conflict
        key = c.party, c.sender, c.question, c.output
        if (c.first_probability == c.second_probability
                or seen.get((key, c.first_route)) != c.first_probability
                or seen.get((key, c.second_route)) != c.second_probability):
            raise ValueError("Invalid equal-view marginal conflict")


def verify_five_route_calibration(
    target: QuadraticWiringTarget, report: dict, *, statistics: str,
    max_bytes=8_000_000, max_scalar_bits=4096,
) -> FiveRouteCalibration:
    """Verify a decoded v1 report for the requested model against the supplied target.

    A valid incompatibility proof returns compatible=False. A malformed or
    false proof raises an exception. No calibration solver or result lookup
    is used. The byte limit applies to the canonical report. The target must
    already be a validated quadratic wiring target.
    """
    if not isinstance(target, QuadraticWiringTarget):
        raise TypeError("Expected a quadratic wiring target")
    if target.arena != reference_arena():
        raise ValueError("Verification requires the reference five routes and question/answer alphabets")
    if statistics not in REFERENCE_STATISTICS:
        raise ValueError(f"statistics must be one of {REFERENCE_STATISTICS}")
    bits = positive_budget(max_scalar_bits, "max_scalar_bits")
    for behavior in target.behaviors:
        for p in behavior.probabilities:
            _bound(bits, p.a, p.b)
    checked = decode_report(report, identifier=target_id(target), statistics=statistics,
                            max_bytes=max_bytes, max_scalar_bits=bits)
    rows = _matching_rows(target, statistics)
    if checked.compatible:
        actual = balanced_strategy_target(statistics=statistics,
                                          swap_sign_labels=checked.swap_sign_labels)
        if actual != target:
            raise ValueError("Shared calibration does not reproduce the full target")
    else:
        _check_conflict(rows, checked.conflict)
    for record in checked.by_route:
        _check_route(rows, record)
    _check_marginal(target, checked.equal_view_conflict, bits)
    return checked
