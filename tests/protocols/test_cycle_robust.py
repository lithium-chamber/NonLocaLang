"""Check worst-case rather than average errors, at and around the exact radius."""
from fractions import Fraction as F
import json

import pytest

from nonlocalgames.cli import main
from nonlocalgames.protocols import WiringTarget, target_id, target_to_dict
from nonlocalgames.protocols.cycle_parity import cycle_parity_target
from nonlocalgames.protocols.cycle_robust import check_cycle_radius
from nonlocalgames.protocols.examples import bit_exchange_target

LIMIT = F(1, 5) + F(1, 10**9)


def _unequal(worst):
    # A small enough offset makes the sum strictly larger than one.
    rates = [F(1, 5)]*4 + [worst]
    arena = cycle_parity_target().arena
    return WiringTarget(arena, {r: cycle_parity_target(p).behaviors[i]
                                for i, (p, r) in enumerate(zip(rates, arena.routes, strict=True))})


@pytest.mark.parametrize("rate,verdict", [
    (LIMIT, "disproved"), (LIMIT+F(1, 2**130), "unknown"), (F(6, 25), "unknown"),
])
def test_maximum_individual_error_controls_the_rule(rate, verdict):
    target = _unequal(rate)
    receipt = check_cycle_radius(target)
    assert receipt["truth"] == verdict
    assert receipt["target_id"] == target_id(target)
    assert F(receipt["worst_error"]) == rate
    assert F(receipt["threshold"]) == LIMIT
    assert sum(map(F, receipt["errors"])) > 1
    if verdict == "disproved":
        assert F(receipt["arithmetic"]["box"]["lower_bound"]) > F(161, 800)


def test_out_of_scope_and_over_budget_targets():
    with pytest.raises(ValueError, match="five nonidentity"):
        check_cycle_radius(bit_exchange_target())
    with pytest.raises(ValueError, match="max_bits"):
        check_cycle_radius(_unequal(LIMIT), max_scalar_bits=16)


def test_cli_distinguishes_strict_obstruction_and_construction(tmp_path, capsys):
    path = tmp_path / "target.json"
    path.write_text(json.dumps(target_to_dict(_unequal(LIMIT))), encoding="utf-8")
    main(["wiring", "cycle-boundary", str(path), "--robust"])
    assert json.loads(capsys.readouterr().out) == check_cycle_radius(_unequal(LIMIT))

    main(["wiring", "example", "cycle-parity", "--error", "273/1156"])
    path.write_text(capsys.readouterr().out, encoding="utf-8")
    main(["wiring", "cycle-boundary", str(path), "--robust"])
    assert json.loads(capsys.readouterr().out)["truth"] == "unknown"
    main(["wiring", "example", "cycle-parity-biased-strategy", "--mark-probability", "13/34"])
    strategy = tmp_path / "strategy.json"
    strategy.write_text(capsys.readouterr().out, encoding="utf-8")
    main(["wiring", "check", str(path), "--strategy", str(strategy)])
    assert json.loads(capsys.readouterr().out)["truth"] == "proved"


@pytest.mark.parametrize("name,flag,value", [
    ("cycle-parity", "--mark-probability", "2/5"),
    ("cycle-parity-biased-strategy", "--error", "1/4"),
    ("cycle-parity-biased-strategy", "--mark-probability", "1/3"),
])
def test_cli_rejects_ambiguous_or_inadmissible_parameters(capsys, name, flag, value):
    with pytest.raises(SystemExit) as error:
        main(["wiring", "example", name, flag, value])
    assert error.value.code == 2 and not capsys.readouterr().out
