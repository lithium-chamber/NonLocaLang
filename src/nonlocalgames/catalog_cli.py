"""Search freshly verified finite-game claims across archive formats."""
import argparse
import json
from pathlib import Path

from .claims.types import EvidenceError
from .discovery.catalog import load_catalog
from .discovery.catalog.report import catalog_to_dict
from .discovery.ledger import QuestionStatus
from .discovery_cli import _budget, _nonnegative


def main(argv=None):
    parser = argparse.ArgumentParser(prog="nonlocalgames catalog", description=__doc__)
    parser.add_argument("--bundle", nargs=3, type=Path, action="append", default=[],
                        metavar=("GAME", "DEFINITION", "EVIDENCE"),
                        help="standalone claim files as for the claim command (repeatable)")
    parser.add_argument("--weighted", type=Path, action="append", default=[], metavar="DIRECTORY",
                        help="weighted CHSH run (repeatable)")
    parser.add_argument("--xor3", type=Path, action="append", default=[], metavar="CORPUS",
                        help="complete uniform XOR3 archive (repeatable)")
    parser.add_argument("--budget", type=Path, help="local VerificationBudget JSON")
    parser.add_argument("--max-members", type=_nonnegative, help="cap all recorded members before replay")
    parser.add_argument("--pool", action="store_true",
                        help="jointly recheck raw proofs of identical claims after independent replay")
    parser.add_argument("--include-inputs", action="store_true",
                        help="include game and raw evidence envelopes with each displayed question")
    parser.add_argument("--claim-id")
    parser.add_argument("--verifier-id")
    parser.add_argument("--source-id", help="require an occurrence in this source, keeping all origins")
    parser.add_argument("--status", choices=[s.value for s in QuestionStatus])
    parser.add_argument("--offset", type=_nonnegative, default=0)
    parser.add_argument("--limit", type=_nonnegative, help="page output after replay, zero for summary")
    args = parser.parse_args(argv)
    try:
        catalog = load_catalog(bundles=args.bundle, weighted=args.weighted, xor3=args.xor3,
                               max_members=args.max_members, budget=_budget(args.budget), pool=args.pool)
        report = catalog_to_dict(catalog, include_inputs=args.include_inputs,
                                 claim_id=args.claim_id, verifier_id=args.verifier_id,
                                 source_id=args.source_id, status=args.status,
                                 offset=args.offset, limit=args.limit)
    except EvidenceError as error:
        parser.error(f"{error.issue.code.value}: {error}")
    except (ValueError, TypeError, OSError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2, allow_nan=False))
