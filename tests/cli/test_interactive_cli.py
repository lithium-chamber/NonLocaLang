"""Export and replay exact, data-only experiments in separate interpreters."""
from fractions import Fraction
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from nonlocalgames.cli import main
from nonlocalgames.interactive_cli import _limits


ROOT = Path(__file__).resolve().parents[2]
ENV = dict(os.environ, PYTHONPATH=str(ROOT / "src"))


@pytest.fixture(scope="module")
def archive(tmp_path_factory):
    root = tmp_path_factory.mktemp("interactive")
    out = root / "experiments"
    command = [sys.executable, ROOT / "scripts" / "interactive_fixtures.py", out]
    ids = json.loads(subprocess.check_output(command, cwd=root, env=ENV))
    repeat = subprocess.run(command, cwd=root, env=ENV, capture_output=True, text=True)
    assert repeat.returncode == 2 and "output path already exists" in repeat.stderr
    return out, ids


def test_fresh_process_replays_both_schedules_and_preserves_zero_leaves(archive):
    out, ids = archive
    expected = {
        "split-bell-retain.json": ("two_round", "after_answer", "1", 16),
        "split-bell-dephase.json": ("two_round", "after_answer", "1/2", 16),
        "bit-relay.json": ("two_prover", "after_answer", "1", 16),
        "phase-bit-hint.json": ("two_prover", "case_only", "1", 64),
    }
    assert set(ids) == set(expected) == {f.name for f in out.iterdir()}
    assert len(set(ids.values())) == 4
    for name, (schedule, rule, score, count) in expected.items():
        command = [sys.executable, "-m", "nonlocalgames", "interactive", "replay",
                   out / name, "--expect-id", ids[name], "--transcripts"]
        record = json.loads(subprocess.check_output(command, cwd=out, env=ENV))
        assert record["schema"] == "nonlocalgames.interactive_result.v1"
        assert record["experiment_id"] == ids[name] and record["guarantee"] == "exact_strategy_score"
        assert record["schedule"] == schedule and record["question_rule"] == rule
        assert record["acceptance_probability"] == score
        leaves = record["transcripts"]
        assert len(leaves) == record["leaf_count"] == count
        assert sum(Fraction(t["probability"]) for t in leaves) == 1
        assert sum(Fraction(t["accepted_mass"]) for t in leaves) == Fraction(score)
        assert any(t["probability"] == "0" for t in leaves)
        if schedule == "two_round":
            assert set(leaves[0]["history"]) == {"first_question", "first_answer", "second_question"}
        else:
            assert {"alice_question", "alice_answer", "bob_question", "bob_answer"} <= leaves[0].keys()


def _reject(capsys, file, *flags):
    with pytest.raises(SystemExit) as error:
        main(["interactive", "replay", str(file), *flags])
    output = capsys.readouterr()
    assert error.value.code == 2 and output.err and not output.out
    return output.err


def test_strict_limits_preserve_replay_defaults_and_result_scope(archive, tmp_path, capsys):
    out, ids = archive
    target = out / "split-bell-dephase.json"
    path = tmp_path / "limits.json"
    assert _limits({"exact": {"max_parties": 1}}).exact.max_events == 256
    path.write_text('{"exact":{"max_events":16},"max_kraus_terms":2}', encoding="utf-8")
    main(["interactive", "replay", str(target), "--limits", str(path)])
    record = json.loads(capsys.readouterr().out)
    assert record["acceptance_probability"] == "1/2" and "transcripts" not in record
    main(["interactive", "replay", str(out / "split-bell-retain.json"),
          "--expect-protocol-id", record["protocol_id"]])
    assert json.loads(capsys.readouterr().out)["acceptance_probability"] == "1"
    _reject(capsys, out / "bit-relay.json", "--expect-protocol-id", record["protocol_id"])
    _reject(capsys, target, "--expect-id", ids["split-bell-retain.json"])
    for bad in (None, [], {"extra": 1}, {"max_dense_work": 1}, {"max_kraus_terms": True},
                {"exact": None}, {"exact": {"unknown": 1}}, {"exact": {"max_events": None}},
                {"exact": {"max_events": 15}}):
        path.write_text(json.dumps(bad), encoding="utf-8")
        _reject(capsys, target, "--limits", str(path))


def test_duplicate_keys_and_byte_limits_on_both_inputs(archive, tmp_path, capsys):
    target = archive[0] / "bit-relay.json"
    bad = tmp_path / "bad.json"
    bad.write_text(r'{"exact":{"max_events":1,"\u006dax_events":16}}', encoding="utf-8")
    assert "Duplicate JSON key" in _reject(capsys, target, "--limits", str(bad))
    assert "Duplicate JSON key" in _reject(capsys, bad)
    _reject(capsys, target, "--max-file-bytes", "1")
    error = _reject(capsys, target, "--max-file-bytes", str(sys.maxsize))
    assert "--max-file-bytes limit is too large" in error
    size = target.stat().st_size
    bad.write_bytes(b"{}".ljust(size + 1))
    error = _reject(capsys, target, "--limits", str(bad), "--max-file-bytes", str(size))
    assert "exceeds max_file_bytes" in error
