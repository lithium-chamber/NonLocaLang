"""The independent-source obstruction uses all five moving-cycle error rates."""
from fractions import Fraction as F
import json

import pytest

from nonlocalgames.cli import main
from nonlocalgames.networks import RationalBehavior
from nonlocalgames.protocols import WiringTarget, target_id, target_to_dict
from nonlocalgames.protocols.cycle_boundary import check_cycle_boundary
from nonlocalgames.protocols.cycle_parity import cycle_parity_target
from nonlocalgames.protocols.examples import bit_exchange_target
from nonlocalgames.protocols.parity_search import find_wiring_parity


def _with_rates(rates):
    arena = cycle_parity_target().arena
    return WiringTarget(arena, {route: cycle_parity_target(p).behaviors[i]
                                for i, (route, p) in enumerate(zip(arena.routes, rates, strict=True))})


def test_equal_boundary_uses_information_beyond_common_assignment():
    target = cycle_parity_target("1/5")
    assert find_wiring_parity(target).truth == "unknown"
    checked = check_cycle_boundary(target)
    assert checked["truth"] == "disproved" and checked["target_id"] == target_id(target)
    assert checked["errors"] == ["1/5"]*5
    assert F(checked["box_check"]["lower_bound"]) > F(1, 5)
    assert checked["resource"] == "nonlocalgames.independent_classical_wiring.v1"


def test_idle_answers_are_summed_out_and_other_entries_remain_bound():
    original = cycle_parity_target("1/5")
    branches = dict(zip(original.arena.routes, original.behaviors, strict=True))
    route = (1, 0, 2)
    p = branches[route].probabilities
    branches[route] = RationalBehavior(original.arena.scenario, [p[i ^ 1] for i in range(8)])
    target = WiringTarget(original.arena, branches)
    assert check_cycle_boundary(target)["truth"] == "disproved"
    assert check_cycle_boundary(target)["target_id"] != check_cycle_boundary(original)["target_id"]


def test_one_total_error_does_not_establish_equal_error_premise():
    d, shift = F(1, 5), F(1, 2**160)
    target = _with_rates((d+shift, d-shift, d, d, d))
    with pytest.raises(ValueError, match="max_bits"):
        check_cycle_boundary(target, max_scalar_bits=96)
    for other in (target, bit_exchange_target(), cycle_parity_target("1/4"), cycle_parity_target(0)):
        with pytest.raises(ValueError):
            check_cycle_boundary(other)
    with pytest.raises(TypeError):
        check_cycle_boundary(target_to_dict(target))


def test_boundary_cli_checks_the_raw_target_and_cannot_consume_its_receipt(tmp_path, capsys):
    path = tmp_path / "target.json"
    target = cycle_parity_target("1/5")
    path.write_text(json.dumps(target_to_dict(target)), encoding="utf-8")
    command = ["wiring", "cycle-boundary", str(path)]
    main(command)
    result = json.loads(capsys.readouterr().out)
    assert result == check_cycle_boundary(target)
    for other in (result, target_to_dict(cycle_parity_target("1/4"))):
        path.write_text(json.dumps(other), encoding="utf-8")
        with pytest.raises(SystemExit) as error:
            main(command)
        assert error.value.code == 2 and not capsys.readouterr().out
