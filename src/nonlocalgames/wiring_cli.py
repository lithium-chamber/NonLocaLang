"""Generate hidden wiring targets and check classical or quantum witnesses."""
import argparse
import json
from pathlib import Path

from .analysis.parity import ParityLimits
from .core.identity import canonical_json
from .core.json_file import read_json
from .core.scalar_wire import scalar_string
from .protocols.classical_wire import classical_from_dict, classical_to_dict
from .protocols.compatibility import RESOURCE, assess_wiring, wiring_assessment_to_dict
from .protocols.cycle_parity import (
    cycle_parity_biased_strategy, cycle_parity_quarter_strategy, cycle_parity_target,
)
from .protocols.examples import bit_exchange_strategy, bit_exchange_target, inconsistent_alice_target
from .protocols.serialization import target_from_dict, target_to_dict
from .protocols.wiring_parity import verify_wiring_parity


def _read(path, size):
    try:
        return read_json(path, max_file_bytes=size)
    except (OverflowError, MemoryError) as error:
        raise ValueError("The --max-file-bytes limit is too large to read safely") from error


def _example(args):
    if args.mark_probability is not None and args.name != "cycle-parity-biased-strategy":
        raise ValueError("--mark-probability applies only to the biased cycle strategy")
    if args.name == "cycle-parity":
        return target_to_dict(cycle_parity_target(0 if args.error is None else args.error))
    if args.error is not None:
        raise ValueError("--error applies only to the cycle-parity target")
    if args.name == "cycle-parity-biased-strategy":
        p = "2/5" if args.mark_probability is None else args.mark_probability
        return classical_to_dict(cycle_parity_biased_strategy(p))
    if args.name == "cycle-parity-quarter-strategy":
        return classical_to_dict(cycle_parity_quarter_strategy())
    if args.name == "bit-exchange-strategy":
        return classical_to_dict(bit_exchange_strategy())
    target = bit_exchange_target() if args.name == "bit-exchange" else inconsistent_alice_target()
    return target_to_dict(target)


def _parity(args):
    size = args.max_file_bytes
    options = {} if args.limits is None else _read(args.limits, size)
    if not isinstance(options, dict):
        raise ValueError("Parity limits must be a JSON object")
    limits = ParityLimits(**options)
    target = target_from_dict(_read(args.target, size), max_bytes=size,
                              max_total_entries=limits.max_cells, max_scalar_bits=limits.max_scalar_bits)
    if args.verify is not None:
        proof = _read(args.verify, size)
        result = verify_wiring_parity(target, proof, limits=limits, max_bytes=size)
    else:
        from .protocols.parity_search import find_wiring_parity
        result = find_wiring_parity(target, limits=limits)
    proof = None if result.certificate is None else result.certificate.to_dict()
    if args.proof:
        if proof is None:
            raise ValueError("No parity obstruction found. Compatibility remains unknown.")
        return proof
    total = result.total_error
    return {"schema": "nonlocalgames.wiring_parity_result.v1", "target_id": result.target_id,
            "resource": RESOURCE, "truth": result.truth, "errors": list(map(scalar_string, result.errors)),
            "total_error": None if total is None else scalar_string(total), "certificate": proof}


