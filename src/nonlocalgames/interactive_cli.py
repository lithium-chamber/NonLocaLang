"""Replay a supplied strategy against a trusted interactive verifier."""
import argparse
from dataclasses import replace
import json
from pathlib import Path

from .core.json_file import read_json
from .protocols.interactive import ReplayLimits
from .protocols.interactive.wire import replay_document


def _read(path, max_file_bytes):
    try:
        return read_json(path, max_file_bytes=max_file_bytes)
    except (OverflowError, MemoryError) as error:
        raise ValueError("The --max-file-bytes limit is too large to read safely") from error


def _limits(data):
    if not isinstance(data, dict):
        raise ValueError("Replay limits must be a JSON object")
    if "exact" in data:
        if not isinstance(data["exact"], dict):
            raise ValueError("The exact replay limits must be a JSON object")
        # Replay has a tighter event budget than a standalone ExactBudget.
        data = {**data, "exact": replace(ReplayLimits().exact, **data["exact"])}
    return ReplayLimits(**data)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="nonlocalgames interactive", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    replay = commands.add_parser("replay", help="compute the exact score of one supplied strategy")
    replay.add_argument("file", type=Path, help="interactive experiment JSON")
    replay.add_argument("--expect-id", help="require this experiment ID before replay")
    replay.add_argument("--expect-protocol-id", help="pin the verifier and visibility while varying the strategy")
    replay.add_argument("--transcripts", action="store_true",
                        help="include all verifier-side leaves, including zero-probability leaves")
    replay.add_argument("--limits", type=Path, help="JSON overrides for ReplayLimits and nested exact limits")
    replay.add_argument("--max-file-bytes", type=int, default=8_000_000,
                        help="maximum bytes per input file (default: 8000000)")
    args = parser.parse_args(argv)
    try:
        limits = (ReplayLimits() if args.limits is None
                  else _limits(_read(args.limits, args.max_file_bytes)))
        data = _read(args.file, args.max_file_bytes)
        result = replay_document(data, expected_id=args.expect_id, limits=limits,
                                 expected_protocol_id=args.expect_protocol_id,
                                 max_bytes=args.max_file_bytes)
        output = result.to_dict(include_transcripts=args.transcripts)
    except (TypeError, ValueError, OSError) as error:
        parser.error(str(error))
    print(json.dumps(output, indent=2, allow_nan=False))
