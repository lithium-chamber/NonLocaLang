"""Replay ordinary-tensor wiring preparations, local measurements and parity exclusions."""
from hashlib import sha256

from ..analysis.parity import ParityLimits
from ..core.identity import canonical_json
from ..core.scalar_wire import scalar_string
from ..networks.behavior_serialization import validate_behavior_scalars
from ..quantum.exact.budgets import coerce_budget
from ..quantum.exact.serialization import matrix_from_dict, matrix_to_dict
from ._quantum_cycles import plan
from .compatibility import RESOURCE as CLASSICAL_RESOURCE
from .quantum import ExactQuantumWiringStrategy, _layout
from .serialization import arena_id, target_id
from .wiring import WiringArena, WiringTarget
from .wiring_parity import verify_wiring_parity

SCHEMA = "nonlocalgames.quantum_wiring_strategy.v1"
RESOURCE = "nonlocalgames.independent_tensor_wiring.v1"


def _strategy_id(body):
    return SCHEMA + ":" + sha256(canonical_json(body).encode()).hexdigest()


def quantum_to_dict(strategy, *, max_bytes=8_000_000):
    """Encode exact sources and POVMs in receiver-sender order under a fixed arena."""
    if not isinstance(strategy, ExactQuantumWiringStrategy):
        raise TypeError("Expected an ExactQuantumWiringStrategy")

    def matrix(m):
        return matrix_to_dict(m, budget=strategy._budget)

    body = {
        "schema": SCHEMA, "resource": RESOURCE, "arena_id": arena_id(strategy.arena),
        "keep_sizes": list(strategy.keep_sizes), "send_sizes": list(strategy.send_sizes),
        "preparations": list(map(matrix, strategy.preparations)),
        "responses": [
            {"receiver": i, "sender": j,
             "measurements": [list(map(matrix, row)) for row in strategy.responses[i, j]]}
            for i, j in sorted(strategy.responses)],
    }
    canonical_json(body, max_bytes=max_bytes)
    data = {**body, "strategy_id": _strategy_id(body)}
    canonical_json(data, max_bytes=max_bytes)
    return data


def _array(values, size, name):
    if type(values) is not list or len(values) != size:
        raise ValueError(f"Expected an array of {size} {name}")
    return values


def quantum_from_dict(arena, data, *, budget=None, max_bytes=8_000_000, max_work=10_000_000,
                      expected_strategy_id=None) -> ExactQuantumWiringStrategy:
    """Check bindings and preflight the complete layout before exact matrix decoding."""
    if not isinstance(arena, WiringArena):
        raise TypeError("Expected a WiringArena")
    b = coerce_budget(budget)
    canonical_json(data, max_bytes=max_bytes)
    fields = {"schema", "resource", "arena_id", "strategy_id", "keep_sizes", "send_sizes",
              "preparations", "responses"}
    if (type(data) is not dict or data.keys() != fields or data["schema"] != SCHEMA
            or data["resource"] != RESOURCE or data["arena_id"] != arena_id(arena)):
        raise ValueError("Quantum wiring strategy schema, resource or arena mismatch")
    key = _strategy_id({k: v for k, v in data.items() if k != "strategy_id"})
    if data["strategy_id"] != key:
        raise ValueError("Quantum wiring strategy ID differs from content")
    if expected_strategy_id is not None and expected_strategy_id != key:
        raise ValueError("Quantum wiring strategy differs from the expected ID")
    s = arena.scenario
    kept = tuple(_array(data["keep_sizes"], s.parties, "kept dimensions"))
    sent = tuple(_array(data["send_sizes"], s.parties, "sent dimensions"))
    kept, sent, views = _layout(arena, kept, sent, b)
    plan(arena, kept, sent, views, b, max_work)
    sources = _array(data["preparations"], s.parties, "preparations")
    rows = _array(data["responses"], len(views), "response records")
    tables = {}
    for (i, j), row in zip(sorted(views), rows, strict=True):
        if (type(row) is not dict or row.keys() != {"receiver", "sender", "measurements"}
                or type(row["receiver"]) is not int or type(row["sender"]) is not int
                or (row["receiver"], row["sender"]) != (i, j)):
            raise ValueError("Expected one quantum measurement table per view in receiver-sender order")
        tables[i, j] = _array(row["measurements"], s.input_sizes[i], "local questions")
        for povm in tables[i, j]:
            _array(povm, s.output_sizes[i], "outcome effects")

    preparations = tuple(matrix_from_dict(m, kept[i]*sent[i], budget=b) for i, m in enumerate(sources))
    responses = {(i, j): tuple(tuple(matrix_from_dict(e, kept[i]*sent[j], budget=b) for e in povm)
                               for povm in measurements)
                 for (i, j), measurements in tables.items()}
    return ExactQuantumWiringStrategy(arena, kept, sent, preparations, responses, budget=b)


def _diagonal(state):
    return all(not state.real[i][j] and not state.imag[i][j]
               for i in range(state.dimension) for j in range(i))


def verify_quantum_wiring(target, document, *, parity=None, budget=None,
                          max_bytes=8_000_000, max_work=10_000_000, expected_strategy_id=None):
    """Verify a supplied ordinary tensor realization and optional classical exclusion.

    A mismatched witness leaves existence open. An invalid proof rejects the
    request. A joint separation requires both checks against the same target.
    """
    if not isinstance(target, WiringTarget):
        raise TypeError("Expected a rational WiringTarget")
    b = coerce_budget(budget)
    strategy = quantum_from_dict(target.arena, document, budget=b, max_bytes=max_bytes,
                                 max_work=max_work, expected_strategy_id=expected_strategy_id)
    for table in target.behaviors:
        validate_behavior_scalars(table, max_entries=b.max_events, max_scalar_bits=b.max_scalar_bits)
    actual = strategy.evaluate(max_work=max_work)
    mismatches = sum(a != p for left, right in zip(actual.behaviors, target.behaviors, strict=True)
                     for a, p in zip(left.probabilities, right.probabilities, strict=True))
    exclusion = None
    if parity is not None:
        limits = ParityLimits(max_cells=b.max_events, max_scalar_bits=b.max_scalar_bits)
        exclusion = verify_wiring_parity(target, parity, limits=limits, max_bytes=max_bytes)
    return {
        "schema": "nonlocalgames.quantum_wiring_replay.v1", "resource": RESOURCE,
        "arena_id": arena_id(target.arena), "target_id": target_id(target),
        "actual_target_id": target_id(actual), "strategy_id": document["strategy_id"],
        "non_diagonal_origins": [i for i, state in enumerate(strategy.preparations) if not _diagonal(state)],
        "checked_entries": target.arena.scenario.entries * len(target.arena.routes),
        "mismatches": mismatches, "matches_target": not mismatches,
        "quantum_compatibility": "unknown" if mismatches else "proved",
        "classical_resource": CLASSICAL_RESOURCE,
        "classical_compatibility": "unknown" if exclusion is None else exclusion.truth,
        "parity_total_error": None if exclusion is None else scalar_string(exclusion.total_error),
        "separation": "proved" if not mismatches and exclusion is not None else "unknown",
    }
