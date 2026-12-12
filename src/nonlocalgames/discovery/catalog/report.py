"""Path-independent catalog reports with optional raw inputs for fresh replay."""
from dataclasses import asdict

from ...claims import assessment_to_dict, claim_to_dict, evidence_to_dict
from ...core.serialization import to_dict as game_to_dict
from ..ledger import _occurrence_dict, run_to_dict
from .query import Catalog, Question


def _source(s):
    result = {"source_id": s.source_id, "kind": s.kind, "member_count": s.member_count}
    if s.run is not None:
        result["run"] = run_to_dict(s.run)
    if s.orbit_sizes:
        result["orbit_sizes"] = dict(s.orbit_sizes)
    return result


def question_to_dict(q: Question, *, include_inputs=False) -> dict:
    """Retain the ordered artifact references of each replay, including failed attempts."""
    reference = q.members[0]
    result = {"claim_id": q.claim_id, "verifier_id": q.verifier_id,
              "definition": claim_to_dict(reference.game, reference.claim),
              "status": q.status.value, "reason": q.reason, "members": [], "pooled": None}
    if include_inputs:
        result["game"] = game_to_dict(reference.game)
        result["artifacts"] = {}
    for member in q.members:
        ids = [a.artifact_id for a in member.artifacts]
        if include_inputs:
            for key, artifact in zip(ids, member.artifacts, strict=True):
                result["artifacts"][key] = evidence_to_dict(
                    artifact, max_bytes=member.budget.max_artifact_bytes)
        row = {"source_id": member.source_id, "member_id": member.member_id,
               "artifact_ids": ids, "budget": asdict(member.budget),
               "assessment": None if member.assessment is None else assessment_to_dict(member.assessment)}
        if member.weighted is not None:
            row["weighted"] = _occurrence_dict(member.weighted)
        if member.transport is not None:
            row["transport"] = asdict(member.transport)
        result["members"].append(row)
    if q.pooled is not None:
        result["pooled"] = {"artifact_ids": [a.artifact_id for a in q.pooled_artifacts],
                            "assessment": assessment_to_dict(q.pooled)}
    return result


def catalog_to_dict(catalog: Catalog, *, include_inputs=False, offset=0, limit=None,
                    **filters) -> dict:
    """Select whole questions from a completed snapshot. Counts describe the full input."""
    if type(offset) is not int or offset < 0 or (limit is not None and (type(limit) is not int or limit < 0)):
        raise ValueError("offset and limit must be nonnegative integers")
    if type(include_inputs) is not bool:
        raise TypeError("include_inputs must be a Boolean")
    selected = catalog.search(**filters)
    stop = None if limit is None else offset + limit
    return {
        "schema": "nonlocalgames.claim_catalog.v1", "pool": catalog.pool,
        "checker": {"source_sha256": catalog.checker_source_sha256,
                    "git_revision": catalog.checker_revision},
        "budget": asdict(catalog.budget), "include_inputs": include_inputs,
        "sources": [_source(s) for s in catalog.sources], "summary": catalog.summary,
        "filters": {k: v for k, v in filters.items() if v is not None},
        "matched_questions": len(selected), "offset": offset, "limit": limit,
        "questions": [question_to_dict(q, include_inputs=include_inputs) for q in selected[offset:stop]],
    }