def _quantum(args):
    from .protocols.quantum_wire import verify_quantum_wiring
    from .quantum.exact import ExactBudget
    size = args.max_file_bytes
    options = {} if args.budget is None else _read(args.budget, size)
    if not isinstance(options, dict):
        raise ValueError("Exact budget must be a JSON object")
    budget = ExactBudget(**options)
    target = target_from_dict(_read(args.target, size), max_bytes=size,
                              max_scalar_bits=budget.max_scalar_bits,
                              max_total_entries=budget.max_events, max_parties=budget.max_parties)
    parity = None
    if args.parity is not None:
        parity = _read(args.parity, size)
        if not isinstance(parity, dict):
            raise ValueError("Expected a raw wiring parity certificate object")
    return verify_quantum_wiring(target, _read(args.strategy, size), parity=parity,
                                 budget=budget, max_bytes=size, max_work=args.max_work,
                                 expected_strategy_id=args.expect_strategy_id)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="nonlocalgames wiring", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    example = commands.add_parser("example", help="print a portable example target or strategy")
    example.add_argument("name", choices=("bit-exchange", "bit-exchange-strategy", "inconsistent-alice",
                                          "cycle-parity", "cycle-parity-quarter-strategy",
                                          "cycle-parity-biased-strategy"))
    example.add_argument("--mark-probability", help="clockwise probability for the biased strategy (default 2/5)")
    example.add_argument("--error", help="exact wrong-parity probability for cycle-parity (default 0)")
    check = commands.add_parser("check", help="assess joint compatibility across all routes")
    check.add_argument("target", type=Path)
    check.add_argument("--strategy", type=Path, help="joint preparations and shared local responses")
    check.add_argument("--max-file-bytes", type=int, default=8_000_000)
    check.add_argument("--max-work", type=int, default=10_000_000)
    quantum = commands.add_parser(
        "quantum", help="replay an independent tensor wiring strategy",
        description="Compare a supplied quantum strategy with every target entry. Include "
                    "a classical parity obstruction to check a separation on the same target.")
    quantum.add_argument("target", type=Path, help="rational wiring target JSON")
    quantum.add_argument("strategy", type=Path, help="exact quantum wiring strategy JSON")
    quantum.add_argument("--parity", type=Path, metavar="PROOF", help="raw wiring parity certificate")
    quantum.add_argument("--expect-strategy-id", help="require this exact strategy ID")
    quantum.add_argument("--budget", type=Path, help="JSON file of ExactBudget overrides")
    quantum.add_argument("--max-work", type=int, default=10_000_000,
                         help="bound cycle contraction work (default: 10000000)")
    quantum.add_argument("--max-file-bytes", type=int, default=8_000_000,
                         help="maximum bytes per input file (default: 8000000)")
    boundary = commands.add_parser(
        "cycle-boundary", help="check the independent-source obstruction at five equal errors of 1/5")
    boundary.add_argument("target", type=Path)
    boundary.add_argument("--robust", action="store_true",
                          help="use the quantitative bound on the worst of five possibly unequal errors")
    boundary.add_argument("--max-file-bytes", type=int, default=8_000_000)
    parity = commands.add_parser(
        "parity", help="search for or verify a binary wiring parity obstruction",
        description="A verified contradiction disproves joint classical compatibility. "
                    "Absence of a contradiction leaves compatibility unknown.")
    parity.add_argument("target", type=Path)
    mode = parity.add_mutually_exclusive_group()
    mode.add_argument("--proof", action="store_true", help="emit only the raw proof if one is found")
    mode.add_argument("--verify", type=Path, metavar="PROOF", help="check a raw proof without searching")
    parity.add_argument("--max-file-bytes", type=int, default=8_000_000,
                        help="maximum bytes per input file and encoded proof")
    parity.add_argument("--limits", type=Path, help="JSON object of ParityLimits overrides")
    args = parser.parse_args(argv)
    try:
        if args.command == "example":
            record = _example(args)
        elif args.command == "quantum":
            record = _quantum(args)
        elif args.command == "parity":
            record = _parity(args)
            if args.proof:
                print(canonical_json(record, max_bytes=args.max_file_bytes), end="")
                return
        else:
            target = target_from_dict(_read(args.target, args.max_file_bytes),
                                      max_bytes=args.max_file_bytes)
            if args.command == "cycle-boundary" and args.robust:
                from .protocols.cycle_robust import check_cycle_radius
                record = check_cycle_radius(target)
            elif args.command == "cycle-boundary":
                from .protocols.cycle_boundary import check_cycle_boundary
                record = check_cycle_boundary(target)
            else:
                strategy = None
                if args.strategy is not None:
                    data = _read(args.strategy, args.max_file_bytes)
                    strategy = classical_from_dict(target.arena, data)
                record = wiring_assessment_to_dict(
                    assess_wiring(target, strategy=strategy, max_work=args.max_work))
    except (ValueError, TypeError, OSError) as error:
        parser.error(str(error))
    print(json.dumps(record, indent=2, allow_nan=False))
