"""Export independent quantum witnesses and classical parity exclusions for three targets."""
import argparse
from fractions import Fraction
import json
from pathlib import Path

from nonlocalgames.protocols.cycle_flagged import fixed_pair_bracket, flagged_cycle_strategy
from nonlocalgames.protocols.cycle_parity import cycle_parity_target
from nonlocalgames.protocols.cycle_quantum import cycle_parity_quantum_strategy
from nonlocalgames.protocols.parity_search import find_wiring_parity
from nonlocalgames.protocols.quantum_wire import quantum_to_dict
from nonlocalgames.protocols.serialization import target_to_dict


def _fixtures():
    yield "bell", Fraction(979, 5000), cycle_parity_quantum_strategy()
    yield "flagged", Fraction(2, 15), flagged_cycle_strategy()
    lower, _ = fixed_pair_bracket()
    yield "sharp", (1-lower)/2, flagged_cycle_strategy(lower)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory for three wiring examples")
    args = parser.parse_args()
    identifiers = {}
    try:
        args.output.mkdir(parents=True)
        for name, error, strategy in _fixtures():
            target = cycle_parity_target(error)
            parity = find_wiring_parity(target)
            if parity.certificate is None or strategy.evaluate() != target:
                raise ValueError(f"Failed to certify the declared {name} target")
            document = quantum_to_dict(strategy)
            files = {"target": target_to_dict(target), "strategy": document,
                     "parity": parity.certificate.to_dict()}
            folder = args.output / name
            folder.mkdir()
            for key, data in files.items():
                with (folder / f"{key}.json").open("x", encoding="utf-8") as stream:
                    json.dump(data, stream, allow_nan=False, indent=2)
                    stream.write("\n")
            identifiers[name] = {"target_id": parity.target_id, "strategy_id": document["strategy_id"]}
    except FileExistsError as error:
        parser.error(f"output path already exists: {error.filename}")
    except (OSError, TypeError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(identifiers, indent=2))


if __name__ == "__main__":
    main()
