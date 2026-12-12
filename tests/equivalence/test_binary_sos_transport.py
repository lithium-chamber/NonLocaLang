"""Transport the factors themselves, including marginal terms and ordered words."""
from fractions import Fraction as F

import pytest

from nonlocalgames import Game, ResourceSpec, Scenario
from nonlocalgames.certificates.binary_sos import binary_sos_payload
from nonlocalgames.certificates.coupled_tilted import coupled_tilted_evidence, coupled_tilted_upper
from nonlocalgames.claims import (
    GapClaim, VerificationBudget, assess_gap, make_evidence, verify_artifact,
)
from nonlocalgames.claims.types import EvidenceError
from nonlocalgames.core.identity import verifier_id
from nonlocalgames.equivalence import Relabelling, relabel_evidence, relabel_game

KEEP, FLIP = (0, 1), (1, 0)
COMMUTING = ResourceSpec("quantum_commuting")


def _example():
    # H=A1.  I-H = P†P/2 for P=A0 - A0 A1, with Alice's order essential.
    game = Game.from_rule(Scenario((2, 3), (2, 2)), lambda x, a: (-1)**a[0],
                          distribution={(1, 2): 1})
    p = {((0, 0),): 1, ((0, 0), (0, 1)): -1}
    payload = binary_sos_payload(game, 1, [(F(1, 2), p)])
    mapping = Relabelling(game.scenario, (1, 0), ((1, 2, 0), (1, 0)),
                           ((KEEP, FLIP, FLIP), (FLIP, KEEP)))
    return game, make_evidence(game, COMMUTING, "binary_sos", payload), mapping


def test_directed_letter_substitution_and_composition():
    game, original, first = _example()
    target = relabel_game(game, first)
    moved = relabel_evidence(game, original, first)
    assert moved.receipt.target_game_id == verifier_id(target)
    assert moved.receipt.source_evidence_id == original.artifact_id
    assert target.scenario.input_sizes == (3, 2)
    assert moved.artifact.payload["squares"][0]["terms"] == [
        {"word": [[1, 1]], "coefficient": "1"},
        {"word": [[1, 1], [1, 0]], "coefficient": "1"}]
    second = Relabelling(first.target, input_maps=((2, 1, 0), (0, 1)),
                         output_maps=((FLIP, KEEP, KEEP), (FLIP, FLIP)))
    two = relabel_evidence(target, moved.artifact, second).artifact
    direct = relabel_evidence(game, original, first.then(second)).artifact
    assert two == direct
    assert relabel_evidence(target, moved.artifact, first.inverse()).artifact == original


@pytest.mark.parametrize("slope, score, verdict", [
    ("98/99", F(24601, 29598), "proved"),
    ("999/1000", F(5001999, 6003994), "disproved"),
])
def test_tilted_interval_and_microgap_survive_coordinate_changes(slope, score, verdict):
    game, (local, lower, _) = coupled_tilted_evidence(slope)
    upper = coupled_tilted_upper(slope)
    rename = Relabelling(game.scenario, (1, 0), ((3, 2, 0, 1), (1, 3, 0, 2)),
                          ((FLIP, FLIP, KEEP, FLIP), (KEEP, FLIP, KEEP, FLIP)))
    target = relabel_game(game, rename)
    raw = (local, lower, upper)
    fresh = tuple(relabel_evidence(game, a, rename).artifact for a in raw)
    assert all(a.game_id == verifier_id(target) != verifier_id(game) for a in fresh)
    claim = GapClaim(ResourceSpec("quantum_finite"), ResourceSpec("local"), "1/1000000")
    result = assess_gap(target, claim, fresh)
    assert result.execution == "completed" and result.truth == verdict
    quantum, _ = result.intervals
    assert quantum.lower == quantum.upper == score
    assert quantum.upper_refs == (fresh[2].artifact_id,)
    assert tuple(relabel_evidence(target, a, rename.inverse()).artifact for a in fresh) == raw


def test_fingerprint_rewrite_and_unbudgeted_target_fail():
    game, original, mapping = _example()
    target = relabel_game(game, mapping)
    rebound = make_evidence(target, COMMUTING, "binary_sos",
                            dict(original.payload, game_id=verifier_id(target)))
    with pytest.raises(EvidenceError):
        verify_artifact(target, rebound)
    damaged = make_evidence(game, COMMUTING, "binary_sos", dict(original.payload, upper_bound="0"))
    with pytest.raises(EvidenceError, match="residual"):
        relabel_evidence(game, damaged, mapping)

    # A sign flip extends "1" to "-1". Source admission alone cannot enforce this limit.
    constant = Game.from_rule(Scenario((1, 1), (2, 2)), lambda x, a: 0)
    one = binary_sos_payload(constant, 1, [(1, {((0, 0),): 1})])
    proof = make_evidence(constant, COMMUTING, "binary_sos", one)
    flip = Relabelling(constant.scenario, output_maps=((FLIP,), (KEEP,)))
    cap = VerificationBudget(max_wire_scalar_chars=1)
    assert verify_artifact(constant, proof, budget=cap).upper == 1
    with pytest.raises(EvidenceError) as error:
        relabel_evidence(constant, proof, flip, budget=cap)
    assert error.value.issue.code == "budget_exceeded"
