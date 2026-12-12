"""Strict gaps with finite dimension caps on either side of the comparison."""
from fractions import Fraction as F

import pytest

from nonlocalgames import Game, Resource, ResourceSpec, Scenario
from nonlocalgames.analysis import certify_quantum_strategy
from nonlocalgames.claims import (
    GapClaim, ValueClaim, VerificationBudget, assess_gap, assess_value, assessment_to_dict,
    claim_id, make_evidence,
)
from nonlocalgames.claims.types import EvidenceCheck
from nonlocalgames.core.identity import resource_id, verifier_id
from nonlocalgames.discovery.diagonal_xor3 import diagonal_xor3_evidence, diagonal_xor3_game
from nonlocalgames.networks import SourceNetwork
from nonlocalgames.quantum.exact import ExactQuantumStrategy, exact_chsh_strategy
from nonlocalgames.quantum.exact.algebra import identity


def _cap(*dims):
    return ResourceSpec("quantum_finite", dims)


_LOCAL = ResourceSpec("local")
_Q = ResourceSpec("quantum_finite")
_NS = ResourceSpec("nonsignalling")
_QUBITS = _cap(2, 2)
_CLASSICAL_NETWORK = ResourceSpec("local", network=SourceNetwork(2, ()), shared_randomness="forbidden")
_PRODUCT_NETWORK = ResourceSpec("quantum_finite", (8, 3), network=SourceNetwork(2, ((1, 0),)),
                                state_constraint="product", measurement_class="projective",
                                shared_randomness="forbidden")


def _scope(game, claim, result, models):
    assert result.execution == "completed"
    assert result.schema == "nonlocalgames.dimension_gap_assessment.v1"
    assert result.claim_id == claim_id(game, claim) and result.game_id == verifier_id(game)
    endpoints = claim.higher, claim.lower
    assert result.target_resource_ids == tuple(map(resource_id, endpoints))
    data = assessment_to_dict(result)
    assert data["target_resource_ids"] == list(result.target_resource_ids)
    for spec, model, interval, row in zip(endpoints, models, result.intervals, data["intervals"], strict=True):
        assert interval.target_resource_id == row["target_resource_id"] == resource_id(spec)
        assert interval.local_dimensions == spec.local_dimensions
        assert row["local_dimensions"] == (None if spec.local_dimensions is None else list(spec.local_dimensions))
        assert interval.resource == row["resource"] == spec.kind
        assert interval.value_model == row["value_model"] == model
        assert interval.rule == row["rule"] and isinstance(interval.rule, str) and interval.rule


@pytest.fixture(scope="module")
def exact():
    # Uniform within diagonal/off-diagonal questions. A rank-two trine
    # Gram matrix attains 13/16 with two qubits; the local value is 3/4.
    return diagonal_xor3_game("1/4"), diagonal_xor3_evidence("1/4")


@pytest.mark.parametrize("lower", [
    _cap(1, 1), _cap(1, 2), _cap(7, 1), _LOCAL, _CLASSICAL_NETWORK, _PRODUCT_NETWORK,
    ResourceSpec("quantum_finite", (1, 5), measurement_class="projective"),
    ResourceSpec("quantum_finite", (1, 7), state_constraint="ppt", ppt_cuts=((1,),)),
    ResourceSpec("quantum_finite", (1, 7), network=SourceNetwork(2, ((0, 1),)),
                 shared_randomness="forbidden"),
])
def test_exact_qubit_gap_including_nonnested_local_caps(exact, lower):
    game, evidence = exact
    local, gram, dual = evidence
    claim = GapClaim(_QUBITS, lower, "1/17")
    result = assess_gap(game, claim, evidence)
    _scope(game, claim, result, (Resource.QUANTUM_FINITE, Resource.LOCAL))
    assert result.truth == "proved"
    high, low = result.intervals
    assert high.lower == high.upper == F(13, 16)
    assert high.lower_refs == (gram.artifact_id,) and high.upper_refs == (dual.artifact_id,)
    assert low.lower == low.upper == F(3, 4)
    assert low.lower_refs == low.upper_refs == (local.artifact_id,)
    boundary = GapClaim(_QUBITS, lower, "1/16")
    assert assess_gap(game, boundary, evidence).truth == "disproved"
    assert assess_gap(game, boundary, (local, gram)).truth == "unknown"


