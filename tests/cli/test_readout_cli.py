"""Exercise both proof dialects with small, exact qubit tasks."""
from fractions import Fraction
import json
import sys

import pytest

from nonlocalgames import readout_cli
from nonlocalgames.cli import main
from nonlocalgames.identifiability import ReadoutTask
from nonlocalgames.identifiability.wire import readout_to_dict
from nonlocalgames.quantum.exact import RationalMatrix


_Z = (RationalMatrix([[1, 0], [0, 0]]), RationalMatrix([[0, 0], [0, 1]]))
_Y = RationalMatrix([[0, 0], [0, 0]], [[0, -1], [1, 0]])


def _task(path, target, sizes):
    effects = _Z if sizes is None else _Z * len(sizes)
    document = readout_to_dict(ReadoutTask(target, effects), sizes=sizes)
    path.write_text(json.dumps(document), encoding="utf-8")
    return document["task_id"]


def _run(capsys, *args):
    main(["readout", *map(str, args)])
    return capsys.readouterr().out


def _reject(capsys, *args):
    with pytest.raises(SystemExit) as error:
        _run(capsys, *args)
    captured = capsys.readouterr()
    assert error.value.code == 2 and captured.err and not captured.out
    return captured.err


@pytest.mark.parametrize(("target", "sizes", "status"), [
    (_Z[0], None, "identifiable"), (_Y, None, "ambiguous"),
    (_Z[0], (2,), "least"), (_Z[0], (2, 2), "no_least"), (_Y, (2,), "insufficient"),
])
def test_raw_proof_replays_without_search(tmp_path, capsys, monkeypatch, target, sizes, status):
    task, proof = tmp_path / "task.json", tmp_path / "proof.json"
    identifier = _task(task, target, sizes)
    pin = ("--expect-task-id", identifier)
    result = json.loads(_run(capsys, "decide", task, *pin))
    raw = _run(capsys, "decide", task, "--proof", *pin)
    document = json.loads(raw)
    assert result["schema"] == "nonlocalgames.readout_result.v1" and result["status"] == status
    assert result["task_id"] == identifier == document["task_id"]
    assert result["certificate_id"] == document["certificate_id"]
    assert result["kind"] == document["certificate"]["kind"] and "status" not in document
    if status == "least":
        assert result["selected"] == [0] and "alternative" not in result
    if status == "no_least":
        assert result["selected"] == [result["omitted"]]
        assert sorted(result["selected"] + result["alternative"]) == [0, 1]
    if status == "ambiguous":
        a, b = result["target_values"]
        assert isinstance(a, str) and isinstance(b, str) and Fraction(a) != Fraction(b)

    def no_search(*args, **kwargs):
        pytest.fail("Verification invoked the search algorithm")

    monkeypatch.setattr(readout_cli, "decide_identifiability", no_search)
    monkeypatch.setattr(readout_cli, "decide_least_settings", no_search)
    proof.write_text(raw, encoding="utf-8")
    assert json.loads(_run(capsys, "verify", task, proof, *pin)) == result
    _reject(capsys, "verify", task, proof, "--expect-task-id", "wrong")
    document["certificate_id"] = "wrong"
    proof.write_text(json.dumps(document), encoding="utf-8")
    _reject(capsys, "verify", task, proof)


def test_budget_and_binding_failures_produce_no_summary_or_proof(tmp_path, capsys):
    task, proof, budget = (tmp_path / name for name in ("task.json", "proof.json", "budget.json"))
    _task(task, _Z[0], (2, 2))
    budget.write_text('{"max_events":4}', encoding="utf-8")
    raw = _run(capsys, "decide", task, "--proof", "--budget", budget)
    proof.write_text(raw, encoding="utf-8")
    _reject(capsys, "decide", task, "--proof", "--max-updates", "1")
    _reject(capsys, "decide", task, "--expect-task-id", "wrong")
    for command in (("decide", task, "--proof"), ("verify", task, proof)):
        _reject(capsys, *command, "--max-settings", "1")
        _reject(capsys, *command, "--max-file-bytes", "2")
        error = _reject(capsys, *command, "--max-file-bytes", sys.maxsize)
        assert "--max-file-bytes limit is too large" in error
        for bad in (None, {"extra": 1}, {"max_events": 3}, {"max_events": True}):
            budget.write_text(json.dumps(bad), encoding="utf-8")
            _reject(capsys, *command, "--budget", budget)
    # The same ordered matrices with no grouping ask a different question.
    ungrouped = readout_to_dict(ReadoutTask(_Z[0], _Z * 2))
    task.write_text(json.dumps(ungrouped), encoding="utf-8")
    _reject(capsys, "verify", task, proof)


def test_all_inputs_reject_repeated_json_fields(tmp_path, capsys):
    task, bad = tmp_path / "task.json", tmp_path / "bad.json"
    _task(task, _Y, None)
    bad.write_text(r'{"max_events":1,"\u006dax_events":2}', encoding="utf-8")
    for args in (("decide", bad), ("decide", task, "--budget", bad), ("verify", task, bad)):
        assert "Duplicate JSON key" in _reject(capsys, *args)


@pytest.mark.parametrize("sizes", [None, (2,)])
def test_task_positivity_checked_once_per_cli_operation(tmp_path, capsys, monkeypatch, sizes):
    from nonlocalgames.identifiability import verify

    task, proof = tmp_path / "task.json", tmp_path / "proof.json"
    _task(task, _Z[0], sizes)
    checks = []
    check = verify.verify_psd_complex

    def count(matrix, **kwargs):
        checks.append(matrix)
        return check(matrix, **kwargs)

    monkeypatch.setattr(verify, "verify_psd_complex", count)
    proof.write_text(_run(capsys, "decide", task, "--proof"), encoding="utf-8")
    # E and I-E for each outcome, plus two states for the omission proof.
    assert len(checks) == (6 if sizes else 4)
    checks.clear()
    _run(capsys, "verify", task, proof)
    assert len(checks) == (6 if sizes else 4)
