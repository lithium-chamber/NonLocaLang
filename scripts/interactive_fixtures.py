"""Export four exact interactive experiments and print their experiment IDs by filename."""
import argparse
import json
from pathlib import Path

from nonlocalgames.protocols.interactive import TwoProverProgram, TwoRoundProgram
from nonlocalgames.protocols.interactive.examples import split_bell_label, two_prover_bit_relay
from nonlocalgames.protocols.interactive.split_bell_hints import phase_bit_hint, split_bell_hint_program
from nonlocalgames.protocols.interactive.wire import program_to_dict


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory for the experiment files")
    args = parser.parse_args()
    programs = {
        "split-bell-retain.json": TwoRoundProgram.from_tables(*split_bell_label("retain")),
        "split-bell-dephase.json": TwoRoundProgram.from_tables(*split_bell_label("dephase")),
        "bit-relay.json": TwoProverProgram.from_tables(*two_prover_bit_relay(forward_answer=True)),
        "phase-bit-hint.json": split_bell_hint_program(phase_bit_hint()),
    }
    documents = {name: program_to_dict(program) for name, program in programs.items()}
    try:
        args.output.mkdir(parents=True)
        for name, data in documents.items():
            with (args.output / name).open("x", encoding="utf-8") as stream:
                json.dump(data, stream, indent=2, allow_nan=False)
                stream.write("\n")
    except FileExistsError as error:
        parser.error(f"output path already exists: {error.filename}")
    except OSError as error:
        parser.error(str(error))
    print(json.dumps({name: data["experiment_id"] for name, data in documents.items()}, indent=2))


if __name__ == "__main__":
    main()
