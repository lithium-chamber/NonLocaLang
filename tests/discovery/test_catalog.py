"""Join checked inputs across families without narrowing their evidentiary scope."""
from dataclasses import replace
from fractions import Fraction
import json

import pytest

from nonlocalgames import ResourceSpec
from nonlocalgames.certificates.coupled_tilted import coupled_tilted_evidence
from nonlocalgames.claims import (
    GapClaim, ValueClaim, VerificationBudget, assess_gap, claim_id, claim_to_dict, evidence_to_dict,
    make_evidence,
)
from nonlocalgames.claims.types import EvidenceError, ExecutionStatus
from nonlocalgames.core.identity import verifier_id
from nonlocalgames.core.serialization import to_dict
from nonlocalgames.discovery import representative_evidence, xor3_game
from nonlocalgames.discovery.catalog import load_catalog
from nonlocalgames.discovery.ledger import load_ledger
from nonlocalgames.discovery.weighted_chsh import weighted_chsh_member
from nonlocalgames.discovery.weighted_run import run_weighted_chsh
from nonlocalgames.games import biased_chsh

QUANTUM = ResourceSpec("quantum_finite")
LOCAL = ResourceSpec("local")
GAP = GapClaim(QUANTUM, LOCAL)


def _bundle(root, game, artifacts, claim=GAP):
    root.mkdir()
    paths = tuple(root / f"{name}.json" for name in ("game", "definition", "evidence"))
    documents = to_dict(game), claim_to_dict(game, claim), [evidence_to_dict(a) for a in artifacts]
    for path, data in zip(paths, documents, strict=True):
        path.write_text(json.dumps(data), encoding="utf-8")
    return paths


def test_complementary_unknowns_need_fresh_joint_replay(tmp_path, monkeypatch):
    from nonlocalgames.discovery.catalog import query

    game = xor3_game(1)
    local, quantum = representative_evidence(1)
    hint = make_evidence(game, QUANTUM, "numerical_hint", {"truth": "disproved"})
    bundles = [_bundle(tmp_path / "left", game, (local, hint)),
               _bundle(tmp_path / "right", replace(game, name="alias"), (quantum, quantum))]
    default = load_catalog(bundles=bundles)
    key = claim_id(game, GAP)
    assert default.resolve(key).status == "unknown"
    assert default.resolve(key).pooled is None
    raw = []

    def audit(*args, **kwargs):
        raw.append(args[2])
        return assess_gap(*args, **kwargs)

    monkeypatch.setattr(query, "assess_gap", audit)
    catalog = load_catalog(bundles=reversed(bundles), pool=True)
    q = catalog.resolve(key)
    assert catalog.search(source_id=q.members[0].source_id, status="proved") == (q,)
    assert all(m.assessment.truth == "unknown" for m in q.members)
    assert sum(len(m.assessment.numerical_hints) for m in q.members) == 1
    assert q.reason == "pooled_verified_proof"
    assert raw == [q.pooled_artifacts] and set(raw[0]) == {local, quantum}
    assert q.pooled == assess_gap(game, GAP, q.pooled_artifacts)
    assert q.pooled.intervals[0].lower_refs == (quantum.artifact_id,)
    assert q.pooled.intervals[1].upper_refs == (local.artifact_id,)
    assert catalog.summary["pooled_attempts"] == 1
    assert load_catalog(bundles=bundles, pool=True) == catalog


def test_joint_disproof_and_separate_pool_budget(tmp_path):
    game = xor3_game(0)
    pieces = [_bundle(tmp_path / str(i), game, (a,))
              for i, a in enumerate(representative_evidence(0))]
    q, = load_catalog(bundles=pieces, pool=True).questions
    assert q.status == "disproved" and q.reason == "pooled_verified_disproof"
    assert all(m.assessment.truth == "unknown" for m in q.members)
    q, = load_catalog(bundles=pieces, pool=True, budget=VerificationBudget(max_artifacts=1)).questions
    assert q.status == "unknown"
    assert q.pooled.execution == "budget_exceeded" and not q.pooled.verified_evidence


def test_failed_member_cannot_lend_a_good_artifact_to_a_pool(tmp_path):
    game = xor3_game(1)
    local, quantum = representative_evidence(1)
    invalid = make_evidence(game, LOCAL, "local_enumeration", {**local.payload, "value": "1"})
    paths = _bundle(tmp_path / "bad", game, (quantum, invalid))
    q, = load_catalog(bundles=[paths]).questions
    assert q.status == "unverified" and q.members[0].assessment.execution == "invalid_evidence"
    q, = load_catalog(bundles=[paths, _bundle(tmp_path / "local", game, (local,)),
                               _bundle(tmp_path / "empty", game, ())], pool=True).questions
    assert len(q.members) == 3 and q.status == "unknown"
    assert q.pooled_artifacts == (local,)


@pytest.mark.parametrize("limits", [{"max_artifacts": 1}, {"max_artifact_bytes": 5}])
def test_bundle_admission_reports_budget_exhaustion(tmp_path, limits):
    paths = _bundle(tmp_path / "point", xor3_game(1), representative_evidence(1))
    with pytest.raises(EvidenceError) as error:
        load_catalog(bundles=[paths], budget=VerificationBudget(**limits))
    assert error.value.issue.code == ExecutionStatus.BUDGET_EXCEEDED


