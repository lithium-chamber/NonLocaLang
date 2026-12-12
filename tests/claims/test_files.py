"""Standalone file replay shares the public claim checkers and strict data budgets."""
import json

import pytest

from nonlocalgames import ResourceSpec
from nonlocalgames.claims import (
    GapClaim, ValueClaim, VerificationBudget, assess_gap, assess_value, claim_to_dict,
    evidence_to_dict, make_evidence,
)
from nonlocalgames.claims.files import load_claim_files
from nonlocalgames.core.serialization import to_dict
from nonlocalgames.discovery import representative_evidence, xor3_game


def _write(tmp_path, claim, artifacts):
    game = xor3_game(1)
    paths = tuple(tmp_path / f"{name}.json" for name in ("game", "definition", "evidence"))
    docs = (to_dict(game), claim_to_dict(game, claim), [evidence_to_dict(a) for a in artifacts])
    for path, doc in zip(paths, docs, strict=True):
        path.write_text(json.dumps(doc), encoding="utf-8")
    return paths


@pytest.mark.parametrize(("claim", "assess"), [
    (ValueClaim(ResourceSpec("quantum_finite", (2, 2)), "at_least", "401/450"), assess_value),
    (GapClaim(ResourceSpec("quantum_finite"), ResourceSpec("local")), assess_gap),
])
def test_inputs_and_receipt_survive_replay(tmp_path, claim, assess):
    artifacts = representative_evidence(1)
    paths = _write(tmp_path, claim, artifacts)
    replay = load_claim_files(*paths)
    assert replay.game == xor3_game(1)
    assert replay.claim == claim
    assert replay.artifacts == artifacts
    assert replay.assessment == assess(replay.game, claim, artifacts)
    assert replay.assessment.truth == "proved"

    limited = load_claim_files(*paths, budget=VerificationBudget(max_strategies=1))
    assert limited.assessment.execution == "budget_exceeded"
    assert limited.assessment.truth == "unknown"
    assert limited.artifacts == artifacts


def test_valid_envelope_with_false_local_optimum_remains_a_failed_replay(tmp_path):
    local = ResourceSpec("local")
    claimed = make_evidence(xor3_game(1), local, "local_enumeration",
                            {"strategy": [[0, 0, 0], [0, 0, 0]], "value": "1"})
    files = _write(tmp_path, ValueClaim(local, "at_least", 1), (claimed,))
    result = load_claim_files(*files)
    assert result.assessment.execution == "invalid_evidence"
    assert result.assessment.issues[0].evidence_id == claimed.artifact_id
    assert result.assessment.truth == "unknown"


@pytest.mark.parametrize(("options", "message"), [
    ({"max_file_bytes": 5}, "max_file_bytes"),
    ({"max_game_entries": 35}, "max_entries"),
    ({"budget": VerificationBudget(max_wire_scalar_chars=4)}, "max_chars"),
    ({"budget": VerificationBudget(max_artifacts=1)}, "max_artifacts"),
    ({"budget": VerificationBudget(max_artifact_bytes=50)}, "max_bytes"),
])
def test_file_limits_apply_before_assessment(tmp_path, options, message):
    claim = ValueClaim(ResourceSpec("quantum_finite"), "at_least", "401/450")
    files = _write(tmp_path, claim, representative_evidence(1))
    with pytest.raises(ValueError, match=message):
        load_claim_files(*files, **options)