@pytest.mark.parametrize("higher", [
    _cap(3, 2), _cap(5, 7), _Q, ResourceSpec("quantum_closure"), ResourceSpec("quantum_commuting"),
])
def test_distinct_nested_models_need_evidence_to_exclude_an_advantage(exact, higher):
    game, evidence = exact
    local, gram, dual = evidence
    claim = GapClaim(higher, _QUBITS)
    incomplete = assess_gap(game, claim, (local, gram))
    _scope(game, claim, incomplete, (higher.kind, Resource.QUANTUM_FINITE))
    assert incomplete.truth == "unknown"
    for row in incomplete.intervals:
        assert row.lower == F(13, 16) and row.upper is None
    complete = assess_gap(game, claim, (gram, dual))
    assert complete.truth == "disproved"
    assert all(i.lower == i.upper == F(13, 16) for i in complete.intervals)


def test_exact_nonsignalling_gap_over_qubit_cap(exact):
    game, evidence = exact
    # Uniform marginals and perfect requested parity. The normalization
    # dual alone bounds the value by one, with 24 empty marginal multipliers.
    primal = [str(game.reward(x, a) / 2) for x in game.inputs for a in game.outputs]
    dual = [str(-p) for p in game.distribution] + ["0"] * 24
    box = make_evidence(game, _NS, "nonsignalling_lp", {"primal": primal, "dual": dual})
    claim = GapClaim(_NS, _QUBITS, "1/6")
    result = assess_gap(game, claim, (*evidence, box))
    _scope(game, claim, result, (Resource.NONSIGNALLING, Resource.QUANTUM_FINITE))
    assert result.truth == "proved"
    ns, capped = result.intervals
    assert ns.lower == ns.upper == 1 and capped.lower == capped.upper == F(13, 16)
    assert ns.lower_refs == (box.artifact_id,) and capped.upper_refs == (evidence[2].artifact_id,)
    assert assess_gap(game, GapClaim(_NS, _QUBITS, "3/16"), (*evidence, box)).truth == "disproved"


def test_componentwise_fit_with_two_nontrivial_factors_and_a_spectator():
    game = Game.from_rule(Scenario((1, 2, 2), (1, 2, 2)),
                          lambda x, a: (a[1] ^ a[2]) == x[1]*x[2])
    pair = exact_chsh_strategy()
    padded = ExactQuantumStrategy(pair.state, (((identity(1),),), *pair.measurements))
    assert padded.dimensions == (1, 2, 2)
    point = make_evidence(game, _Q, "quantum_strategy", certify_quantum_strategy(game, padded).witness)
    local = make_evidence(game, _LOCAL, "local_enumeration",
                          {"strategy": ((0,), (0, 0), (0, 0)), "value": "3/4"})
    result = assess_gap(game, GapClaim(_cap(1, 2, 2), _cap(8, 1, 1), "1/10"), (point, local))
    assert result.truth == "proved"
    # The smaller model has more total dimension than the supplied state,
    # but its middle factor cannot hold the first qubit of the Bell pair.
    claim = GapClaim(_cap(2, 2, 4), _cap(2, 1, 4))
    result = assess_gap(game, claim, (point, local))
    _scope(game, claim, result, (Resource.QUANTUM_FINITE, Resource.QUANTUM_FINITE))
    assert result.truth == "unknown"
    high, low = result.intervals
    assert high.lower_refs == (point.artifact_id,) and low.lower_refs == (local.artifact_id,)
    assert high.lower > low.lower == F(3, 4) and low.upper is None


@pytest.mark.parametrize("higher,lower", [
    (_QUBITS, _QUBITS), (_cap(1, 1), _LOCAL), (_LOCAL, _cap(2, 1)),
    (_cap(1, 9), _cap(8, 1)), (_PRODUCT_NETWORK, _cap(1, 4)), (_cap(7, 1), _CLASSICAL_NETWORK),
])
def test_structurally_equal_values_without_numeric_knowledge(exact, higher, lower):
    game, _ = exact
    claim = GapClaim(higher, lower)
    result = assess_gap(game, claim)
    kind = Resource.QUANTUM_FINITE if higher == _QUBITS else Resource.LOCAL
    _scope(game, claim, result, (kind, kind))
    assert result.truth == "disproved" and not result.verified_evidence
    assert all(i.lower is i.upper is None for i in result.intervals)