def test_coupled_tilted_questions_preserve_threshold_and_resource(tmp_path):
    game, evidence = coupled_tilted_evidence("999/1000")
    claims = (GAP, GapClaim(QUANTUM, LOCAL, "1/1000000"),
              ValueClaim(ResourceSpec("quantum_finite", (4, 4)), "at_least", "5001999/6003994"),
              ValueClaim(ResourceSpec("quantum_finite", (2, 2)), "at_least", "5001999/6003994"))
    bundles = [_bundle(tmp_path / str(i), game, evidence, claim) for i, claim in enumerate(claims)]
    catalog = load_catalog(bundles=bundles, pool=True)
    assert len(catalog.search(verifier_id=verifier_id(game))) == 4
    assert catalog.summary["pooled_attempts"] == 0
    assert [catalog.resolve(claim_id(game, c)).status for c in claims] == [
        "proved", "unknown", "proved", "unknown"]
    assert catalog.search(claim_id="absent") == ()
    with pytest.raises(KeyError):
        catalog.resolve("absent")


def test_weighted_and_standalone_overlap_without_changing_grid_coverage(tmp_path):
    run = tmp_path / "run"
    run_weighted_chsh(run, steps=4, grid_denominator=1, screen=False, max_new=2)
    p = Fraction(1, 4)
    game = biased_chsh(p)
    artifacts = weighted_chsh_member(p, grid_denominator=16, verification_budget=VerificationBudget())
    bundle = _bundle(tmp_path / "point", game, artifacts)
    catalog = load_catalog(weighted=run, bundles=[bundle], pool=True, max_members=3)
    ledger = load_ledger(run)
    source, = (s for s in catalog.sources if s.run)
    assert source.run == ledger.runs[0] and source.run.missing_member_indices == (2, 3, 4)
    assert catalog.summary["members"] == 3 and catalog.summary["questions"] == 2
    q, = catalog.search(source_id=source.source_id, status="proved")
    assert q.claim_id == claim_id(game, GAP) and len(q.members) == 2
    grid, = (m for m in q.members if m.weighted)
    assert grid.weighted == ledger.resolve(q.claim_id).occurrences[0]
    assert grid.weighted.k == 1 and grid.assessment.truth == "unknown"
    assert len(q.pooled.verified_evidence) == 3  # one local proof, two distinct quantum witnesses
    assert q.pooled.truth == "proved"


def test_failed_generation_keeps_identity_without_synthetic_fact(tmp_path):
    run_weighted_chsh(tmp_path, steps=2, screen=False, max_new=1,
                      verification_budget=VerificationBudget(max_strategies=1))
    q, = load_catalog(weighted=tmp_path).questions
    assert q.status == "unverified" and q.claim_id == claim_id(biased_chsh(0), GAP)
    assert q.members[0].assessment is None and q.members[0].weighted.replay_execution == "budget_exceeded"


def test_preflight_counts_every_format_before_reading_proofs(tmp_path, monkeypatch):
    from nonlocalgames.discovery import ledger

    run = tmp_path / "run"
    run_weighted_chsh(run, steps=2, screen=False, max_new=1)
    monkeypatch.setattr(ledger, "_read_member", lambda *a: pytest.fail("opened a member"))
    with pytest.raises(EvidenceError, match="max_members") as error:
        load_catalog(bundles=[("g", "q", "a")], xor3="missing", weighted=run, max_members=513)
    assert error.value.issue.code == ExecutionStatus.BUDGET_EXCEEDED
    with pytest.raises(EvidenceError, match="max_members"):
        load_catalog(xor3="missing", max_members=511)


def test_duplicate_content_and_ambiguous_options_fail(tmp_path):
    game = xor3_game(1)
    a, b = representative_evidence(1)
    bundles = [_bundle(tmp_path / "a", game, (a, b)),
               _bundle(tmp_path / "b", replace(game, name="copy"), (b, a, a))]
    with pytest.raises(ValueError, match="Duplicate"):
        load_catalog(bundles=bundles)
    for kwargs, error in [({}, ValueError), ({"pool": 1}, TypeError), ({"budget": {}}, TypeError),
                          ({"max_members": False}, ValueError), ({"bundles": ["abc"]}, ValueError)]:
        with pytest.raises(error):
            load_catalog(**kwargs)


def test_contradictory_completed_intervals_quarantine_even_agreeing_verdicts(tmp_path, monkeypatch):
    from nonlocalgames.discovery.catalog import sources

    game = xor3_game(1)
    claims = ValueClaim(LOCAL, "at_least", "1/4")
    a, b = representative_evidence(1)
    bundles = [_bundle(tmp_path / "a", game, (a,), claims),
               _bundle(tmp_path / "b", game, (a, b), claims)]
    load = sources.load_claim_files

    def disagree(*paths, **kwargs):
        result = load(*paths, **kwargs)
        if len(result.artifacts) == 2:
            interval, = result.assessment.intervals
            changed = replace(interval, lower=Fraction(1, 2), upper=Fraction(1, 2))
            result = replace(result, assessment=replace(result.assessment, intervals=(changed,)))
        return result

    monkeypatch.setattr(sources, "load_claim_files", disagree)
    for pool in (False, True):
        q, = load_catalog(bundles=bundles, pool=pool).questions
        assert all(m.assessment.truth == "proved" for m in q.members)
        assert q.status == "conflict" and q.pooled is None
