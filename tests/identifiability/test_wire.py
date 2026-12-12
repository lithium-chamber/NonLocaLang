"""Portable readout proofs must survive a fresh mathematical check on the bound query."""
from contextlib import contextmanager
from copy import deepcopy
from fractions import Fraction
import json

import pytest

from nonlocalgames.identifiability import ReadoutTask, decide_identifiability, decide_least_settings
from nonlocalgames.identifiability.wire import (
    _proof_id, proof_to_dict, readout_from_dict, readout_to_dict, verify_readout_proof,
)
from nonlocalgames.quantum.exact import ExactBudget, RationalMatrix
from nonlocalgames.quantum.exact.algebra import add, identity, scale
from nonlocalgames.quantum.exact.serialization import matrix_to_dict


UNIT = identity(2)
Z = (RationalMatrix([[1, 0], [0, 0]]), RationalMatrix([[0, 0], [0, 1]]))
Y = tuple(RationalMatrix([["1/2", 0], [0, "1/2"]], [[0, x], [y, 0]])
          for x, y in (("-1/2", "1/2"), ("1/2", "-1/2")))
TARGET = add(Z[0], scale(Y[0], 2))
INVALID = (TypeError, ValueError)


def _json(data):
    return json.loads(json.dumps(data, allow_nan=False))


@pytest.mark.parametrize("target,effects,sizes,kind", [
    (Y[0], (Y[1],), None, "recovery"),
    (Y[0], Z, None, "ambiguity"),
    (Y[0], Z, (2,), "ambiguity"),
    (TARGET, Z + Y, (2, 2), "least"),
    (TARGET, Z + Y + Z, (2, 2, 2), "no_least"),
    (UNIT, (), (), "least"),
    (UNIT, (), None, "recovery"),
])
def test_query_and_proof_round_trip_without_elimination(target, effects, sizes, kind, monkeypatch):
    from nonlocalgames.identifiability.decision import _Elimination

    task = ReadoutTask(target, effects)
    result = (decide_identifiability(task) if sizes is None else decide_least_settings(task, sizes))
    query = _json(readout_to_dict(task, sizes=sizes))
    assert query == {"schema": "nonlocalgames.readout_query.v1", "task_id": result.task_id,
                     "target": matrix_to_dict(target), "effects": list(map(matrix_to_dict, effects)),
                     "setting_sizes": None if sizes is None else list(sizes)}
    proof = _json(proof_to_dict(result))
    assert set(proof) == {"schema", "task_id", "certificate_id", "certificate"}
    assert proof["schema"] == "nonlocalgames.readout_proof.v1"
    assert proof["certificate"]["kind"] == kind
    assert proof["task_id"] == result.task_id
    assert proof["certificate_id"] == _proof_id(result.task_id, proof["certificate"])

    def forbidden(*args, **kwargs):
        pytest.fail("Readout replay ran a new span search")

    monkeypatch.setattr(_Elimination, "insert", forbidden)
    restored, groups = readout_from_dict(query, expected_id=result.task_id)
    assert (restored, groups) == (task, sizes)
    checked = verify_readout_proof(restored, proof, sizes=groups)
    assert checked == result and proof_to_dict(checked) == proof


def test_effect_order_target_and_setting_boundaries_are_part_of_the_question():
    # A zero outcome may belong to either adjacent complete POVM.
    task = ReadoutTask(Y[0], (*Z, scale(UNIT, 0), *Y))
    query = readout_to_dict(task, sizes=(2, 3))
    proof = proof_to_dict(decide_least_settings(task, (2, 3)))
    for other, grouping in ((task, None), (task, (3, 2)), (ReadoutTask(Z[0], task.effects), (2, 3)),
                            (ReadoutTask(Y[0], (*Z[::-1], *task.effects[2:])), (2, 3))):
        changed = readout_to_dict(other, sizes=grouping)
        assert changed["task_id"] != query["task_id"]
        with pytest.raises(INVALID):
            readout_from_dict(changed, expected_id=query["task_id"])
        with pytest.raises(INVALID):
            readout_from_dict(dict(changed, task_id=query["task_id"]))
        with pytest.raises(INVALID):
            verify_readout_proof(other, proof, sizes=grouping)


def test_query_and_proof_documents_have_closed_schemas():
    task = ReadoutTask(Y[0], Y)
    query, proof = readout_to_dict(task), proof_to_dict(decide_identifiability(task))
    for data, decode in ((query, readout_from_dict), (proof, lambda d: verify_readout_proof(task, d))):
        for field in data:
            with pytest.raises(INVALID):
                decode({k: v for k, v in data.items() if k != field})
        for edit in ({"schema": "other"}, {"status": "identified"}, {"task_id": None}):
            with pytest.raises(INVALID):
                decode({**data, **edit})
    for value in ("2/4", 0.5, True):
        changed = deepcopy(query)
        changed["target"]["real"][0][0] = value
        with pytest.raises(INVALID):
            readout_from_dict(changed)
    for sizes in ((1, 1), (True, 1), (2, 0)):
        with pytest.raises(INVALID):
            readout_to_dict(task, sizes=sizes)


