"""Replay a portable value or gap definition against a verifier and raw artifacts."""
import argparse
import json
from pathlib import Path

from .claims import VerificationBudget, assessment_to_dict
from .claims.files import load_claim_files
from .core.json_file import read_json


def main(argv=None):
    parser = argparse.ArgumentParser(prog="nonlocalgames claim", description=__doc__)
    parser.add_argument("game", type=Path, help="finite verifier JSON")
    parser.add_argument("definition", type=Path, help="versioned claim definition bound to the verifier")
    parser.add_argument("evidence", type=Path, help="JSON array of raw evidence envelopes")
    parser.add_argument("--budget", type=Path, help="JSON object of verification budget overrides")
    parser.add_argument("--max-file-bytes", type=int, default=8_000_000)
    parser.add_argument("--max-game-entries", type=int, default=1_000_000)
    args = parser.parse_args(argv)
    try:
        budget = VerificationBudget() if args.budget is None else VerificationBudget(
            **read_json(args.budget, max_file_bytes=16_384))
        replay = load_claim_files(args.game, args.definition, args.evidence, budget=budget,
                                  max_file_bytes=args.max_file_bytes,
                                  max_game_entries=args.max_game_entries)
        receipt = assessment_to_dict(replay.assessment)
    except (TypeError, ValueError, OSError) as error:
        parser.error(str(error))
    print(json.dumps(receipt, indent=2, allow_nan=False))
