"""Join only identical finite-game questions and optionally recheck joint evidence."""
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from operator import attrgetter

from ...claims import (ClaimAssessment, EvidenceArtifact, ExecutionStatus, GapClaim,
                       VerificationBudget, assess_gap, assess_value)
from ...core.identity import verifier_id
from ..ledger import QuestionStatus, _resolution
from ..provenance import runtime_provenance
from .sources import BundlePaths, File, Member, Source, read_sources


def _pool(members, budget):
    """Submit a new, deduplicated raw proof bundle under the caller's limits."""
    eligible = [m for m in members if m.completed]
    if len(eligible) < 2:
        return (), None
    unique = {}
    for member in eligible:
        proofs = set(member.assessment.verified_evidence)
        for artifact in member.artifacts:
            key = artifact.artifact_id
            if key in proofs:
                unique[key] = artifact
    artifacts = tuple(unique[k] for k in sorted(unique))
    first = eligible[0]
    assess = assess_gap if isinstance(first.claim, GapClaim) else assess_value
    return artifacts, assess(first.game, first.claim, artifacts, budget=budget)


@dataclass(frozen=True, slots=True)
class Question:
    """All observations for one exact claim, with any joint replay kept separate."""

    claim_id: str
    verifier_id: str
    members: tuple[Member, ...]
    status: QuestionStatus
    reason: str
    pooled: ClaimAssessment | None
    pooled_artifacts: tuple[EvidenceArtifact, ...]


def _inconsistent(facts):
    """Contradictions quarantine even agreeing verdicts. Never infer a proof here."""
    lower, upper = {}, {}
    for fact in facts:
        for bound in fact.intervals:
            scope = bound.resource, getattr(bound, "target_resource_id", None)
            if bound.lower is not None:
                lower[scope] = max(lower.get(scope, bound.lower), bound.lower)
            if bound.upper is not None:
                upper[scope] = min(upper.get(scope, bound.upper), bound.upper)
    return any(lower[s] > upper[s] for s in lower.keys() & upper.keys())


def _resolve(key, rows, pool, budget):
    members = tuple(sorted(rows, key=attrgetter("source_id", "member_id")))
    identity = verifier_id(members[0].game)
    if any(verifier_id(m.game) != identity for m in members[1:]):
        raise ValueError(f"Claim {key} has inconsistent verifier identities")
    facts = tuple(m.assessment for m in members if m.completed)
    status, reason, _, _ = _resolution({identity}, facts)
    if any(m.assessment is not None and m.assessment.execution == ExecutionStatus.CONFLICT
           for m in members):
        status, reason = QuestionStatus.CONFLICT, "conflicting_bounds"
    elif status != QuestionStatus.CONFLICT and _inconsistent(facts):
        status, reason = QuestionStatus.CONFLICT, "inconsistent_member_intervals"
    artifacts, pooled = (), None
    if pool and status != QuestionStatus.CONFLICT:
        artifacts, pooled = _pool(members, budget)
        if pooled is not None and pooled.execution == ExecutionStatus.CONFLICT:
            status, reason = QuestionStatus.CONFLICT, "conflicting_pooled_bounds"
        elif pooled is not None and pooled.execution == ExecutionStatus.COMPLETED:
            joined, why, _, _ = _resolution({identity}, (*facts, pooled))
            if joined != status:
                status, reason = joined, "pooled_" + why
    return Question(key, identity, members, status, reason, pooled, artifacts)


@dataclass(frozen=True, slots=True)
class Catalog:
    """A replay snapshot. Search filters select questions without removing origins."""

    sources: tuple[Source, ...]
    questions: tuple[Question, ...]
    budget: VerificationBudget
    pool: bool
    checker_source_sha256: str
    checker_revision: str | None

    def resolve(self, claim_id: str) -> Question:
        """Retrieve an observed question by its complete claim ID."""
        for question in self.questions:
            if question.claim_id == claim_id:
                return question
        raise KeyError(claim_id)

    def search(self, *, claim_id: str | None = None, verifier_id: str | None = None,
               status: QuestionStatus | str | None = None,
               source_id: str | None = None) -> tuple[Question, ...]:
        """Match all supplied filters, in claim-ID order. An origin need not be decisive."""
        if status is not None:
            status = QuestionStatus(status)
        if any(v is not None and not isinstance(v, str) for v in (claim_id, verifier_id, source_id)):
            raise TypeError("Catalog IDs must be strings")
        return tuple(q for q in self.questions if
                     (claim_id is None or claim_id == q.claim_id)
                     and (verifier_id is None or verifier_id == q.verifier_id)
                     and (status is None or status == q.status)
                     and (source_id is None or any(m.source_id == source_id for m in q.members)))

    @property
    def summary(self) -> dict:
        counts = Counter(q.status for q in self.questions)
        return {"sources": len(self.sources), "members": sum(s.member_count for s in self.sources),
                "completed_members": sum(m.completed for q in self.questions for m in q.members),
                "questions": len(self.questions), "pooled_attempts": sum(
                    q.pooled is not None for q in self.questions),
                "statuses": {s.value: counts[s] for s in QuestionStatus}}


def load_catalog(*, bundles: Iterable[BundlePaths] = (), weighted: Iterable[File] | File = (),
                 xor3: Iterable[File] | File = (), budget: VerificationBudget | None = None,
                 max_members: int | None = None, pool: bool = False) -> Catalog:
    """Replay explicit archives and standalone (game, definition, evidence) triples.

    By default only independently completed verdicts decide a question. With
    pool=True, recheck the union of proof artifacts from completed members of
    each shared claim. Failed attempts and numerical hints never supply proofs.
    An exhausted pool budget leaves independent outcomes intact.
    """
    if type(pool) is not bool:
        raise TypeError("pool must be a Boolean")
    budget = VerificationBudget() if budget is None else budget
    if not isinstance(budget, VerificationBudget):
        raise TypeError("Expected VerificationBudget")
    sources, members = read_sources(bundles, weighted, xor3, budget, max_members)
    groups = defaultdict(list)
    for member in members:
        groups[member.claim_id].append(member)
    questions = tuple(_resolve(key, groups[key], pool, budget) for key in sorted(groups))
    checker = runtime_provenance(None)
    return Catalog(sources, questions, budget, pool, checker["source_sha256"], checker["git_revision"])
