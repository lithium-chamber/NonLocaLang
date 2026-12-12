"""Replay exported fixtures with the public CLI in distinct interpreters."""
import json
import os
from pathlib import Path
import subprocess
import sys

from nonlocalgames.core.identity import verifier_id
from nonlocalgames.core.serialization import load


ROOT = Path(__file__).resolve().parents[2]


def test_paired_fixture_fresh_process(tmp_path):
    # Use the checkout under test, not an editable install pointing to another tree.
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    out = tmp_path / "archive"
    export = [sys.executable, str(ROOT / "scripts" / "coupled_tilted_fixtures.py"), str(out)]
    subprocess.run(export, check=True, cwd=tmp_path, env=env, capture_output=True)
    expected = (("98-99", "24599/29598", "24601/29598", "24797/29598", "proved"),
                ("999-1000", "5001995/6003994", "5001999/6003994", "5005995/6003994", "unknown"))
    for slug, local, quantum, ns, micro_verdict in expected:
        case = out / slug
        assert not (case / "upper.json").exists()
        for claim, truth in (("gap", "proved"), ("microgap", micro_verdict)):
            args = [sys.executable, "-m", "nonlocalgames", "claim", case/"game.json",
                    case/f"{claim}.json", case/"evidence.json"]
            receipt = json.loads(subprocess.check_output(args, cwd=tmp_path, env=env))
            assert receipt["truth"] == truth and receipt["execution"] == "completed"
            assert receipt["game_id"] == verifier_id(load(case/"game.json"))
            assert len(receipt["verified_evidence"]) == 3 and not receipt["numerical_hints"]
            checks = {c["resource"]: c for c in receipt["checks"]}
            assert {(k, v["lower"], v["upper"]) for k, v in checks.items()} == {
                ("local", local, local), ("quantum_finite", quantum, None), ("nonsignalling", ns, ns)}
            assert checks["quantum_finite"]["actual_dimensions"] == [4, 4]
            intervals = {c["resource"]: (c["lower"], c["upper"]) for c in receipt["intervals"]}
            assert intervals == {"quantum_finite": (quantum, ns), "local": (local, local)}

    # Do not clobber an existing evidence archive.
    repeat = subprocess.run(export, cwd=tmp_path, env=env, capture_output=True, text=True)
    assert repeat.returncode != 0 and "output path already exists" in repeat.stderr


def test_independent_upper_files_close_both_quantum_intervals(tmp_path):
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    out = tmp_path / "archive"
    export = [sys.executable, str(ROOT / "scripts" / "coupled_tilted_fixtures.py"),
              str(out), "--export-upper"]
    subprocess.run(export, check=True, cwd=tmp_path, env=env, capture_output=True)
    args = [sys.executable, "-m", "nonlocalgames", "catalog", "--pool"]
    expected = {}
    for slug, exact in (("98-99", "24601/29598"), ("999-1000", "5001999/6003994")):
        case = out / slug
        upper, = json.loads((case / "upper.json").read_text(encoding="utf-8"))
        assert upper["kind"] == "binary_sos"
        for name in ("gap", "microgap"):
            definition = case / f"{name}.json"
            key = json.loads(definition.read_text(encoding="utf-8"))["claim_id"]
            unresolved = slug == "999-1000" and name == "microgap"
            expected[key] = exact, upper["artifact_id"], unresolved
            for filename in ("evidence.json", "upper.json"):
                args.extend(["--bundle", case / "game.json", definition, case / filename])

    report = json.loads(subprocess.check_output(args, cwd=tmp_path, env=env))
    assert report["matched_questions"] == len(expected) == 4
    for question in report["questions"]:
        exact, upper_id, unresolved = expected[question["claim_id"]]
        independent = {len(m["artifact_ids"]): m["assessment"] for m in question["members"]}
        assert independent[3]["truth"] == ("unknown" if unresolved else "proved")
        assert independent[1]["truth"] == "unknown"
        check, = independent[1]["checks"]
        assert check["resource"] == "quantum_commuting" and check["upper"] == exact
        assert check["lower"] is None and check["attained_score"] is None
        pooled = question["pooled"]["assessment"]
        assert pooled["execution"] == "completed" and len(pooled["verified_evidence"]) == 4
        assert question["status"] == pooled["truth"] == ("disproved" if unresolved else "proved")
        quantum, local = pooled["intervals"]
        assert quantum["lower"] == quantum["upper"] == exact
        assert quantum["upper_refs"] == [upper_id]
        assert local["lower"] == local["upper"] == independent[3]["intervals"][1]["lower"]
