"""Raw XOR obstruction replay stays separate from joint strategy assessment."""
import json
import sys

import pytest

from nonlocalgames.cli import main
from nonlocalgames.protocols import parity_search, target_from_dict, target_id
from nonlocalgames.protocols.compatibility import RESOURCE


def _run(capsys, *args):
    main(["wiring", *map(str, args)])
    return capsys.readouterr().out


def _reject(capsys, *args):
    with pytest.raises(SystemExit) as error:
        _run(capsys, *args)
    captured = capsys.readouterr()
    assert error.value.code == 2 and captured.err and not captured.out
    return captured.err


def _example(path, capsys, *args):
    path.write_text(_run(capsys, "example", *args), encoding="utf-8")
    return path


@pytest.mark.parametrize("options,total", [((), "0"), (("--error", "1/9"), "5/9")])
def test_exact_obstruction_and_raw_replay_without_search(tmp_path, capsys, monkeypatch, options, total):
    path = _example(tmp_path / "target.json", capsys, "cycle-parity", *options)
    identifier = target_id(target_from_dict(json.loads(path.read_bytes())))
    assert json.loads(_run(capsys, "check", path))["truth"] == "unknown"
    report = json.loads(_run(capsys, "parity", path))
    proof = tmp_path / "proof.json"
    proof.write_text(_run(capsys, "parity", path, "--proof"), encoding="utf-8")
    raw = json.loads(proof.read_bytes())
    assert raw["schema"] == "nonlocalgames.wiring_parity.v1" and "truth" not in raw
    assert raw["resource"] == RESOURCE and raw["target_id"] == identifier
    assert len(raw["tests"]) == 5
    assert report == {
        "schema": "nonlocalgames.wiring_parity_result.v1", "target_id": identifier,
        "resource": RESOURCE, "truth": "disproved", "certificate": raw,
        "errors": ["1/9" if options else "0"] * 5, "total_error": total,
    }
    limits = tmp_path / "limits.json"
    limits.write_text('{"max_transitions":1,"max_equations":5}', encoding="utf-8")
    assert "max_equations" in _reject(capsys, "parity", path, "--limits", limits)

    def forbidden(*args, **kwargs):
        pytest.fail("Proof verification must not rediscover an obstruction")

    monkeypatch.setattr(parity_search, "find_wiring_parity", forbidden)
    assert json.loads(_run(capsys, "parity", path, "--verify", proof, "--limits", limits)) == report
    _reject(capsys, "parity", path, "--verify", proof, "--proof")
    limits.write_text('{"max_equations":4}', encoding="utf-8")
    assert "max_equations" in _reject(capsys, "parity", path, "--verify", proof, "--limits", limits)


@pytest.mark.parametrize("error", ["1/5", "1/4"])
def test_no_obstruction_does_not_prove_compatibility(tmp_path, capsys, error):
    target = _example(tmp_path / "target.json", capsys, "cycle-parity", "--error", error)
    strategy = _example(tmp_path / "witness.json", capsys, "cycle-parity-quarter-strategy")
    report = json.loads(_run(capsys, "parity", target))
    assert report["truth"] == "unknown" and report["certificate"] is None
    assert report["total_error"] is None and report["errors"] == []
    assert "No parity obstruction" in _reject(capsys, "parity", target, "--proof")
    check = json.loads(_run(capsys, "check", target, "--strategy", strategy))
    assert check["truth"] == ("proved" if error == "1/4" else "unknown")
    assert check["target_id"] == report["target_id"] and check["resource"] == report["resource"]


def test_reject_rebound_proofs_at_the_boundary_and_saved_verdicts(tmp_path, capsys):
    path = _example(tmp_path / "target.json", capsys, "cycle-parity")
    boundary = _example(tmp_path / "boundary.json", capsys, "cycle-parity", "--error", "1/5")
    report = json.loads(_run(capsys, "parity", path))
    proof = tmp_path / "proof.json"
    proof.write_text(json.dumps(report), encoding="utf-8")
    _reject(capsys, "parity", path, "--verify", proof)
    raw = report["certificate"]
    proof.write_text(json.dumps(raw), encoding="utf-8")
    _reject(capsys, "parity", boundary, "--verify", proof)
    raw["target_id"] = target_id(target_from_dict(json.loads(boundary.read_bytes())))
    proof.write_text(json.dumps(raw), encoding="utf-8")
    assert "strictly below one" in _reject(capsys, "parity", boundary, "--verify", proof)


def test_strict_json_and_file_budgets_for_every_input(tmp_path, capsys):
    target = _example(tmp_path / "target.json", capsys, "cycle-parity", "--error", "1/9")
    bad = tmp_path / "bad.json"
    bad.write_text(r'{"tests":[],"\u0074ests":[]}', encoding="utf-8")
    for args in ((bad,), (target, "--limits", bad), (target, "--verify", bad)):
        assert "Duplicate JSON key" in _reject(capsys, "parity", *args)
    for size in (0, 2, sys.maxsize):
        _reject(capsys, "parity", target, "--max-file-bytes", size)
    size = target.stat().st_size
    bad.write_text("{}" + " " * size, encoding="utf-8")
    for option in ("--limits", "--verify"):
        assert "max_file_bytes" in _reject(capsys, "parity", target, "--max-file-bytes", size, option, bad)
    for invalid in ([], {"extra": 1}, {"max_states": True}, {"max_transitions": 1},
                    {"max_cells": 39}, {"max_scalar_bits": 3}):
        bad.write_text(json.dumps(invalid), encoding="utf-8")
        _reject(capsys, "parity", target, "--limits", bad)


def test_example_flags_and_binary_scope(tmp_path, capsys):
    for example in ("bit-exchange", "cycle-parity-quarter-strategy"):
        _reject(capsys, "example", example, "--error", "1/4")
    for value in ("invalid", "3/2", "-1", "1e1000000"):
        _reject(capsys, "example", "cycle-parity", "--error", value)
    target = _example(tmp_path / "nonbinary.json", capsys, "inconsistent-alice")
    assert "binary" in _reject(capsys, "parity", target)