def test_hash_is_required_but_an_alternative_valid_decomposition_is_accepted():
    task = ReadoutTask(Y[0], Y)
    proof = proof_to_dict(decide_identifiability(task))
    # Add I − E₀ − E₁ to the existing recovery without changing the operator.
    c = proof["certificate"]
    c["offset"] = str(Fraction(c["offset"]) + 1)
    c["coefficients"] = [str(Fraction(a)-1) for a in c["coefficients"]]
    with pytest.raises(INVALID):
        verify_readout_proof(task, proof)
    proof["certificate_id"] = _proof_id(proof["task_id"], c)
    assert verify_readout_proof(task, proof).identifiable


@contextmanager
def _forged(task, sizes=None):
    result = (decide_identifiability(task) if sizes is None else decide_least_settings(task, sizes))
    proof = proof_to_dict(result)
    yield proof["certificate"]
    proof["certificate_id"] = _proof_id(proof["task_id"], proof["certificate"])
    with pytest.raises(INVALID):
        verify_readout_proof(task, proof, sizes=sizes)


def test_rehashed_recoveries_and_ambiguities_must_be_semantically_valid():
    task = ReadoutTask(Y[0], (Y[1],))
    for value in (1, True, 1.0, "2/2", "1.0", "0"):
        with _forged(task) as cert:
            cert["offset"] = value  # Only canonical "1" is correct for I − E₁.
    with _forged(task) as cert:
        cert["coefficients"].append("0")
    with _forged(task) as cert:
        cert["extra"] = None
    ambiguous = ReadoutTask(Y[0], Z)
    with _forged(ambiguous) as cert:
        cert["first"] = cert["second"]
    with _forged(ambiguous) as cert:
        cert["first"]["imag"][0][0] = "1/1000000000000000000"
    with _forged(ambiguous, (2,)) as cert:
        cert["first"] = matrix_to_dict(Z[0])


def test_rehashed_settings_proofs_check_every_nested_witness_and_index():
    task = ReadoutTask(TARGET, Z + Y)
    with _forged(task, (2, 2)) as cert:
        cert["selected"][0] = False
    with _forged(task, (2, 2)) as cert:
        cert["omissions"].reverse()
    with _forged(task, (2, 2)) as cert:
        cert["recovery"]["coefficients"] = ["0"] * 4
    duplicate = ReadoutTask(Y[0], Y + Y)
    with _forged(duplicate, (2, 2)) as cert:
        cert["omitted"] = bool(cert["omitted"])
    with _forged(duplicate, (2, 2)) as cert:
        cert["alternative"]["coefficients"] = ["0", "0"]
    with _forged(duplicate, (2, 2)) as cert:
        pair = cert["intersection"]
        pair["first"] = pair["second"]


def test_replay_budgets_cover_the_full_query_and_the_raw_proof():
    task, sizes = ReadoutTask(TARGET, Z + Y), (2, 2)
    query = readout_to_dict(task, sizes=sizes)
    result = decide_least_settings(task, sizes)
    proof = proof_to_dict(result)
    for limit in ({"max_settings": 1}, {"budget": ExactBudget(max_events=3)},
                  {"budget": ExactBudget(max_joint_dimension=1)},
                  {"budget": ExactBudget(max_matrix_entries=19)},
                  {"budget": ExactBudget(max_scalar_bits=1)}, {"max_bytes": 8}):
        with pytest.raises(INVALID):
            readout_to_dict(task, sizes=sizes, **limit)
        with pytest.raises(INVALID):
            readout_from_dict(query, **limit)
        with pytest.raises(INVALID):
            verify_readout_proof(task, proof, sizes=sizes, **limit)
    with pytest.raises(INVALID):
        proof_to_dict(result, max_bytes=8)


def test_ambiguity_matrices_share_a_proof_budget_even_when_the_query_fits():
    task = ReadoutTask(Y[0], ())
    result = decide_identifiability(task)
    budget = ExactBudget(max_matrix_entries=7)
    query = readout_to_dict(task, budget=budget)
    assert readout_from_dict(query, budget=budget) == (task, None)
    with pytest.raises(INVALID):
        proof_to_dict(result, budget=budget)
    with pytest.raises(INVALID):
        verify_readout_proof(task, proof_to_dict(result), budget=budget)
