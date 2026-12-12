"""Exact local dispatch and witness validation under finite quantum restrictions."""
from dataclasses import replace
from fractions import Fraction
import json

import numpy as np
import pytest

from nonlocalgames import AnalysisTask, Game, ResourceSpec, Scenario
from nonlocalgames.claims import ValueClaim, assess_value, make_evidence
from nonlocalgames.cli import main
from nonlocalgames.core.resource_serialization import dump_task, load_task, resource_to_dict
from nonlocalgames.games import chsh, ghz
from nonlocalgames.networks import QuantumNetworkStrategy, QuantumSource, SourceNetwork
from nonlocalgames.networks.serialization import quantum_from_dict
from nonlocalgames.quantum import FixedState, QuantumStrategy, chsh_strategy


def _resource(dims, *, edges=None, cuts=(), **kwargs):
    network = {} if edges is None else {
        "network": SourceNetwork(3, edges), "shared_randomness": "forbidden"}
    return ResourceSpec("quantum_finite", dims, state_constraint="ppt" if cuts else "any",
                        ppt_cuts=cuts, **network, **kwargs)


def _exact(task):
    assert "local" in task.capabilities()
    default, explicit = task.solve(), task.solve(method="local")
    for result in (default, explicit):
        assert result.guarantee == "exact" and result.value == Fraction(3, 4)
        assert result.diagnostics["value_rule"] == default.diagnostics["value_rule"]
        assert task.evaluate(result.witness).value == Fraction(3, 4)
    local = AnalysisTask(task.game, ResourceSpec("local")).solve()
    proof = make_evidence(task.game, ResourceSpec("local"), "local_enumeration",
                          {"strategy": local.witness, "value": "3/4"})
    claim = ValueClaim(task.resource, "at_most", "3/4")
    assessment = assess_value(task.game, claim, [proof])
    assert assessment.truth == "proved" and assessment.execution == "completed"
    rule = default.diagnostics["value_rule"]
    if assessment.schema == "nonlocalgames.dimension_claim_assessment.v1":
        assert rule in assessment.derivation
    else:
        assert assessment.intervals[0].rule == rule
    return default


@pytest.mark.parametrize("game,resource", [
    (chsh, _resource((1, 9))),
    (chsh, _resource((2, 3), cuts=((1,),))),
    (chsh, _resource((3, 2), cuts=((0,),), measurement_class="projective")),
    (ghz, _resource((1, 2, 3), cuts=((0, 1),))),
    (ghz, _resource((1, 7, 1), cuts=((0,),))),
])
def test_exact_local_default_preserves_explicit_quantum_methods(game, resource):
    task = AnalysisTask(game(), resource)
    assert {"seesaw", "state_sdp"} <= set(task.capabilities())
    result = _exact(task)
    assert isinstance(result.witness, tuple) and all(isinstance(row, tuple) for row in result.witness)
    assert task.evaluate(result.witness).guarantee == "exact_witness"
    with pytest.raises(ValueError, match="strategies; limit"):
        task.solve(max_strategies=1)


CHAIN = ((1, 0), (2, 1))
TRIANGLE = (*CHAIN, (0, 2))


@pytest.mark.parametrize("resource", [
    _resource(None, edges=()),
    _resource(None, edges=((2,), (1,), (1,))),
    _resource((7, 1, 5), edges=CHAIN),
    _resource((1, 2, 3), edges=((2, 0, 1),), cuts=((0, 2),)),
    _resource((3, 2, 3), edges=CHAIN, cuts=((1,),)),
    _resource((2, 2, 3), edges=TRIANGLE, cuts=((0,), (1,)), measurement_class="projective"),
])
def test_reduction_is_sourcewise_and_returns_a_factorized_network_witness(resource):
    task = AnalysisTask(ghz(), resource)
    assert task.capabilities() == ("local",)
    witness = _exact(task).witness
    assert isinstance(witness, QuantumNetworkStrategy) and witness.network == resource.network
    assert witness.dimensions == (1, 1, 1)
    assert len(witness.sources) == len(resource.network.sources)
    with pytest.raises(TypeError):
        task.evaluate(witness.as_strategy())


def _unavailable(task):
    assert "local" not in task.capabilities()
    with pytest.raises(NotImplementedError):
        task.solve()
    with pytest.raises(NotImplementedError):
        task.solve(method="local")


@pytest.mark.parametrize("resource", [
    _resource((2, 2)),
    _resource((2, 4), cuts=((0,),)),
    _resource((3, 3), cuts=((1,),)),
    _resource(None, cuts=((1,),)),
    _resource((1, 2), fixed_state=FixedState(np.eye(2)/2, (1, 2))),
    _resource((2, 2), cuts=((0,),), fixed_state=FixedState(np.eye(4)/4, (2, 2))),
])
def test_no_unproved_global_reduction_or_numerical_fixed_state(resource):
    _unavailable(AnalysisTask(chsh(), resource))


@pytest.mark.parametrize("resource", [
    _resource(None, edges=CHAIN, cuts=((1,),)),
    _resource((2, 2, 3), edges=TRIANGLE, cuts=((0,),)),  # BC is untested.
    _resource((2, 2, 2), edges=((0, 1, 2),), cuts=((0,), (1,), (2,))),
    _resource((2, 4, 1), edges=CHAIN, cuts=((1,),)),
])
def test_one_unsupported_source_prevents_network_reduction(resource):
    _unavailable(AnalysisTask(ghz(), resource))


@pytest.mark.parametrize("network", [False, True])
def test_ppt_on_a_spectator_leaves_a_concrete_bell_violation(network):
    scenario = Scenario((2, 2, 1), (2, 2, 1))
    game = Game.from_rule(scenario, lambda x, a: (a[0] ^ a[1]) == x[0] * x[1])
    spec = _resource((2, 2, 1), edges=((0, 1, 2),) if network else None, cuts=((2,),))
    spectator = AnalysisTask(game, spec)
    _unavailable(spectator)
    bell = chsh_strategy()
    measurements = (*bell.measurements, ((np.ones((1, 1)),),))
    if network:
        source = QuantumSource(bell.state, (2, 2, 1))
        strategy = QuantumNetworkStrategy(spec.network, (source,), measurements)
    else:
        strategy = QuantumStrategy(bell.state, measurements)
    assert spectator.evaluate(strategy).value > 0.85
    separated = AnalysisTask(game, replace(spec, ppt_cuts=((0, 2),)))
    _exact(separated)
    with pytest.raises(ValueError, match="PPT"):
        separated.evaluate(strategy)


@pytest.mark.parametrize("edges", [None, ((2, 0, 1),)])
def test_serialized_task_and_cli_keep_the_original_cut_and_witness(tmp_path, capsys, edges):
    task = AnalysisTask(ghz(), _resource((1, 2, 3), edges=edges, cuts=((0, 2),)))
    path = tmp_path / "task.json"
    dump_task(task, path)
    assert load_task(path) == task
    main(["task", "--file", str(path), "--witness"])
    data = json.loads(capsys.readouterr().out)
    assert data["resource"] == resource_to_dict(task.resource)
    assert "local" in data["cli_methods"]
    result = data["result"]
    assert result["guarantee"] == "exact" and result["value"] == "3/4"
    assert result["diagnostics"]["value_rule"] == task.solve().diagnostics["value_rule"]
    witness = result["witness"] if edges is None else quantum_from_dict(result["witness"])
    assert task.evaluate(witness).value == Fraction(3, 4)
