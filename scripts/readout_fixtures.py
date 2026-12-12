"""Export three trusted Type 2 readout tasks and print their task IDs by filename."""
import argparse
import json
from pathlib import Path

from nonlocalgames.identifiability.wire import readout_to_dict
from nonlocalgames.protocols.interactive.type2_diagnostics import type2_readout_task


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory for the task files")
    args = parser.parse_args()
    if args.output.exists():
        parser.error(f"output path already exists: {args.output}")
    calibrated = type2_readout_task(1, 0, calibrated=True)
    tasks = {
        "type2-basic.json": readout_to_dict(type2_readout_task(1, 0)),
        "type2-calibrated.json": readout_to_dict(calibrated),
        "type2-settings.json": readout_to_dict(calibrated, sizes=(16,)*6),
    }
    try:
        args.output.mkdir(parents=True)
        for name, task in tasks.items():
            with (args.output / name).open("x", encoding="utf-8") as stream:
                json.dump(task, stream, indent=2, allow_nan=False)
                stream.write("\n")
    except OSError as error:
        parser.error(str(error))
    print(json.dumps({name: task["task_id"] for name, task in tasks.items()}, indent=2))


if __name__ == "__main__":
    main()
