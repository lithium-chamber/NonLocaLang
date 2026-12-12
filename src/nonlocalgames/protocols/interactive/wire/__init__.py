"""Versioned, data-only interchange for verified fixed-schedule strategies."""
from dataclasses import asdict, dataclass
from hashlib import sha256

from ....core.identity import canonical_json
from ....core.scalar_wire import scalar_string
from ..events import TwoRoundProgram
from ..model import ReplayLimits, ReplayResult, TwoProverResult
from ..replay import replay
from ..two_prover import replay_two_prover
from ..two_prover_events import TwoProverProgram
from ._tables import decode_tables, encode_tables, fields

SCHEMA = "nonlocalgames.interactive_experiment.v1"
Program = TwoRoundProgram | TwoProverProgram


def _digest(kind, data):
    return f"nonlocalgames.interactive_{kind}.v1:" + sha256(canonical_json(data).encode()).hexdigest()


def _identities(interface, verifier, strategy):
    fields(interface, "schedule", "dimensions", "question_rule")
    schedule, dims = interface["schedule"], interface["dimensions"]
    if schedule == "two_round":
        fields(dims, "reference", "first", "second")
    elif schedule == "two_prover":
        fields(dims, "reference", "alice", "bob")
    else:
        raise ValueError("Unknown interactive schedule")
    rule = interface["question_rule"]
    if rule != "after_answer" and not (schedule == "two_prover" and rule == "case_only"):
        raise ValueError("Unknown question rule for the requested schedule")
    interface_id = _digest("interface", interface)
    protocol_id = _digest("protocol", {"interface_id": interface_id, "verifier": verifier})
    # The local tables cannot access R or the verifier's question-selection rule.
    local = {k: v for k, v in dims.items() if k != "reference"}
    strategy_id = _digest("strategy", {"schedule": schedule, "dimensions": local, "strategy": strategy})
    parts = {"interface_id": interface_id, "protocol_id": protocol_id, "strategy_id": strategy_id}
    return {**parts, "experiment_id": _digest("experiment", parts)}


def _run(program, limits):
    if type(program) is TwoRoundProgram:
        return replay(program, limits=limits)
    if type(program) is TwoProverProgram:
        return replay_two_prover(program, limits=limits)
    raise TypeError("Expected TwoRoundProgram or TwoProverProgram")


def program_to_dict(program: Program, *, limits=ReplayLimits(), max_bytes=8_000_000) -> dict:
    """Replay a typed program, then encode checked tables under canonical register roles."""
    _run(program, limits)
    interface, verifier, strategy = encode_tables(program, limits)
    data = {"schema": SCHEMA, "interface": interface, "verifier": verifier, "strategy": strategy,
            **_identities(interface, verifier, strategy)}
    canonical_json(data, max_bytes=max_bytes)
    return data


@dataclass(frozen=True, slots=True)
class VerifiedReplay:
    """An exact point score and the reconstructed program used to obtain it."""

    program: Program
    result: ReplayResult | TwoProverResult
    interface_id: str
    protocol_id: str
    strategy_id: str
    experiment_id: str
    schedule: str
    question_rule: str

    def to_dict(self, *, include_transcripts=False):
        if type(include_transcripts) is not bool:
            raise TypeError("include_transcripts must be a Boolean")
        result = {
            "schema": "nonlocalgames.interactive_result.v1", "guarantee": "exact_strategy_score",
            "interface_id": self.interface_id, "protocol_id": self.protocol_id,
            "strategy_id": self.strategy_id, "experiment_id": self.experiment_id,
            "schedule": self.schedule, "question_rule": self.question_rule,
            "acceptance_probability": scalar_string(self.result.acceptance_probability),
            "leaf_count": len(self.result.transcripts),
        }
        if include_transcripts:
            result["transcripts"] = [
                {**asdict(t), "probability": scalar_string(t.probability),
                 "accepted_mass": scalar_string(t.accepted_mass)} for t in self.result.transcripts]
        return result


def replay_document(data, *, limits=ReplayLimits(), max_bytes=8_000_000,
                    expected_id=None, expected_protocol_id=None) -> VerifiedReplay:
    """Check content bindings and independently replay every leaf of the raw experiment.

    Pin the complete experiment with expected_id, or allow other strategies
    for the same trusted verifier with expected_protocol_id.
    Self-consistent hashes never replace the typed lowering or exact physics checks.
    """
    if not isinstance(limits, ReplayLimits):
        raise TypeError("Expected ReplayLimits")
    canonical_json(data, max_bytes=max_bytes)
    fields(data, "schema", "interface", "verifier", "strategy", "interface_id", "protocol_id",
           "strategy_id", "experiment_id")
    if data["schema"] != SCHEMA:
        raise ValueError("Unknown interactive experiment schema")
    interface, verifier, strategy = data["interface"], data["verifier"], data["strategy"]
    ids = _identities(interface, verifier, strategy)
    for name, value in ids.items():
        if data[name] != value:
            raise ValueError(f"Interactive {name} differs from its content")
    if expected_id is not None and ids["experiment_id"] != expected_id:
        raise ValueError("Interactive experiment differs from the expected ID")
    if expected_protocol_id is not None and ids["protocol_id"] != expected_protocol_id:
        raise ValueError("Interactive protocol differs from the expected protocol ID")
    program = decode_tables(interface, verifier, strategy, limits)
    result = _run(program, limits)
    return VerifiedReplay(program, result, **ids, schedule=interface["schedule"],
                          question_rule=interface["question_rule"])


__all__ = ["SCHEMA", "VerifiedReplay", "program_to_dict", "replay_document"]
