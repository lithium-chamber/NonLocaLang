"""Linear values under restricted resources retain query and evidence identities."""
from fractions import Fraction as F
from itertools import product

import numpy as np
import pytest

from nonlocalgames import Game, Resource, ResourceSpec, Scenario
from nonlocalgames.analysis import certify_quantum_strategy, verify_xor_dual
from nonlocalgames.claims import (
    GapClaim, ValueClaim, VerificationBudget, assess_gap, assess_value, assessment_to_dict,
    claim_from_dict, claim_id, claim_to_dict, make_evidence,
)
from nonlocalgames.claims.types import EvidenceCheck
from nonlocalgames.core.identity import resource_id, verifier_id
from nonlocalgames.games import chsh
from nonlocalgames.networks import SourceNetwork
from nonlocalgames.properties import PropertyClaim, assess_property
from nonlocalgames.quantum import FixedState
from nonlocalgames.quantum.exact import exact_chsh_strategy


_LOCAL = ResourceSpec("local")
_PRIVATE = ResourceSpec("local", shared_randomness="forbidden")
_Q = ResourceSpec("quantum_finite")
_PRODUCT = ResourceSpec("quantum_finite", state_constraint="product")
_NETWORK = ResourceSpec("local", shared_randomness="forbidden", network=SourceNetwork(2, ()))
_TRIANGLE = SourceNetwork(3, ((0, 1), (1, 2), (2, 0)))


def _check_scope(game, claim, result, models):
    specs = (claim.resource,) if isinstance(claim, ValueClaim) else (claim.higher, claim.lower)
    assert result.schema == "nonlocalgames.reduced_claim_assessment.v1"
    assert result.claim_id == claim_id(game, claim) and result.game_id == verifier_id(game)
    assert result.target_resource_ids == tuple(map(resource_id, specs))
    assert claim_from_dict(game, claim_to_dict(game, claim)) == claim
    encoded = assessment_to_dict(result)
    assert encoded["target_resource_ids"] == list(result.target_resource_ids)
    for interval, spec, model, row in zip(result.intervals, specs, models, encoded["intervals"], strict=True):
        assert interval.target_resource_id == row["target_resource_id"] == resource_id(spec)
        assert interval.resource == row["resource"] == spec.kind
        assert interval.value_model == row["value_model"] == model
        assert interval.rule == row["rule"] and isinstance(interval.rule, str) and interval.rule


@pytest.fixture(scope="module")
def signed_promise():
    # GHZ parity with unequal weights and a third, always losing output
    # for Alice. A large positive reward occurs only on unsampled inputs.
    weights = {(0, 0, 0): F(1, 10), (0, 1, 1): F(2, 10),
               (1, 0, 1): F(3, 10), (1, 1, 0): F(4, 10)}

    def reward(x, a):
        if x not in weights:
            return 37
        win = a[0] < 2 and sum(a) % 2 == sum(x) // 2
        return F(-1, 5) if win else F(-4, 5)

    game = Game.from_rule(Scenario((2, 2, 2), (3, 2, 2)), reward, distribution=weights)
    tables = [tuple(product(range(n), repeat=2)) for n in (3, 2, 2)]
    scores = [sum(w * reward(x, tuple(s[i][x[i]] for i in range(3))) for x, w in weights.items())
              for s in product(*tables)]
    assert max(scores) == F(-13, 50)
    artifact = make_evidence(game, _LOCAL, "local_enumeration",
                             {"strategy": ((1, 1),)*3, "value": "-13/50"})
    return game, artifact


