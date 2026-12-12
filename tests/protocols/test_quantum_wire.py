"""Task binding and independent replay of exact quantum wiring witnesses."""
from copy import deepcopy
from fractions import Fraction as F
from itertools import product
import json

import pytest

from nonlocalgames import Scenario
from nonlocalgames.networks import RationalBehavior
from nonlocalgames.protocols import WiringArena, WiringTarget, arena_id, target_id
from nonlocalgames.protocols import quantum_wire as wire
from nonlocalgames.protocols.cycle_flagged import flagged_cycle_strategy
from nonlocalgames.protocols.cycle_parity import cycle_parity_target
from nonlocalgames.protocols.cycle_quantum import cycle_parity_quantum_strategy
from nonlocalgames.protocols.parity_search import find_wiring_parity
from nonlocalgames.protocols.quantum import ExactQuantumWiringStrategy
from nonlocalgames.quantum.exact import ExactBudget, ExactBudgetExceeded, RationalMatrix


RESOURCE = "nonlocalgames.independent_tensor_wiring.v1"
INVALID = (ValueError, TypeError)


def _rehash(data):
    body = {key: value for key, value in data.items() if key != "strategy_id"}
    return {**body, "strategy_id": wire._strategy_id(body)}


def _complex_example():
    # One trivial kept port, one returned qubit in Y+, two late settings.
    arena = WiringArena(Scenario((2,), (2,)), ((0,),))
    plus, minus = (RationalMatrix([[F(1, 2), 0], [0, F(1, 2)]], [[0, -x], [x, 0]])
                   for x in (F(1, 2), F(-1, 2)))
    return ExactQuantumWiringStrategy(arena, (1,), (2,), (plus,),
                                      {(0, 0): ((plus, minus), (minus, plus))})


@pytest.mark.parametrize("build,error,total", [
    (cycle_parity_quantum_strategy, F(979, 5000), "979/1000"),
    (flagged_cycle_strategy, F(2, 15), "2/3"),
])
def test_independent_quantum_and_classical_evidence_for_one_target(build, error, total):
    strategy = build()
    target = cycle_parity_target(error)
    data = json.loads(json.dumps(wire.quantum_to_dict(strategy)))
    assert set(data) == {"schema", "arena_id", "strategy_id", "resource", "keep_sizes",
                         "send_sizes", "preparations", "responses"}
    assert data["resource"] == RESOURCE and data["arena_id"] == arena_id(target.arena)
    assert [(r["receiver"], r["sender"]) for r in data["responses"]] == list(product(range(3), repeat=2))
    pinned = data["strategy_id"]
    restored = wire.quantum_from_dict(target.arena, data, expected_strategy_id=pinned)
    assert restored == strategy and wire.quantum_to_dict(restored) == data
    proof = find_wiring_parity(target).certificate.to_dict()
    for parity in (None, proof):
        report = wire.verify_quantum_wiring(target, data, parity=parity, expected_strategy_id=pinned)
        assert report["target_id"] == target_id(target) and report["strategy_id"] == pinned
        assert report["actual_target_id"] == report["target_id"] and report["mismatches"] == 0
        assert report["resource"] == RESOURCE and report["checked_entries"] == 40
        assert report["non_diagonal_origins"] == [0]
        assert report["matches_target"] is True and report["quantum_compatibility"] == "proved"
        assert report["classical_compatibility"] == ("disproved" if parity else "unknown")
        assert report["separation"] == ("proved" if parity else "unknown")
        assert report["parity_total_error"] == (total if parity else None)


def test_equal_parity_errors_do_not_bind_the_full_target():
    target = cycle_parity_target(F(979, 5000))
    data = wire.quantum_to_dict(cycle_parity_quantum_strategy())
    proof = find_wiring_parity(target).certificate.to_dict()
    branches = dict(zip(target.arena.routes, target.behaviors, strict=True))
    route = (2, 0, 1)
    # 000 and 011 have the same parity. No test error changes.
    cells = list(branches[route].probabilities)
    cells[0] -= F(1, 2**100)
    cells[3] += F(1, 2**100)
    branches[route] = RationalBehavior(target.arena.scenario, cells)
    altered = WiringTarget(target.arena, branches)
    with pytest.raises(ValueError):
        wire.verify_quantum_wiring(altered, data, parity=proof)
    with pytest.raises(ValueError):
        wire.verify_quantum_wiring(altered, data, budget=ExactBudget(max_scalar_bits=50))
    rebound = dict(proof, target_id=target_id(altered))
    result = wire.verify_quantum_wiring(altered, data, parity=rebound)
    assert result["matches_target"] is False
    assert result["target_id"] == target_id(altered)
    assert result["actual_target_id"] == target_id(target) and result["mismatches"] == 2
    assert result["quantum_compatibility"] == result["separation"] == "unknown"
    assert result["classical_compatibility"] == "disproved"
    assert result["parity_total_error"] == "979/1000"
    proof["tests"][0]["parity"] ^= 1
    with pytest.raises(ValueError):
        wire.verify_quantum_wiring(target, data, parity=proof)