@pytest.mark.parametrize("higher,lower", [
    (_QUBITS, _Q), (_QUBITS, _NS), (_LOCAL, _QUBITS), (_cap(1, 9), _QUBITS),
    (_cap(2, 4), _cap(4, 2)), (_cap(2, 2), _cap(2, 3)),
    (_cap(1,), _LOCAL), (_Q, _cap(1, 1, 1)),
    (_QUBITS, ResourceSpec("quantum_finite", (2, 2), measurement_class="projective")),
    (ResourceSpec("quantum_finite", (2, 2), state_constraint="ppt", ppt_cuts=((0,),)), _QUBITS),
])
def test_reverse_incomparable_mismatched_and_restricted_endpoints(exact, higher, lower):
    game, evidence = exact
    result = assess_gap(game, GapClaim(higher, lower), evidence)
    assert result.truth == "unknown" and result.execution == "unsupported"


def test_equality_never_bypasses_replay_and_admission(exact):
    game, evidence = exact
    _, gram, _ = evidence
    claim = GapClaim(_QUBITS, _QUBITS)
    budget = VerificationBudget(max_matrix_size=5)
    limited = assess_gap(game, claim, evidence, budget=budget)
    assert limited.execution == "budget_exceeded" and limited.truth == "unknown"
    restricted = make_evidence(game, _QUBITS, gram.kind, gram.payload)
    assert assess_gap(game, claim, (restricted,)).execution == "unsupported"
    forged = make_evidence(game, _LOCAL, "local_enumeration",
                           {"strategy": ((0, 0, 0),)*2, "value": "1"})
    rejected = assess_gap(game, claim, (forged,))
    assert rejected.execution == "invalid_evidence" and rejected.truth == "unknown"


@pytest.mark.parametrize("claim", [
    GapClaim(_Q, _cap(1, 2)), GapClaim(_cap(1, 2), _LOCAL), GapClaim(_cap(1, 2), _cap(1, 2)),
    ValueClaim(_cap(1, 2), "at_most", "3/4"),
])
def test_local_cap_cannot_hide_a_contradictory_fitting_attainment(exact, monkeypatch, claim):
    from nonlocalgames.claims import admission

    game, _ = exact
    # The unrestricted intervals are consistent. A (1,2) realization
    # attaining 1 contradicts the 3/4 upper bound only after cap reduction.
    checks = iter((EvidenceCheck("point", Resource.QUANTUM_FINITE, F(1), None,
                                 "rational_quantum_strategy.v1", attained_score=1,
                                 actual_dimensions=(1, 2)),
                   EvidenceCheck("local", Resource.LOCAL, F(3, 4), F(3, 4),
                                 "local_enumeration_replay.v1", attained_score=F(3, 4))))
    monkeypatch.setattr(admission, "verify_artifact", lambda *args, **kwargs: next(checks))
    assess = assess_value if isinstance(claim, ValueClaim) else assess_gap
    result = assess(game, claim, (object(), object()))
    assert result.execution == "conflict" and result.truth == "unknown"
    assert result.issues and not result.intervals


def test_nonfitting_evidence_remains_subject_to_global_conflict_checks(exact, monkeypatch):
    from nonlocalgames.claims import admission

    game, _ = exact
    checks = iter((EvidenceCheck("large", Resource.QUANTUM_FINITE, F(1), None,
                                 "rational_quantum_strategy.v1", attained_score=1,
                                 actual_dimensions=(4, 4)),
                   EvidenceCheck("upper", Resource.QUANTUM_COMMUTING, None, F(13, 16), "test")))
    monkeypatch.setattr(admission, "verify_artifact", lambda *args, **kwargs: next(checks))
    result = assess_gap(game, GapClaim(_QUBITS, _LOCAL), (object(), object()))
    assert result.execution == "conflict" and result.truth == "unknown"
    assert result.verified_evidence == ("large", "upper") and not result.intervals
