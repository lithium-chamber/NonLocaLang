"""Generate, compare, score, calibrate or verify exact five-route reference distributions."""
import argparse
import json
from pathlib import Path

from .core.json_file import read_json
from .protocols.fermion_reference import REFERENCE_STATISTICS, reference_arena, reference_target
from .protocols.five_route_calibration import assess_five_route_calibration
from .protocols.five_route_score import five_route_score
from .protocols.quadratic_wire import target_from_dict, target_to_dict
from .protocols.reference_check import compare_reference
from .protocols.serialization import arena_from_dict
from .protocols.wiring import WiringBudgetExceeded


def _read_json(path, max_file_bytes):
    try:
        return read_json(path, max_file_bytes=max_file_bytes)
    except (OverflowError, MemoryError) as error:
        raise ValueError("The --max-file-bytes limit is too large to read safely") from error


def _reference_target_from_dict(data, *, max_bytes, max_scalar_bits):
    # Reject unrelated arenas before exact probability decoding. The full
    # target codec still checks all branches, including cells the score ignores.
    expected = reference_arena()
    limits = dict(max_bytes=max_bytes, max_parties=expected.scenario.parties,
                  max_routes=len(expected.routes),
                  max_total_entries=len(expected.routes)*expected.scenario.entries)
    mismatch = "This operation requires the reference five routes and question/answer alphabets"
    if not isinstance(data, dict) or "arena" not in data:
        raise ValueError(mismatch)
    try:
        arena = arena_from_dict(data["arena"], **limits)
    except WiringBudgetExceeded as error:
        raise ValueError(mismatch) from error
    if arena != expected:
        raise ValueError(mismatch)
    return target_from_dict(data, max_scalar_bits=max_scalar_bits, **limits)


def _verification_summary(checked):
    record = checked.to_dict()
    conflict = record["conflict"]
    return {
        "schema": "nonlocalgames.five_route_verification.v1",
        "target_id": checked.target_id,
        "statistics": checked.statistics,
        "family": record["family"],
        "verified": True,
        "compatible": checked.compatible,
        "conflict_kind": None if conflict is None else conflict["kind"],
        "by_route": [{"route": list(r.route), "compatible": r.swap_sign_labels is not None}
                     for r in checked.by_route],
        "equal_view_marginal_conflict": checked.equal_view_conflict is not None,
    }


def _run(args):
    if args.command == "target":
        return target_to_dict(reference_target(statistics=args.statistics))
    data = _read_json(args.file, args.max_file_bytes)
    if args.command == "check":
        supplied = target_from_dict(data, max_bytes=args.max_file_bytes)
        return compare_reference(supplied, statistics=args.statistics)
    limits = dict(max_bytes=args.max_file_bytes, max_scalar_bits=args.max_scalar_bits)
    supplied = _reference_target_from_dict(data, **limits)
    if args.command == "score":
        return five_route_score(supplied, max_scalar_bits=args.max_scalar_bits).to_dict()
    if args.command == "calibrate":
        return assess_five_route_calibration(supplied, statistics=args.statistics).to_dict()

    from .protocols.calibration_replay import verify_five_route_calibration
    report = _read_json(args.report, args.max_file_bytes)
    checked = verify_five_route_calibration(supplied, report, statistics=args.statistics, **limits)
    return _verification_summary(checked)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="nonlocalgames fermion-reference", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    target = commands.add_parser("target", help="print the exact family of conditional probabilities")
    check = commands.add_parser(
        "check", help="compare every coefficient against the specified reference",
        description="Compare an exact target. Exit 0 means the comparison ran, not that it matched; "
                    "read matches_reference in the JSON receipt.")
    score = commands.add_parser("score", help="score a target with fixed, unconditioned weights",
                                description="Report an exact linear score and comparisons with two "
                                            "restricted control families, not a general exclusion.")
    calibrate = commands.add_parser(
        "calibrate", help="decide whether one fixed-family calibration matches all five routes",
        description="Fit local sign-label swaps of a named balanced strategy to every target row. "
                    "Exit 0 means the decision ran; read compatible in the report.")
    verify = commands.add_parser(
        "verify-calibration", help="verify a saved calibration report against the original target",
        description="Verify a calibration report for the specified model. Exit 0 means the "
                    "report verified. Read compatible for the decision about a shared calibration.")
    for command in (check, score, calibrate, verify):
        command.add_argument("file", type=Path)
        command.add_argument("--max-file-bytes", type=int, default=8_000_000,
                             help="maximum bytes per input file (default: 8000000)")
    verify.add_argument("report", type=Path, help="JSON report produced by calibrate")
    verify.add_argument("--statistics", choices=REFERENCE_STATISTICS, required=True)
    score.add_argument("--max-scalar-bits", type=int, default=4096,
                       help="bound input, contrast and score coefficient sizes (default: 4096)")
    for command in (calibrate, verify):
        command.add_argument("--max-scalar-bits", type=int, default=4096,
                             help="bound exact target and marginal coefficient sizes (default: 4096)")
    for command in (target, check, calibrate):
        command.add_argument("--statistics", choices=REFERENCE_STATISTICS, default="fermionic")
    args = parser.parse_args(argv)
    try:
        record = _run(args)
    except (OSError, ValueError, TypeError) as error:
        parser.error(str(error))
    print(json.dumps(record, ensure_ascii=True, allow_nan=False,
                     indent=None if args.command == "target" else 2))
