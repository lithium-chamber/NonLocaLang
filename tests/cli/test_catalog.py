"""Catalog reports preserve replay inputs and distinguish query scope from support."""
import json

import pytest

from nonlocalgames import ResourceSpec
from nonlocalgames.claims import GapClaim, claim_id, claim_to_dict, evidence_to_dict
from nonlocalgames.cli import main
from nonlocalgames.core.serialization import to_dict
from nonlocalgames.discovery import representative_evidence, xor3_game
from nonlocalgames.discovery.weighted_run import run_weighted_chsh


def _write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def _command(capsys, *args):
    main(list(args))
    return json.loads(capsys.readouterr().out)


def test_pool_inputs_can_be_replayed_by_the_claim_command(tmp_path, capsys, monkeypatch):
    import cvxpy

    monkeypatch.setattr(cvxpy.Problem, "solve", lambda *a, **kw: pytest.fail("unexpected solve"))
    game = xor3_game(10)
    claim = GapClaim(ResourceSpec("quantum_finite"), ResourceSpec("local"))
    verifier = _write(tmp_path / "game", to_dict(game))
    definition = _write(tmp_path / "definition", claim_to_dict(game, claim))
    bundles = [["--bundle", verifier, definition,
                _write(tmp_path / str(i), [evidence_to_dict(a)])]
               for i, a in enumerate(representative_evidence(10))]
    left, right = bundles
    key = claim_id(game, claim)
    result = _command(capsys, "catalog", *left, *right, "--claim-id", key, "--pool", "--include-inputs")
    assert result == _command(capsys, "catalog", *right, *left, "--claim-id", key, "--pool", "--include-inputs")
    assert result["schema"] == "nonlocalgames.claim_catalog.v1"
    assert len(result["checker"]["source_sha256"]) == 64
    assert str(tmp_path) not in json.dumps(result)
    q, = result["questions"]
    assert q["status"] == "proved" and q["claim_id"] == key
    assert len(q["artifacts"]) == 2 and len(q["members"]) == 2
    assert q["definition"]["threshold"] == "0"
    assert {r["source_id"] for r in q["members"]} == {s["source_id"] for s in result["sources"]}
    for i, replay in enumerate([*q["members"], q["pooled"]]):
        evidence = [q["artifacts"][a] for a in replay["artifact_ids"]]
        receipt = _command(capsys, "claim", _write(tmp_path / "g", q["game"]),
                           _write(tmp_path / "d", q["definition"]), _write(tmp_path / "e", evidence))
        assert receipt == replay["assessment"]
        assert receipt["truth"] == ("unknown" if i < 2 else "proved")

    summary = _command(capsys, "catalog", *left, *right, "--limit", "0")
    assert not summary["questions"] and summary["summary"]["statuses"]["unknown"] == 1
    assert summary["matched_questions"] == 1 and summary["pool"] is False
    limited = _command(capsys, "catalog", *left, *right, "--pool", "--budget",
                       _write(tmp_path / "limit", {"max_artifacts": 1}))
    q, = limited["questions"]
    assert q["pooled"]["assessment"]["execution"] == "budget_exceeded"
    assert q["status"] == "unknown" and "game" not in q and "artifacts" not in q


def test_partial_coverage_filters_and_generation_errors(tmp_path, capsys):
    from nonlocalgames.claims import VerificationBudget

    partial, limited = tmp_path / "partial", tmp_path / "limited"
    run_weighted_chsh(partial, steps=4, max_new=2, screen=False)
    run_weighted_chsh(limited, steps=4, max_new=1, screen=False,
                      verification_budget=VerificationBudget(max_strategies=1))
    grids = ("--weighted", str(limited), "--weighted", str(partial))
    data = _command(capsys, "catalog", *grids)
    source, = (s for s in data["sources"] if s["member_count"] == 1)
    assert source["run"]["missing_member_indices"] == [1, 2, 3, 4]
    page = _command(capsys, "catalog", *grids, "--source-id", source["source_id"], "--status", "disproved")
    q, = page["questions"]
    assert len(q["members"]) == 2 and page["summary"]["completed_members"] == 2
    failed, = (m for m in q["members"] if m["source_id"] == source["source_id"])
    assert failed["assessment"] is None and failed["weighted"]["replay_execution"] == "budget_exceeded"
    assert failed["artifact_ids"] == [] and failed["weighted"]["k"] == 0
    assert _command(capsys, "catalog", *grids, "--offset", "1")["questions"] == data["questions"][1:]
    assert _command(capsys, "catalog", *grids, "--verifier-id", "missing")["matched_questions"] == 0


@pytest.mark.parametrize("args, expected", [
    ([], "at least one"),
    (["--xor3", "missing", "--max-members", "1"], "budget_exceeded"),
    (["--bundle", "a", "b"], "expected 3 arguments"),
])
def test_invalid_queries_emit_no_results(capsys, args, expected):
    with pytest.raises(SystemExit) as error:
        main(["catalog", *args])
    captured = capsys.readouterr()
    assert error.value.code == 2 and captured.out == "" and expected in captured.err
