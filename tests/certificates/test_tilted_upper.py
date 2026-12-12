"""Check the rational upper identities against independently scored finite strategies."""
from fractions import Fraction as F

import pytest

from nonlocalgames import ResourceSpec
from nonlocalgames.certificates.coupled_tilted import (
    coupled_tilted_evidence, coupled_tilted_game, coupled_tilted_upper,
)
from nonlocalgames.claims import (
    GapClaim, ValueClaim, VerificationBudget, assess_gap, assess_value, make_evidence,
    verify_evidence_bundle,
)
from nonlocalgames.core.identity import verifier_id


@pytest.mark.parametrize("slope,score,gap", [
    ("98/99", F(24601, 29598), F(1, 14799)),
    ("999/1000", F(5001999, 6003994), F(2, 3001997)),
])
def test_exact_endpoints_admit_attainment_and_exclude_strict_equality(slope, score, gap):
    game, original = coupled_tilted_evidence(slope)
    upper = coupled_tilted_upper(slope)
    raw = (*original, upper)
    bundle = verify_evidence_bundle(game, raw)
    assert bundle.execution == "completed"
    intervals = {i.resource: i for i in bundle.intervals}
    assert intervals["local"].upper == score - gap
    assert intervals["nonsignalling"].lower > score
    for model in ("quantum_finite", "quantum_closure", "quantum_commuting"):
        interval = intervals[model]
        assert interval.lower == interval.upper == score
        assert interval.lower_refs == (original[1].artifact_id,)
        assert interval.upper_refs == (upper.artifact_id,)
        claim = GapClaim(ResourceSpec(model), ResourceSpec("local"), gap)
        assert assess_gap(game, claim, (original[0], upper)).truth == "disproved"

    capped = ValueClaim(ResourceSpec("quantum_finite", (1, 1)), "at_most", score)
    scoped = assess_value(game, capped, (original[1], upper))
    assert scoped.truth == "proved" and scoped.intervals[0].lower is None


@pytest.mark.parametrize("outer", [False, True])
def test_rebinding_the_other_slopes_proof_does_not_transfer_the_bound(outer):
    upper = coupled_tilted_upper("999/1000")
    game = coupled_tilted_game("98/99")
    payload = upper.payload
    if outer:
        payload["game_id"] = verifier_id(game)
    forged = make_evidence(game, upper.resource, upper.kind, payload)
    result = verify_evidence_bundle(game, (forged,))
    assert result.execution == "invalid_evidence"
    assert result.issues[0].evidence_id == forged.artifact_id


def test_bridge_and_ordered_expansion_budget():
    upper = coupled_tilted_upper("999/1000")
    game = coupled_tilted_game("999/1000")
    # Two blocks with six- and five-term factors, plus a two-term bridge.
    for count, status in ((125, "budget_exceeded"), (126, "completed")):
        result = verify_evidence_bundle(game, (upper,), budget=VerificationBudget(max_variables=count))
        assert result.execution == status
        if result.issues:
            assert result.issues[0].evidence_id == upper.artifact_id
    payload = upper.payload
    payload["squares"].pop()
    forged = make_evidence(game, upper.resource, upper.kind, payload)
    assert verify_evidence_bundle(game, (forged,)).execution == "invalid_evidence"
