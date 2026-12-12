"""Portable, task-bound readout queries and raw proofs for fresh verification."""
from hashlib import sha256

from ..core.identity import canonical_json
from ..core.numeric_data import positive_budget
from ..quantum.exact import ExactBudgetExceeded
from ..quantum.exact.budgets import bounded_dimension, coerce_budget
from ..quantum.exact.serialization import matrix_from_dict, matrix_to_dict
from ._proof import ProofCodec, bounded, fields
from .model import ReadoutResult, ReadoutTask
from .settings import SettingsResult, _Settings, _settings_id
from .verify import _admit, _check, _fingerprint

QUERY_SCHEMA = "nonlocalgames.readout_query.v1"
PROOF_SCHEMA = "nonlocalgames.readout_proof.v1"


def _task_id(task, sizes, b, max_settings):
    if sizes is not None:
        return _Settings(task, sizes, b, max_settings).task_id
    _admit(task, b)
    return _fingerprint(task, b)


def readout_to_dict(task, *, sizes=None, budget=None, max_settings=32, max_bytes=8_000_000):
    """Validate and encode a readout question. Supply sizes for least-setting queries."""
    b = coerce_budget(budget)
    identifier = _task_id(task, sizes, b, positive_budget(max_settings, "max_settings"))
    data = {"schema": QUERY_SCHEMA, "task_id": identifier,
            "target": matrix_to_dict(task.target, budget=b),
            "effects": [matrix_to_dict(e, budget=b) for e in task.effects],
            "setting_sizes": None if sizes is None else list(sizes)}
    canonical_json(data, max_bytes=max_bytes)
    return data


def _decode_query(data, *, budget, max_settings, max_bytes, expected_id):
    """Validate wire data and identity. Call a physical checker before using the task."""
    b = coerce_budget(budget)
    cap = positive_budget(max_settings, "max_settings")
    canonical_json(data, max_bytes=max_bytes)
    fields(data, "schema", "task_id", "target", "effects", "setting_sizes")
    if data["schema"] != QUERY_SCHEMA:
        raise ValueError("Unknown readout query schema")
    if expected_id is not None and data["task_id"] != expected_id:
        raise ValueError("Readout query differs from the expected task ID")
    effects = bounded(data["effects"], b.max_events, "effects")
    sizes = data["setting_sizes"]
    if sizes is not None:
        sizes = tuple(bounded(sizes, cap, "settings"))
        if any(type(n) is not int or n < 1 for n in sizes) or sum(sizes) != len(effects):
            raise ValueError("Invalid readout setting sizes")
    target = data["target"]
    fields(target, "real", "imag")
    if type(target["real"]) is not list:
        raise ValueError("Expected a readout target matrix")
    d = bounded_dimension(len(target["real"]), b)
    if 2*d > b.max_psd_size:
        raise ExactBudgetExceeded("Readout realification exceeds max_psd_size")
    if (len(effects)+1)*d*d > b.max_matrix_entries:
        raise ExactBudgetExceeded("Readout exceeds max_matrix_entries")
    task = ReadoutTask(matrix_from_dict(target, d, budget=b),
                       tuple(matrix_from_dict(e, d, budget=b) for e in effects))
    identifier = _fingerprint(task, b)
    if sizes is not None:
        identifier = _settings_id(identifier, sizes)
    if data["task_id"] != identifier:
        raise ValueError("Readout task ID differs from the decoded task")
    return task, sizes


def readout_from_dict(data, *, budget=None, max_settings=32, max_bytes=8_000_000, expected_id=None):
    """Check the full task and optional grouping, returning (ReadoutTask, sizes or None)."""
    task, sizes = _decode_query(data, budget=budget, max_settings=max_settings,
                                max_bytes=max_bytes, expected_id=expected_id)
    if sizes is None:
        _admit(task, coerce_budget(budget))
    else:
        _Settings(task, sizes, budget, max_settings)
    return task, sizes


def _proof_id(task_id, certificate):
    body = canonical_json({"task_id": task_id, "certificate": certificate})
    return PROOF_SCHEMA + ":" + sha256(body.encode()).hexdigest()


def proof_to_dict(result, *, budget=None, max_settings=32, max_bytes=8_000_000):
    """Serialize raw witnesses, omitting computed verdicts and diagnostics."""
    if not isinstance(result, (ReadoutResult, SettingsResult)):
        raise TypeError("Expected a readout or settings result")
    codec = ProofCodec(coerce_budget(budget), max_settings)
    raw = codec.encode(result.certificate)
    data = {"schema": PROOF_SCHEMA, "task_id": result.task_id, "certificate": raw,
            "certificate_id": _proof_id(result.task_id, raw)}
    canonical_json(data, max_bytes=max_bytes)
    return data


def verify_readout_proof(task, data, *, sizes=None, budget=None, max_settings=32,
                         max_bytes=8_000_000) -> ReadoutResult | SettingsResult:
    """Independently recheck the supplied proof on the requested task without elimination."""
    b = coerce_budget(budget)
    codec = ProofCodec(b, max_settings)
    canonical_json(data, max_bytes=max_bytes)
    fields(data, "schema", "task_id", "certificate_id", "certificate")
    if data["schema"] != PROOF_SCHEMA or data["certificate_id"] != _proof_id(
            data["task_id"], data["certificate"]):
        raise ValueError("Readout proof schema or certificate ID mismatch")
    if sizes is None:
        unit = _admit(task, b)
        identifier = _fingerprint(task, b)
    else:
        settings = _Settings(task, sizes, b, max_settings)
        identifier = settings.task_id
    if data["task_id"] != identifier:
        raise ValueError("Readout proof belongs to a different task")
    certificate = codec.decode(data["certificate"], task.target.dimension)
    if sizes is not None:
        return settings.verify(certificate)
    return _check(task, certificate, unit, b)
