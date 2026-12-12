"""Bound and decode untrusted v1 sign calibrations. Only a separate replay verifies them."""
from ..core.identity import canonical_json
from .compatibility import WiringMarginalConflict
from .fermion_reference import ReadoutContext, reference_arena
from .five_route_calibration import (
    CALIBRATION_FAMILY, CALIBRATION_SCHEMA, FiveRouteCalibration, ParityConflict,
    RouteCalibration, SwapParity, UnmatchedRow,
)
from .quadratic import scalar_from_pair
from .wiring import _index

_ROUTES = reference_arena().routes


def _fields(row, *names):
    if type(row) is not dict or row.keys() != set(names):
        raise ValueError(f"Expected calibration fields {names}")


def _array(values, minimum, maximum, name):
    if type(values) is not list or not minimum <= len(values) <= maximum:
        raise ValueError(f"Invalid calibration {name} array")
    return values


def _route(values):
    route = tuple(_index(i, 3, "sender") for i in _array(values, 3, 3, "route"))
    if route not in _ROUTES:
        raise ValueError("Unknown calibration route")
    return route


def _questions(values):
    return tuple(_index(x, 2, "question") for x in _array(values, 3, 3, "questions"))


def _contexts(values, route=None, questions=None):
    if questions is None and values is None:
        return None
    lo, hi = (1, 3) if questions is not None else (0, 6 if route is not None else 18)
    contexts = []
    for record in _array(values, lo, hi, "contexts"):
        _fields(record, "receiver", "incoming_sender", "question")
        context = ReadoutContext(**record)
        if route is not None and route[context.receiver] != context.incoming_sender:
            raise ValueError("Calibration context is unavailable on the given route")
        if questions is not None and questions[context.receiver] != context.question:
            raise ValueError("Parity context has the wrong question for its row")
        if context in contexts:
            raise ValueError("Duplicate calibration context")
        contexts.append(context)
    return tuple(contexts)


def _conflict(data):
    if data is None:
        return None
    if type(data) is not dict:
        raise ValueError("Expected a calibration conflict object")
    if data.get("kind") == "unmatched_row":
        _fields(data, "kind", "route", "questions")
        return UnmatchedRow(_route(data["route"]), _questions(data["questions"]))
    if data.get("kind") != "inconsistent_parities":
        raise ValueError("Unknown calibration conflict kind")
    _fields(data, "kind", "equations")
    equations, seen = [], set()
    # Five routes, eight question triples, seven nonempty receiver subsets.
    for eq in _array(data["equations"], 1, 5*8*7, "parity equations"):
        _fields(eq, "route", "questions", "contexts", "parity")
        route, questions = _route(eq["route"]), _questions(eq["questions"])
        views = _contexts(eq["contexts"], route, questions)
        key = route, questions, frozenset(views)
        if key in seen:
            raise ValueError("Duplicate calibration parity constraint")
        seen.add(key)
        equations.append(SwapParity(route, questions, views, _index(eq["parity"], 2, "parity")))
    return ParityConflict(tuple(equations))


def _marginal(data, bits):
    if data is None:
        return None
    _fields(data, "receiver", "incoming_sender", "question", "output", "first_route",
            "second_route", "first_probability", "second_probability")
    return WiringMarginalConflict(
        _index(data["receiver"], 3, "receiver"), _index(data["incoming_sender"], 3, "sender"),
        _index(data["question"], 2, "question"), _index(data["output"], 4, "output"),
        _route(data["first_route"]), _route(data["second_route"]),
        scalar_from_pair(data["first_probability"], max_scalar_bits=bits),
        scalar_from_pair(data["second_probability"], max_scalar_bits=bits))


def decode_report(data, *, identifier, statistics, max_bytes, max_scalar_bits):
    canonical_json(data, max_bytes=max_bytes)
    _fields(data, "schema", "family", "target_id", "statistics", "compatible", "swap_sign_labels",
            "conflict", "by_route", "equal_view_marginal_conflict")
    if data["schema"] != CALIBRATION_SCHEMA or data["family"] != CALIBRATION_FAMILY:
        raise ValueError("Wrong calibration schema or family")
    if data["target_id"] != identifier or data["statistics"] != statistics:
        raise ValueError("Calibration target or requested statistics differ")
    witness, conflict = _contexts(data["swap_sign_labels"]), _conflict(data["conflict"])
    if data["compatible"] is not (witness is not None) or (conflict is None) != (witness is not None):
        raise ValueError("A calibration needs exactly one matching witness or conflict")
    by_route = []
    for row in _array(data["by_route"], 5, 5, "by_route"):
        _fields(row, "route", "swap_sign_labels")
        route = _route(row["route"])
        by_route.append(RouteCalibration(route, _contexts(row["swap_sign_labels"], route)))
    if {row.route for row in by_route} != set(_ROUTES):
        raise ValueError("Provide each calibration route exactly once")
    marginal = _marginal(data["equal_view_marginal_conflict"], max_scalar_bits)
    return FiveRouteCalibration(identifier, statistics, witness, conflict, tuple(by_route), marginal)