@pytest.mark.parametrize("spec", [
    _PRIVATE,
    ResourceSpec("local", shared_randomness="forbidden", network=_TRIANGLE),
    ResourceSpec("local", shared_randomness="forbidden", network=SourceNetwork(3, ())),
    _PRODUCT,
    ResourceSpec("quantum_finite", (1, 1, 1), state_constraint="product", measurement_class="projective"),
    ResourceSpec("quantum_finite", (1, 2, 3), state_constraint="product", shared_randomness="forbidden"),
    ResourceSpec("quantum_finite", (1, 1, 1), state_constraint="product", measurement_class="projective",
                 shared_randomness="forbidden", network=_TRIANGLE),
])
def test_signed_promised_value_and_closed_thresholds(signed_promise, spec):
    game, local = signed_promise
    for relation, outside in (("at_least", F(-1, 4)), ("at_most", F(-1, 3))):
        claim = ValueClaim(spec, relation, F(-13, 50))
        result = assess_value(game, claim, (local,))
        assert result.execution == "completed" and result.truth == "proved"
        _check_scope(game, claim, result, (Resource.LOCAL,))
        interval, = result.intervals
        assert interval.lower == interval.upper == F(-13, 50)
        assert interval.lower_refs == interval.upper_refs == (local.artifact_id,)
        assert result.checks[0].resource == Resource.LOCAL
        assert result.claim_id != claim_id(game, ValueClaim(_LOCAL, relation, F(-13, 50)))
        assert assess_value(game, ValueClaim(spec, relation, outside), (local,)).truth == "disproved"


@pytest.fixture(scope="module")
def evidence():
    game = chsh()
    local = make_evidence(game, _LOCAL, "local_enumeration",
                          {"strategy": ((0, 0), (0, 0)), "value": "3/4"})
    quantum = certify_quantum_strategy(game, exact_chsh_strategy())
    point = make_evidence(game, _Q, "quantum_strategy", quantum.witness)
    dual = verify_xor_dual(game, (F(9, 100),)*4)
    upper = make_evidence(game, ResourceSpec("quantum_commuting"), "xor_dual", dual.witness)
    return local, point, upper


def test_same_quantum_kind_can_have_a_strict_gap(evidence):
    game = chsh()
    local, point, upper = evidence
    claim = GapClaim(_Q, _PRODUCT, "1/10")
    result = assess_gap(game, claim, evidence)
    assert result.truth == "proved" and result.execution == "completed"
    _check_scope(game, claim, result, (Resource.QUANTUM_FINITE, Resource.LOCAL))
    high, low = result.intervals
    assert high.lower == F(3880899, 4546756) and high.upper == F(43, 50)
    assert high.lower_refs == (point.artifact_id,) and high.upper_refs == (upper.artifact_id,)
    assert low.lower == low.upper == F(3, 4)
    assert low.lower_refs == low.upper_refs == (local.artifact_id,)
    assert assess_gap(game, GapClaim(_Q, _PRODUCT, high.lower - low.upper), evidence).truth == "unknown"
    assert assess_gap(game, GapClaim(_Q, _PRODUCT, high.upper - low.lower), evidence).truth == "disproved"


@pytest.mark.parametrize("higher,lower", [
    (_LOCAL, _PRIVATE), (_PRIVATE, _LOCAL), (_NETWORK, _PRODUCT), (_PRODUCT, _LOCAL),
    (_PRODUCT, _PRIVATE), (_PRODUCT, _PRODUCT),
])
def test_structural_value_equality_disproves_strict_gap_without_artifacts(higher, lower):
    game = chsh()
    claim = GapClaim(higher, lower)
    result = assess_gap(game, claim)
    assert result.execution == "completed" and result.truth == "disproved"
    _check_scope(game, claim, result, (Resource.LOCAL, Resource.LOCAL))
    assert not result.checks and not result.verified_evidence
    assert all(i.lower is i.upper is None for i in result.intervals)
    assert assess_value(game, ValueClaim(higher, "at_least", "3/4")).truth == "unknown"


def test_unrestricted_entangled_point_and_hints_cannot_supply_a_product_lower_bound(evidence):
    game = chsh()
    local, point, upper = evidence
    spec = ResourceSpec("quantum_finite", (2, 2), state_constraint="product")
    hint = make_evidence(game, spec, "numerical_hint", {"value": "1", "guarantee": "exact"})
    claim = ValueClaim(spec, "at_least", "4/5")
    result = assess_value(game, claim, (point, hint, upper))
    assert result.execution == "completed" and result.truth == "unknown"
    interval, = result.intervals
    assert interval.lower is None and not interval.lower_refs
    assert interval.upper == F(43, 50) and interval.upper_refs == (upper.artifact_id,)
    assert result.numerical_hints == (hint.artifact_id,)
    assert point.artifact_id in result.verified_evidence
    assert assess_value(game, claim, (local, point)).truth == "disproved"
    point_only = make_evidence(game, _LOCAL, "local_strategy", {"strategy": local.payload["strategy"]})
    result = assess_value(game, ValueClaim(spec, "at_most", "3/4"), (point_only,))
    assert result.truth == "unknown" and result.intervals[0].upper is None
    property_result = assess_property(game, PropertyClaim("perfect_strategy", spec), (local, point))
    assert property_result.execution == "unsupported"


