"""Import finite Bell claims through each archive's own replay and coverage rules."""
from dataclasses import dataclass
from hashlib import sha256
from os import PathLike
from typing import Literal

from ...claims import (ClaimAssessment, EvidenceArtifact, GapClaim, ValueClaim,
                       VerificationBudget)
from ...claims.files import load_claim_files
from ...claims.types import EvidenceError, ExecutionStatus
from ...core.game import Game
from ...core.identity import canonical_json
from ..ledger import Occurrence, RunArchive, load_weighted_members
from ..xor3_corpus import load_xor3_corpus

File = str | PathLike[str]
BundlePaths = tuple[File, File, File]


@dataclass(frozen=True, slots=True)
class Source:
    """One archive or standalone bundle, identified independently of its path."""

    source_id: str
    kind: Literal["bundle", "weighted_chsh", "xor3"]
    member_count: int
    run: RunArchive | None = None
    orbit_sizes: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True, slots=True)
class Transport:
    """Position in the corpus and representative IDs in target artifact order."""

    mask: int
    representative: int
    orbit_id: str
    source_evidence_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Member:
    """Inputs and fresh assessment. A failed weighted generation has no assessment."""

    source_id: str
    member_id: str
    game: Game
    claim: ValueClaim | GapClaim
    artifacts: tuple[EvidenceArtifact, ...]
    assessment: ClaimAssessment | None
    budget: VerificationBudget
    weighted: Occurrence | None = None
    transport: Transport | None = None

    @property
    def claim_id(self) -> str:
        if self.assessment is not None:
            return self.assessment.claim_id
        return self.weighted.claim_id

    @property
    def completed(self) -> bool:
        return self.assessment is not None and self.assessment.execution == ExecutionStatus.COMPLETED


def _bundle(paths, budget):
    if not isinstance(paths, (tuple, list)) or len(paths) != 3:
        raise ValueError("A bundle requires paths for a game, definition and evidence array")
    replay = load_claim_files(*paths, budget=budget)
    identity = {"claim_id": replay.assessment.claim_id,
                "artifacts": sorted({a.artifact_id for a in replay.artifacts})}
    key = "nonlocalgames.claim_bundle.v1:" + sha256(canonical_json(identity).encode()).hexdigest()
    return Member(key, key, replay.game, replay.claim, replay.artifacts, replay.assessment, budget)


def _paths(paths):
    if isinstance(paths, (str, PathLike)):
        return (paths,)
    return tuple(paths)


def read_sources(bundles, weighted, xor3, budget, max_members):
    """Preflight the whole member count before opening the first evidence file."""
    if max_members is not None and (type(max_members) is not int or max_members < 0):
        raise ValueError("max_members must be a nonnegative integer")
    bundles, weighted, xor3 = tuple(bundles), _paths(weighted), _paths(xor3)
    if not (bundles or weighted or xor3):
        raise ValueError("Supply at least one bundle, weighted CHSH run or XOR3 corpus")
    remaining = None
    if max_members is not None:
        remaining = max_members - len(bundles) - 512 * len(xor3)
        if remaining < 0:
            raise EvidenceError(ExecutionStatus.BUDGET_EXCEEDED,
                                "Standalone and XOR3 members exceed max_members")

    sources, members = {}, []

    def register(source):
        if source.source_id in sources:
            raise ValueError(f"Duplicate catalog source {source.source_id}")
        sources[source.source_id] = source

    if weighted:
        runs, rows = load_weighted_members(weighted, budget=budget, max_members=remaining)
        for run in runs:
            register(Source(run.run_id, "weighted_chsh", run.member_count, run=run))
        for row in rows:
            origin = row.occurrence
            members.append(Member(origin.run_id, origin.member_id, row.game, row.claim,
                                  row.artifacts, row.assessment, row.budget, weighted=origin))
    for paths in bundles:
        item = _bundle(paths, budget)
        register(Source(item.source_id, "bundle", 1))
        members.append(item)
    for path in xor3:
        corpus = load_xor3_corpus(path, budget=budget)
        register(Source(corpus.archive_id, "xor3", len(corpus.members),
                        orbit_sizes=tuple(sorted(corpus.summary["orbit_sizes"].items()))))
        for row in corpus.members:
            transport = Transport(row.mask, row.representative, row.orbit_id, row.source_evidence_ids)
            members.append(Member(corpus.archive_id, row.member_id, row.game, row.claim,
                                  row.artifacts, row.assessment, budget, transport=transport))
    return tuple(sources[key] for key in sorted(sources)), members
