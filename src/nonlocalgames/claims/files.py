"""Read and replay a standalone verifier, claim definition and raw evidence array."""
from dataclasses import dataclass
from os import PathLike

from ..core.game import Game
from ..core.identity import JSONBudgetExceeded
from ..core.json_file import read_json
from ..core.serialization import from_dict as game_from_dict
from .artifacts import EvidenceArtifact, evidence_from_dict
from .inference import assess_gap, assess_value
from .serialization import claim_from_dict
from .types import (ClaimAssessment, EvidenceError, ExecutionStatus, GapClaim, ValueClaim,
                    VerificationBudget)


@dataclass(frozen=True, slots=True)
class ClaimFileReplay:
    """The decoded inputs and the checker outcome for one standalone claim."""

    game: Game
    claim: ValueClaim | GapClaim
    artifacts: tuple[EvidenceArtifact, ...]
    assessment: ClaimAssessment


def load_claim_files(
    game_path: str | PathLike[str],
    definition_path: str | PathLike[str],
    evidence_path: str | PathLike[str],
    *,
    budget: VerificationBudget | None = None,
    max_file_bytes: int = 8_000_000,
    max_game_entries: int = 1_000_000,
) -> ClaimFileReplay:
    """Check all three files and reassess their raw evidence under the caller's limits.

    File and decoding errors propagate. A decoded bundle can still fail proof
    verification. Inspect assessment.execution before using its verdict.
    """
    if budget is None:
        budget = VerificationBudget()
    if not isinstance(budget, VerificationBudget):
        raise TypeError("Expected VerificationBudget")
    limits = {"max_scalar_bits": budget.max_wire_scalar_bits,
              "max_scalar_chars": budget.max_wire_scalar_chars}
    game = game_from_dict(read_json(game_path, max_file_bytes=max_file_bytes),
                          max_entries=max_game_entries, **limits)
    claim = claim_from_dict(game, read_json(definition_path, max_file_bytes=max_file_bytes),
                            max_bytes=max_file_bytes, **limits)
    raw = read_json(evidence_path, max_file_bytes=max_file_bytes)
    if not isinstance(raw, list):
        raise ValueError("Provide an evidence array within max_artifacts")
    if len(raw) > budget.max_artifacts:
        raise EvidenceError(ExecutionStatus.BUDGET_EXCEEDED, "Evidence array exceeds max_artifacts")
    try:
        artifacts = tuple(evidence_from_dict(item, max_bytes=budget.max_artifact_bytes) for item in raw)
    except JSONBudgetExceeded as error:
        raise EvidenceError(ExecutionStatus.BUDGET_EXCEEDED, str(error)) from error
    assess = assess_gap if isinstance(claim, GapClaim) else assess_value
    return ClaimFileReplay(game, claim, artifacts, assess(game, claim, artifacts, budget=budget))