@pytest.mark.parametrize("spec", [
    ResourceSpec("quantum_finite", (1,), state_constraint="product"),
    ResourceSpec("local", shared_randomness="forbidden", network=_TRIANGLE),
    ResourceSpec("quantum_finite", shared_randomness="forbidden", network=_TRIANGLE,
                 state_constraint="product"),
    ResourceSpec("quantum_finite", shared_randomness="forbidden", network=SourceNetwork(2, ((0, 1),))),
    ResourceSpec("quantum_finite", state_constraint="ppt", ppt_cuts=((0,),)),
    ResourceSpec("quantum_finite", state_constraint="product", fixed_state=FixedState(np.eye(4)/4, (2, 2))),
    ResourceSpec("quantum_finite", measurement_class="projective"),
])
def test_unsupported_contracts_fail_before_value_or_gap_inference(spec, evidence):
    value = assess_value(chsh(), ValueClaim(spec, "at_least", "3/4"), evidence)
    gap = assess_gap(chsh(), GapClaim(spec, _PRIVATE), evidence)
    for result in (value, gap):
        assert result.execution == "unsupported" and result.truth == "unknown"


def test_gap_order_and_standard_receipt_schemas_remain_distinct(evidence):
    game = chsh()
    for higher, lower in ((_PRODUCT, _Q), (_NETWORK, ResourceSpec("nonsignalling"))):
        result = assess_gap(game, GapClaim(higher, lower), evidence)
        assert result.execution == "unsupported" and result.truth == "unknown"
    standard = assess_gap(game, GapClaim(_Q, _LOCAL), evidence)
    assert standard.schema == "nonlocalgames.claim_assessment.v2"
    capped = assess_value(game, ValueClaim(ResourceSpec("quantum_finite", (2, 2)), "at_least", 0), evidence)
    assert capped.schema == "nonlocalgames.dimension_claim_assessment.v1"
    assert standard.truth == capped.truth == "proved"


def test_equality_cannot_bypass_admission_failure_or_budget_exhaustion(evidence):
    game = chsh()
    local, point, _ = evidence
    claim = GapClaim(_PRODUCT, _NETWORK)
    forged = make_evidence(game, _LOCAL, "local_enumeration", {**local.payload, "value": "1"})
    for fake in (forged, assess_gap(game, claim), EvidenceCheck("fake", Resource.LOCAL, 1, 1, "fake")):
        failed = assess_gap(game, claim, (fake,))
        assert failed.truth == "unknown" and failed.execution == "invalid_evidence"
    limited = assess_gap(game, claim, evidence, budget=VerificationBudget(max_strategies=1))
    assert limited.truth == "unknown" and limited.execution == "budget_exceeded"
    assert limited.target_resource_ids == (resource_id(_PRODUCT), resource_id(_NETWORK))
    assert not limited.intervals
    for source, artifact in ((_NETWORK, local), (_PRIVATE, local), (_PRODUCT, point)):
        restricted = make_evidence(game, source, artifact.kind, artifact.payload)
        failed = assess_gap(game, claim, (restricted,))
        assert failed.execution == "unsupported" and failed.truth == "unknown"


def test_quarantine_even_a_conflict_outside_the_projected_model(monkeypatch):
    from nonlocalgames.claims import admission

    checks = iter((EvidenceCheck("point", Resource.QUANTUM_FINITE, F(1), None, "test"),
                   EvidenceCheck("upper", Resource.NONSIGNALLING, None, F(3, 4), "test")))
    monkeypatch.setattr(admission, "verify_artifact", lambda *args, **kwargs: next(checks))
    result = assess_gap(chsh(), GapClaim(_PRODUCT, _NETWORK), (object(), object()))
    assert result.execution == "conflict" and result.truth == "unknown"
    assert result.verified_evidence == ("point", "upper")
    assert result.target_resource_ids == (resource_id(_PRODUCT), resource_id(_NETWORK))
    assert not result.intervals
