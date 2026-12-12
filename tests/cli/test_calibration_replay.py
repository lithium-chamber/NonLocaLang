"""Replay reports from calibrate, with the model pinned independently of the files."""
import json
import sys

import pytest

from nonlocalgames.cli import main
from nonlocalgames.protocols import quadratic_wire
from nonlocalgames.protocols.fermion_reference import reference_target
from nonlocalgames.protocols.five_route_calibration import assess_five_route_calibration


@pytest.fixture(scope="module")
def documents():
    target = reference_target()
    report = assess_five_route_calibration(target, statistics="ordinary_tensor")
    return json.dumps(quadratic_wire.target_to_dict(target)), json.dumps(report.to_dict())


@pytest.fixture
def files(tmp_path, documents):
    target, report = tmp_path / "target.json", tmp_path / "report.json"
    target.write_text(documents[0], encoding="utf-8")
    report.write_text(documents[1], encoding="utf-8")
    return target, report


def _verify(files, *flags):
    main(["fermion-reference", "verify-calibration", *map(str, files), *flags])


def _reject(files, capsys, *flags):
    with pytest.raises(SystemExit) as error:
        _verify(files, *flags)
    captured = capsys.readouterr()
    assert error.value.code == 2 and captured.err and not captured.out
    return captured.err


@pytest.mark.parametrize(("model", "kind"), [
    ("fermionic", None), ("ordinary_tensor", "inconsistent_parities"),
    ("fermionic_even_pair", "unmatched_row"),
])
def test_verification_distinguishes_joint_and_per_route_decisions(files, capsys, model, kind):
    target, report = files
    data = json.loads(target.read_text(encoding="utf-8"))
    altered = kind == "unmatched_row"
    if altered:
        # A deterministic branch cannot match the reference by any sign relabeling.
        row = [["1", "0"]] + [["0", "0"]] * 63
        data["branches"][0]["probabilities"] = row * 8
        target.write_text(json.dumps(data), encoding="utf-8")
    main(["fermion-reference", "calibrate", str(target), "--statistics", model])
    raw = capsys.readouterr().out
    report.write_text(raw, encoding="utf-8")
    _verify(files, "--statistics", model)
    summary = json.loads(capsys.readouterr().out)
    assert summary == {
        "schema": "nonlocalgames.five_route_verification.v1",
        "target_id": json.loads(raw)["target_id"],
        "statistics": model,
        "family": "fixed_balanced_sources_and_reference_projectors_with_local_sign_swaps",
        "verified": True,
        "compatible": kind is None,
        "conflict_kind": kind,
        "by_route": [{"route": branch["route"], "compatible": not (altered and i == 0)}
                     for i, branch in enumerate(data["branches"])],
        "equal_view_marginal_conflict": altered,
    }


def test_model_must_be_supplied_and_match_even_for_identical_control_tables(files, capsys):
    assert "--statistics" in _reject(files, capsys)
    _reject(files, capsys, "--statistics", "fermionic_even_pair")


def test_changed_parity_produces_no_verdict(files, capsys):
    report = files[1]
    record = json.loads(report.read_text(encoding="utf-8"))
    record["conflict"]["equations"][0]["parity"] ^= 1
    report.write_text(json.dumps(record), encoding="utf-8")
    _reject(files, capsys, "--statistics", "ordinary_tensor")


@pytest.mark.parametrize("index", [0, 1])
def test_rejects_duplicate_json_keys_in_either_input(files, capsys, index):
    path = files[index]
    raw = path.read_text(encoding="utf-8")
    path.write_text(r'{"\u0073chema":"other",' + raw[1:], encoding="utf-8")
    assert "Duplicate JSON key 'schema'" in _reject(files, capsys, "--statistics", "ordinary_tensor")


def test_byte_limit_per_file_and_exact_scalar_budget(files, capsys):
    flags = ["--statistics", "ordinary_tensor"]
    _reject(files, capsys, *flags, "--max-scalar-bits", "1")
    _reject(files, capsys, *flags, "--max-file-bytes", "3")
    error = _reject(files, capsys, *flags, "--max-file-bytes", str(sys.maxsize))
    assert "--max-file-bytes limit is too large" in error
    target, report = files
    limit = target.stat().st_size
    report.write_bytes(report.read_bytes().ljust(limit + 1))
    error = _reject(files, capsys, *flags, "--max-file-bytes", str(limit))
    assert "exceeds max_file_bytes" in error


def test_arena_checked_before_decoding_target_probabilities(files, capsys, monkeypatch):
    target = files[0]
    data = json.loads(target.read_text(encoding="utf-8"))
    data["arena"]["routes"][0] = [0, 1, 2]
    target.write_text(json.dumps(data), encoding="utf-8")

    def must_not_decode(*args, **kwargs):
        pytest.fail("unrelated arena reached probability decoding")

    monkeypatch.setattr(quadratic_wire, "scalar_from_pair", must_not_decode)
    assert "reference five routes" in _reject(files, capsys, "--statistics", "ordinary_tensor")
