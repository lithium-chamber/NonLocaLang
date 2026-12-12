"""Exercise the RGB4 conditional exclusion and its saved proof through network tasks."""
from fractions import Fraction
import json

import pytest

from nonlocalgames import NetworkCompatibilityTask, ResourceSpec
from nonlocalgames.cli import main
from nonlocalgames.core.compatibility_serialization import dump_compatibility
from nonlocalgames.networks import (
    RGB4_NETWORK, RGB4_SCENARIO, RationalBehavior, rgb4_behavior, rgb4_dephased_strategy,
)

_METHOD = "rgb4_token_counting"
_SELECT = ("--method", _METHOD)


def _save(path, behavior, kind="local"):
    resource = ResourceSpec(kind, network=RGB4_NETWORK, shared_randomness="forbidden")
    dump_compatibility(NetworkCompatibilityTask(behavior, resource), path)


def _run(path, capsys, *flags):
    main(["network", "--file", str(path), *flags])
    return json.loads(capsys.readouterr().out)


def _reject(path, capsys, *flags):
    with pytest.raises(SystemExit) as error:
        main(["network", "--file", str(path), *flags])
    output = capsys.readouterr()
    assert error.value.code == 2 and output.err and not output.out
    return output.err


@pytest.fixture
def files(tmp_path, capsys):
    path, report = tmp_path / "task.json", tmp_path / "report.json"
    _save(path, rgb4_behavior())
    main(["network", "--file", str(path), *_SELECT, "--witness"])
    report.write_text(capsys.readouterr().out, encoding="utf-8")
    return path, report


def test_replay_certificate_recomputes_result_without_copying_diagnostics(files, capsys):
    path, report = files
    original = json.loads(report.read_text(encoding="utf-8"))
    assert _METHOD in _run(path, capsys, "--capabilities")["capabilities"]
    result = original["result"]
    assert result["method"] == _METHOD and result["status"] == "incompatible"
    assert result["guarantee"] == "exact_conditional_necessary_condition"
    assert result["resource"] == "classical_independent_sources"
    assert result["assumptions"] and result["checks"]
    assert result["diagnostics"]["margin"] == "115125/38614472"
    assert set(result["certificate"]) == {"schema", "task_id", "events"}
    assert "certificate" not in _run(path, capsys, *_SELECT)["result"]

    original["environment"] = {"unverified": True}
    original["result"] = {**result, "status": "compatible", "diagnostics": {"margin": "-1"}}
    report.write_text(json.dumps(original), encoding="utf-8")
    replay = _run(path, capsys, *_SELECT, "--verify-witness", str(report), "--witness")
    assert replay["requested_options"] == {"method": _METHOD, "verify_witness": True}
    assert replay["result"] == result
    assert "unverified" not in replay["environment"]
    concise = _run(path, capsys, *_SELECT, "--verify-witness", str(report))
    assert "certificate" not in concise["result"] and concise["result"]["status"] == "incompatible"


def test_dephased_control_is_inconclusive_and_cannot_supply_a_certificate(tmp_path, capsys):
    path, report = tmp_path / "task.json", tmp_path / "report.json"
    control = rgb4_dephased_strategy()
    _save(path, RationalBehavior(control.scenario, control.probabilities()))
    data = _run(path, capsys, *_SELECT, "--witness")
    assert data["result"]["status"] == "not_ruled_out"
    assert data["result"]["diagnostics"]["margin"] == "-1875/228488"
    assert "certificate" not in data["result"]
    report.write_text(json.dumps(data), encoding="utf-8")
    _reject(path, capsys, *_SELECT, "--verify-witness", str(report))


@pytest.mark.parametrize("scope", ["quantum", "coarse_drift"])
def test_wrong_scope_disallows_both_check_and_replay(files, capsys, scope):
    path, report = files
    if scope == "quantum":
        _save(path, rgb4_behavior(), "quantum_finite")
    else:
        _save(path, RationalBehavior(RGB4_SCENARIO, [1] + [0] * 63))
    assert _METHOD not in _run(path, capsys, "--capabilities")["capabilities"]
    _reject(path, capsys, *_SELECT)
    _reject(path, capsys, *_SELECT, "--verify-witness", str(report))


def test_same_margin_on_another_behavior_cannot_reuse_certificate(files, capsys):
    path, report = files
    values = list(rgb4_behavior().probabilities)
    amount = Fraction(1, 2**100)
    values[RGB4_SCENARIO.output_index((1, 0, 3))] -= amount
    values[RGB4_SCENARIO.output_index((2, 0, 3))] += amount
    _save(path, RationalBehavior(RGB4_SCENARIO, values))
    current = _run(path, capsys, *_SELECT)
    assert current["result"]["diagnostics"]["margin"] == "115125/38614472"
    _reject(path, capsys, *_SELECT, "--verify-witness", str(report))


@pytest.mark.parametrize("field", [
    "schema", "resource", "requested_options", "method", "events", "task_id", "missing", "duplicate",
])
def test_wrong_envelope_or_tampered_certificate_fails_without_verdict(files, capsys, field):
    path, report = files
    raw = report.read_text(encoding="utf-8")
    data = json.loads(raw)
    if field == "schema":
        data["schema"] = "other"
    elif field == "resource":
        data["resource"]["network"]["sources"][0][0] = True  # True == 1 in Python.
    elif field == "requested_options":
        data["requested_options"]["method"] = "spiral"
    elif field == "method":
        data["result"]["method"] = "triangle_finner"
    elif field == "missing":
        del data["result"]["certificate"]
    elif field == "duplicate":
        raw = raw.replace('"task_id":', r'"task_id":"other", "\u0074ask_id":', 1)
    else:
        data["result"]["certificate"][field] = [] if field == "events" else "other"
    report.write_text(raw if field == "duplicate" else json.dumps(data), encoding="utf-8")
    error = _reject(path, capsys, *_SELECT, "--verify-witness", str(report))
    if field == "duplicate":
        assert "Duplicate JSON key" in error


def test_replay_requires_explicit_rgb4_method(files, capsys):
    path, report = files
    for flags in ([], ["--capabilities"], ["--method", "spiral"], [*_SELECT, "--capabilities"]):
        _reject(path, capsys, *flags, "--verify-witness", str(report))


def test_oversized_report_fails_before_decoding(files, capsys):
    path, report = files
    with report.open("r+b") as stream:
        stream.truncate(8_000_001)
    error = _reject(path, capsys, *_SELECT, "--verify-witness", str(report))
    assert "exceeds max_file_bytes" in error
