"""Replay quantum constructions and independent classical exclusions on the same tables."""
from fractions import Fraction
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from nonlocalgames.cli import main


_ROOT = Path(__file__).resolve().parents[2]
_ENV = dict(os.environ, PYTHONPATH=str(_ROOT / "src"))


@pytest.fixture(scope="module")
def archive(tmp_path_factory):
    root = tmp_path_factory.mktemp("wiring")
    folder = root / "fixtures"
    command = [sys.executable, _ROOT / "scripts" / "quantum_wiring_fixtures.py", folder]
    ids = json.loads(subprocess.check_output(command, cwd=root, env=_ENV))
    assert set(ids) == {"bell", "flagged", "sharp"}
    repeat = subprocess.run(command, cwd=root, env=_ENV, capture_output=True, text=True)
    assert repeat.returncode == 2 and "output path already exists" in repeat.stderr
    return folder, ids


def _run(capsys, *args):
    main(["wiring", "quantum", *map(str, args)])
    return json.loads(capsys.readouterr().out)


def _reject(capsys, *args):
    with pytest.raises(SystemExit) as error:
        _run(capsys, *args)
    output = capsys.readouterr()
    assert error.value.code == 2 and output.err and not output.out
    return output.err


def test_joint_replay_with_pinned_strategy_ids(archive, capsys):
    root, ids = archive
    errors = {"bell": Fraction(979, 5000), "flagged": Fraction(2, 15),
              "sharp": Fraction(10**11 - 73_398_959_235, 2*10**11)}
    for name, error in errors.items():
        folder = root / name
        files = [folder / "target.json", folder / "strategy.json", "--parity", folder / "parity.json",
                 "--expect-strategy-id", ids[name]["strategy_id"]]
        if name == "bell":
            command = [sys.executable, "-m", "nonlocalgames", "wiring", "quantum", *files]
            record = json.loads(subprocess.check_output(command, cwd=folder, env=_ENV))
        else:
            record = _run(capsys, *files)
        assert record["schema"] == "nonlocalgames.quantum_wiring_replay.v1"
        assert record["target_id"] == record["actual_target_id"] == ids[name]["target_id"]
        assert record["strategy_id"] == ids[name]["strategy_id"]
        assert record["resource"] == "nonlocalgames.independent_tensor_wiring.v1"
        assert record["matches_target"] is True and record["mismatches"] == 0
        assert record["checked_entries"] == 40
        assert record["non_diagonal_origins"] == [0]
        assert record["quantum_compatibility"] == "proved"
        assert record["classical_compatibility"] == "disproved"
        assert record["parity_total_error"] == str(5*error)
        assert record["separation"] == "proved"


def test_each_verdict_requires_its_own_evidence(archive, capsys):
    root, ids = archive
    bell, other = root / "bell", root / "flagged"
    match = _run(capsys, bell / "target.json", bell / "strategy.json")
    assert match["quantum_compatibility"] == "proved" and match["parity_total_error"] is None
    assert match["classical_compatibility"] == match["separation"] == "unknown"
    mismatch = _run(capsys, bell / "target.json", other / "strategy.json",
                    "--parity", bell / "parity.json")
    assert mismatch["matches_target"] is False and mismatch["checked_entries"] == 40
    assert mismatch["target_id"] == ids["bell"]["target_id"]
    assert mismatch["actual_target_id"] == ids["flagged"]["target_id"]
    assert mismatch["mismatches"] == 3*4 + 2*8  # idle-one cells remain zero
    assert mismatch["quantum_compatibility"] == mismatch["separation"] == "unknown"
    assert mismatch["classical_compatibility"] == "disproved"


def test_wrong_proof_or_strategy_pin_returns_no_verdict(archive, capsys, tmp_path):
    root, ids = archive
    bell = root / "bell"
    files = (bell / "target.json", bell / "strategy.json")
    _reject(capsys, *files, "--expect-strategy-id", ids["sharp"]["strategy_id"])
    _reject(capsys, *files, "--parity", root / "sharp" / "parity.json")
    forged = json.loads((bell / "parity.json").read_text(encoding="utf-8"))
    forged["tests"][0]["parity"] ^= 1
    proof = tmp_path / "bad.json"
    for bad in (forged, None):
        proof.write_text(json.dumps(bad), encoding="utf-8")
        _reject(capsys, *files, "--parity", proof)


def test_replay_and_file_limits(archive, capsys, tmp_path):
    root, _ = archive
    bell = root / "bell"
    files = (bell / "target.json", bell / "strategy.json")
    _reject(capsys, *files, "--max-work", 1)
    _reject(capsys, *files, "--max-file-bytes", 2)
    error = _reject(capsys, *files, "--max-file-bytes", sys.maxsize)
    assert "--max-file-bytes limit is too large" in error
    budget = tmp_path / "budget.json"
    budget.write_text('{"max_events":40}', encoding="utf-8")
    assert _run(capsys, *files, "--budget", budget)["matches_target"] is True
    for bad in (None, {"extra": 1}, {"max_events": 39}, {"max_parties": 2},
                {"max_scalar_bits": 1}, {"max_matrix_entries": 1}, {"max_psd_size": False}):
        budget.write_text(json.dumps(bad), encoding="utf-8")
        _reject(capsys, *files, "--budget", budget)


def test_duplicate_json_keys_in_all_input_roles(archive, capsys, tmp_path):
    root, _ = archive
    target = root / "bell" / "target.json"
    strategy = root / "bell" / "strategy.json"
    bad = tmp_path / "duplicate.json"
    bad.write_text(r'{"field":1,"\u0066ield":2}', encoding="utf-8")
    for args in ((bad, strategy), (target, bad), (target, strategy, "--budget", bad),
                 (target, strategy, "--parity", bad)):
        assert "Duplicate JSON key" in _reject(capsys, *args)
