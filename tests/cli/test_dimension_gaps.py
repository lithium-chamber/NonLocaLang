"""Replay ordered dimension-gap questions through the standalone and catalog CLIs."""
import json

import pytest

from nonlocalgames import ResourceSpec
from nonlocalgames.claims import GapClaim, claim_id, claim_to_dict, evidence_to_dict
from nonlocalgames.cli import main
from nonlocalgames.core.identity import resource_id
from nonlocalgames.core.serialization import to_dict
from nonlocalgames.discovery import representative_evidence, xor3_game
from nonlocalgames.networks import SourceNetwork


GAME = xor3_game(10)
GRAPH = SourceNetwork(2, ((0, 1),))


def _cap(a, b):
    return ResourceSpec("quantum_finite", (a, b))


def _files(folder, claim, artifacts):
    folder.mkdir(exist_ok=True)
    paths = []
    for name, data in (("game", to_dict(GAME)), ("definition", claim_to_dict(GAME, claim)),
                       ("evidence", [evidence_to_dict(a) for a in artifacts])):
        path = folder / name
        path.write_text(json.dumps(data), encoding="utf-8")
        paths.append(str(path))
    return paths


def _run(capsys, *argv):
    main(list(argv))
    return json.loads(capsys.readouterr().out)


def _intervals(receipt, claim, models):
    resources = claim.higher, claim.lower
    assert receipt["schema"] == "nonlocalgames.dimension_gap_assessment.v1"
    assert receipt["claim_id"] == claim_id(GAME, claim) and receipt["execution"] == "completed"
    assert receipt["target_resource_ids"] == list(map(resource_id, resources))
    for row, spec, model in zip(receipt["intervals"], resources, models, strict=True):
        assert row["target_resource_id"] == resource_id(spec)
        assert row["resource"] == spec.kind.value and row["value_model"] == model
        dims = spec.local_dimensions
        assert row["local_dimensions"] == (None if dims is None else list(dims))
        assert isinstance(row["rule"], str) and row["rule"]
    return receipt["intervals"]


def test_catalog_rechecks_separate_thresholds_and_excludes_incomparable_caps(tmp_path, capsys):
    local, point = representative_evidence(10)
    # The (1,4) model has the local linear value even though neither
    # dimension tuple dominates the other. The two nontrivial caps do not.
    positive = GapClaim(_cap(2, 2), _cap(1, 4))
    boundary = GapClaim(positive.higher, positive.lower, "4/75")  # 187/225 − 7/9
    incomparable = GapClaim(_cap(2, 3), _cap(3, 2))
    args = ["catalog", "--pool", "--include-inputs"]
    for i, claim in enumerate((positive, boundary, incomparable)):
        for j, artifact in enumerate((local, point)):
            args.extend(["--bundle", *_files(tmp_path / f"{i}-{j}", claim, [artifact])])
    report = _run(capsys, *args)
    assert report["matched_questions"] == 3
    assert report["summary"]["completed_members"] == 4
    assert report["summary"]["pooled_attempts"] == 2
    questions = {q["claim_id"]: q for q in report["questions"]}
    for claim, verdict in ((positive, "proved"), (boundary, "unknown")):
        q = questions[claim_id(GAME, claim)]
        assert q["definition"] == claim_to_dict(GAME, claim)
        assert [m["assessment"]["truth"] for m in q["members"]] == ["unknown", "unknown"]
        receipt = q["pooled"]["assessment"]
        assert receipt["truth"] == q["status"] == verdict
        high, low = _intervals(receipt, claim, ("quantum_finite", "local"))
        assert high["lower"] == "187/225" and high["lower_refs"] == [point.artifact_id]
        assert high["upper"] is None
        assert low["lower"] == low["upper"] == "7/9"
        assert low["lower_refs"] == low["upper_refs"] == [local.artifact_id]
        ordered = sorted((local, point), key=lambda a: a.artifact_id)
        assert receipt == _run(capsys, "claim", *_files(tmp_path, claim, ordered))
    rejected = questions[claim_id(GAME, incomparable)]
    assert rejected["status"] == "unverified" and rejected["pooled"] is None
    for member in rejected["members"]:
        assert member["assessment"]["execution"] == "unsupported"
        assert member["assessment"]["truth"] == "unknown"


def test_nested_caps_check_each_factor_even_when_joint_dimensions_fit(tmp_path, capsys):
    local, point, dual = representative_evidence(10, tight=True)
    claim = GapClaim(_cap(4, 8), _cap(2, 8))
    receipt = _run(capsys, "claim", *_files(tmp_path, claim, [local, point, dual]))
    high, low = _intervals(receipt, claim, ("quantum_finite", "quantum_finite"))
    # A (4,4) witness fits only the higher cap. The commuting upper applies to both.
    assert receipt["truth"] == "unknown"
    assert receipt["checks"][1]["actual_dimensions"] == [4, 4]
    assert high["lower"] == "5/6" and high["lower_refs"] == [point.artifact_id]
    assert low["lower"] == "7/9" and low["lower_refs"] == [local.artifact_id]
    assert high["upper"] == low["upper"] == "5/6"
    assert high["upper_refs"] == low["upper_refs"] == [dual.artifact_id]


@pytest.mark.parametrize("lower", [
    ResourceSpec("local"),
    ResourceSpec("local", shared_randomness="forbidden", network=GRAPH),
    ResourceSpec("quantum_finite", (3, 5), shared_randomness="forbidden", network=GRAPH,
                 state_constraint="product", measurement_class="projective"),
])
def test_dimension_vs_local_value_retains_original_resource_and_dimensions(tmp_path, capsys, lower):
    claim = GapClaim(_cap(2, 2), lower)
    receipt = _run(capsys, "claim", *_files(tmp_path, claim, representative_evidence(10)))
    high, low = _intervals(receipt, claim, ("quantum_finite", "local"))
    assert high["lower"] == "187/225" and low["upper"] == "7/9"
    assert receipt["truth"] == "proved"