def test_complex_preparation_late_questions_and_changed_valid_strategy():
    strategy = _complex_example()
    data = wire.quantum_to_dict(strategy)
    restored = wire.quantum_from_dict(strategy.arena, data)
    assert restored == strategy
    target = restored.evaluate()
    assert target.behaviors[0].probabilities == (1, 0, 0, 1)
    assert wire.verify_quantum_wiring(target, data)["non_diagonal_origins"] == [0]
    data["responses"][0]["measurements"].reverse()
    with pytest.raises(ValueError):
        wire.quantum_from_dict(strategy.arena, data)
    changed = _rehash(data)
    with pytest.raises(ValueError):
        wire.verify_quantum_wiring(target, changed, expected_strategy_id=data["strategy_id"])
    result = wire.verify_quantum_wiring(target, changed)
    assert result["matches_target"] is False
    assert result["classical_compatibility"] == result["quantum_compatibility"] == "unknown"
    assert result["separation"] == "unknown"


def test_rehashed_input_must_still_describe_physical_states_and_complete_povms():
    strategy = cycle_parity_quantum_strategy()
    raw = wire.quantum_to_dict(strategy)
    for change in ("negative_state", "negative_effect", "incomplete", "trace", "shape",
                   "imaginary_diagonal", "number", "unreduced"):
        data = deepcopy(raw)
        state = data["preparations"][0]
        # On A's self-return the POVM is (I,0); |01> is never occupied.
        yes, no = data["responses"][0]["measurements"][0]
        if change == "negative_state":
            state["real"][0][3] = state["real"][3][0] = "1"
        elif change == "negative_effect":
            yes["real"][1][1], no["real"][1][1] = "2", "-1"
        elif change == "incomplete":
            yes["real"][1][1] = "0"
        elif change == "trace":
            state["real"][0][0] = "1"
        elif change == "shape":
            state["imag"].pop()
        elif change == "imaginary_diagonal":
            state["imag"][1][1] = "1/1000000000000000000"
        else:
            state["real"][0][0] = 0.5 if change == "number" else "2/4"
        with pytest.raises(INVALID):
            wire.quantum_from_dict(strategy.arena, _rehash(data))


def test_scope_view_shape_and_identity_fail_before_matrix_parsing(monkeypatch):
    strategy = cycle_parity_quantum_strategy()
    arena = strategy.arena
    raw = wire.quantum_to_dict(strategy)
    rows = raw["responses"]
    monkeypatch.setattr(wire, "matrix_from_dict", lambda *a, **kw: pytest.fail("parsed a matrix"))
    with pytest.raises(INVALID):
        wire.quantum_from_dict(WiringArena(arena.scenario, arena.routes[:-1]), raw)
    with pytest.raises(INVALID):
        wire.quantum_from_dict(arena, raw, expected_strategy_id="wrong")
    for edits in ({"resource": "fermionic"}, {"schema": "other"}, {"arena_id": "wrong"},
                  {"extra": True}, {"keep_sizes": [True, 2, 2]}, {"send_sizes": [2, 2]},
                  {"preparations": raw["preparations"][:-1]}, {"responses": rows[::-1]},
                  {"responses": [*rows[:-1], rows[0]]}):
        with pytest.raises(INVALID):
            wire.quantum_from_dict(arena, _rehash({**raw, **edits}))
    for edits in ({"receiver": False}, {"sender": 0.0}, {"route": [0, 2, 1]},
                  {"measurements": []}, {"measurements": [[]]}):
        altered = [{**rows[0], **edits}, *rows[1:]]
        with pytest.raises(INVALID):
            wire.quantum_from_dict(arena, _rehash(dict(raw, responses=altered)))


def test_size_and_work_limits_are_inclusive_and_checked_before_decode(monkeypatch):
    strategy = cycle_parity_quantum_strategy()
    raw = wire.quantum_to_dict(strategy)
    cap = ExactBudget(max_matrix_entries=336, max_parties=3, max_events=40,
                      max_joint_dimension=4, max_psd_size=8)
    work = strategy.evaluation_work()
    assert wire.quantum_from_dict(strategy.arena, raw, budget=cap, max_work=work) == strategy
    with pytest.raises(ValueError):
        wire.quantum_to_dict(strategy, max_bytes=10)
    with pytest.raises(ExactBudgetExceeded):
        wire.quantum_from_dict(strategy.arena, raw, budget=ExactBudget(max_scalar_bits=4))
    other = _complex_example()
    other_data = wire.quantum_to_dict(other)
    monkeypatch.setattr(wire, "matrix_from_dict", lambda *a, **kw: pytest.fail("parsed a matrix"))
    for limit in ({"max_work": work-1}, {"max_work": True}, {"max_bytes": 10},
                  {"budget": ExactBudget(max_events=39)}, {"budget": ExactBudget(max_parties=2)},
                  {"budget": ExactBudget(max_psd_size=7)}, {"budget": ExactBudget(max_joint_dimension=3)},
                  {"budget": ExactBudget(max_matrix_entries=335)}):
        with pytest.raises(INVALID):
            wire.quantum_from_dict(strategy.arena, raw, **limit)
    # Input matrices use 20 entries but four 4×4 transfers require 64.
    with pytest.raises(ExactBudgetExceeded):
        wire.quantum_from_dict(other.arena, other_data, budget=ExactBudget(max_matrix_entries=63))
