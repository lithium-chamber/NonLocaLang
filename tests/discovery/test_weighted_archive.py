"""The catalog and weighted ledger share one admission and replay path."""
from collections import Counter

import pytest

from nonlocalgames.claims import VerificationBudget, assess_gap, claim_id
from nonlocalgames.claims.types import EvidenceError
from nonlocalgames.core.identity import verifier_id
from nonlocalgames.discovery import _weighted_record, ledger
from nonlocalgames.discovery.ledger import load_ledger, load_weighted_members
from nonlocalgames.discovery.weighted_run import run_weighted_chsh


def test_single_pass_retains_inputs_and_matches_the_ledger(tmp_path, monkeypatch):
    full, partial = tmp_path / 'full', tmp_path / 'partial'
    saved = VerificationBudget(max_strategies=10)
    run_weighted_chsh(full, steps=2, screen=False, verification_budget=saved)
    run_weighted_chsh(partial, steps=4, screen=False, verification_budget=saved, max_new=2)
    limit = VerificationBudget(max_quantum_joint_dimension=4)
    expected = load_ledger([full, partial], budget=limit)

    reads, attempts = Counter(), []
    load = ledger.load_checkpoint

    def count_read(path, size):
        reads[path] += 1
        return load(path, size)

    def capture(game, claim, artifacts, *, budget):
        result = assess_gap(game, claim, artifacts, budget=budget)
        attempts.append((game, claim, artifacts, budget, result))
        return result

    monkeypatch.setattr(ledger, 'load_checkpoint', count_read)
    monkeypatch.setattr(_weighted_record, 'assess_gap', capture)
    runs, members = load_weighted_members([partial, full], budget=limit, max_members=5)
    assert runs == expected.runs
    assert len(reads) == 7 and set(reads.values()) == {1}
    assert len(members) == len(attempts) == 5
    assert [(m.occurrence.run_id, m.occurrence.k) for m in members] == [
        (run.run_id, k) for run in runs for k in range(run.member_count)]
    assert {m.occurrence for m in members} == set(expected.occurrences)
    assert {m.fact() for m in members} == set(expected.facts)
    for m, (game, claim, artifacts, budget, result) in zip(members, attempts, strict=True):
        assert m.game is game and m.claim is claim and m.artifacts is artifacts
        assert m.budget is budget and m.assessment is result
        assert budget == VerificationBudget(max_strategies=10, max_quantum_joint_dimension=4)
        assert verifier_id(game) == m.occurrence.verifier_id
        assert claim_id(game, claim) == m.occurrence.claim_id
        assert {a.artifact_id for a in artifacts} == set(result.verified_evidence)


def test_preflight_limits_and_failed_attempts(tmp_path, monkeypatch):
    path = tmp_path / 'grid'
    run_weighted_chsh(path, steps=4, screen=False, max_new=1)
    limit = VerificationBudget(max_strategies=1)
    _, (member,) = load_weighted_members(path, budget=limit)
    assert member.occurrence.archived_execution == 'completed'
    assert member.occurrence.replay_execution == member.assessment.execution == 'budget_exceeded'
    assert member.occurrence.replay_issues == member.assessment.issues
    assert member.artifacts and member.budget == limit and member.fact() is None

    failed = tmp_path / 'failed'
    run_weighted_chsh(failed, steps=4, screen=False, max_new=1, verification_budget=limit)
    _, (member,) = load_weighted_members(failed)
    assert member.occurrence.archived_execution == member.occurrence.replay_execution == 'budget_exceeded'
    assert member.artifacts == () and member.assessment is None and member.fact() is None
    assert member.budget == limit and claim_id(member.game, member.claim) == member.occurrence.claim_id

    monkeypatch.setattr(ledger, '_read_member', lambda *a: pytest.fail('unexpected member read'))
    with pytest.raises(EvidenceError, match='max_members'):
        load_weighted_members([path, failed], max_members=1)
