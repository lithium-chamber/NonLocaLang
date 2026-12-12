"""Decide trusted observable recovery or check a supplied certificate."""
import argparse
import json
from pathlib import Path

from .core.identity import canonical_json
from .core.json_file import read_json
from .core.scalar_wire import scalar_string
from .identifiability import (
    LeastSettings, NoLeastSettings, ReadoutResult, decide_identifiability, decide_least_settings,
)
from .identifiability.wire import _decode_query, proof_to_dict, verify_readout_proof
from .quantum.exact import ExactBudget


def _read(path, limit):
    try:
        return read_json(path, max_file_bytes=limit)
    except (OverflowError, MemoryError) as error:
        raise ValueError("The --max-file-bytes limit is too large to read safely") from error


def _summary(result, sizes, proof):
    record = {"schema": "nonlocalgames.readout_result.v1", "task_id": result.task_id,
              "certificate_id": proof["certificate_id"], "kind": proof["certificate"]["kind"]}
    if isinstance(result, ReadoutResult):
        record["status"] = "identifiable" if result.identifiable else "ambiguous"
        if result.target_values is not None:
            record["target_values"] = list(map(scalar_string, result.target_values))
    else:
        record["status"] = result.status
        certificate = result.certificate
        if isinstance(certificate, (LeastSettings, NoLeastSettings)):
            record["selected"] = list(certificate.selected)
        if isinstance(certificate, NoLeastSettings):
            record["omitted"] = certificate.omitted
            record["alternative"] = [i for i in range(len(sizes)) if i != certificate.omitted]
    return record


def _run(args):
    limit = args.max_file_bytes
    budget = ExactBudget() if args.budget is None else ExactBudget(**_read(args.budget, limit))
    limits = dict(budget=budget, max_bytes=limit, max_settings=args.max_settings)
    # Every branch below admits the full physical task exactly once.
    task, sizes = _decode_query(_read(args.task, limit), expected_id=args.expect_task_id, **limits)
    if args.command == "verify":
        result = verify_readout_proof(task, _read(args.proof, limit), sizes=sizes, **limits)
    elif sizes is None:
        result = decide_identifiability(task, budget=budget, max_updates=args.max_updates)
    else:
        result = decide_least_settings(task, sizes, budget=budget, max_updates=args.max_updates,
                                       max_settings=args.max_settings)
    proof = proof_to_dict(result, **limits)
    if args.command == "decide" and args.emit_proof:
        # Keep a redirected proof within the byte budget of its own verifier.
        return canonical_json(proof, max_bytes=limit)
    return json.dumps(_summary(result, sizes, proof), indent=2, allow_nan=False)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="nonlocalgames readout", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    decide = commands.add_parser("decide", help="find and check a proof for the given readouts")
    verify = commands.add_parser("verify", help="check a proof without elimination or subset search")
    for command in (decide, verify):
        command.add_argument("task", type=Path, help="trusted readout task JSON")
        command.add_argument("--expect-task-id", help="require this readout task ID")
        command.add_argument("--budget", type=Path, help="JSON file of ExactBudget overrides")
        command.add_argument("--max-settings", type=int, default=32)
        command.add_argument("--max-file-bytes", type=int, default=8_000_000,
                             help="maximum bytes per input file and encoded proof")
    decide.add_argument("--proof", dest="emit_proof", action="store_true",
                        help="write only the replayable JSON proof to standard output")
    decide.add_argument("--max-updates", type=int, default=2_000_000,
                        help="total elimination update budget")
    verify.add_argument("proof", type=Path, help="proof from readout decide --proof")
    args = parser.parse_args(argv)
    try:
        output = _run(args)
    except (OSError, TypeError, ValueError) as error:
        parser.error(str(error))
    print(output, end="" if args.command == "decide" and args.emit_proof else "\n")
