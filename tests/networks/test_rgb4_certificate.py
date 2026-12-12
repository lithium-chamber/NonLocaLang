"""Recheck RGB4 exclusions against the full classical triangle task."""
from dataclasses import replace
from fractions import Fraction as F
from hashlib import sha256
import json

import pytest

from nonlocalgames import NetworkCompatibilityTask, ResourceSpec, Scenario
from nonlocalgames.core.compatibility_serialization import (
    compatibility_from_dict, compatibility_id, compatibility_to_dict,
)
from nonlocalgames.core.identity import canonical_json
from nonlocalgames.networks import (
    RGB4_NETWORK, RGB4_SCENARIO, RationalBehavior, SourceNetwork, rgb4_behavior,
    rgb4_dephased_strategy, verify_rgb4_certificate,
)


METHOD = "rgb4_token_counting"
EVENTS = ((2, 2, 2), (1, 3, 0), (0, 1, 3), (3, 0, 1))
MARGIN = F(115125, 38614472)
EPSILON = F(1, 2**100)


def _task(behavior=None, *, network=RGB4_NETWORK, kind="local"):
    resource = ResourceSpec(kind, network=network, shared_randomness="forbidden")
    return NetworkCompatibilityTask(rgb4_behavior() if behavior is None else behavior, resource)


def _move(src, dst, mass=EPSILON):
    values = list(rgb4_behavior().probabilities)
    values[RGB4_SCENARIO.output_index(src)] -= mass
    values[RGB4_SCENARIO.output_index(dst)] += mass
    return _task(RationalBehavior(RGB4_SCENARIO, values))


def _document(task):
    return {"schema": "nonlocalgames.rgb4_token_counting.v1", "task_id": compatibility_id(task),
            "events": [{"outcomes": list(a),
                        "probability": str(task.behavior.probabilities[RGB4_SCENARIO.output_index(a)])}
                       for a in EVENTS]}


def _check_result(result, margin):
    assert result.method == METHOD
    assert result.status == ("incompatible" if margin > 0 else "not_ruled_out")
    assert (result.certificate is not None) == (margin > 0)
    assert result.guarantee == "exact_conditional_necessary_condition"
    assert result.resource == "classical_independent_sources"
    assert result.checks > 0 and result.assumptions
    for key, value in (("margin", margin), ("lhs", F(1, 8)), ("rhs", F(1, 8)-margin)):
        assert type(result.diagnostics[key]) is F and result.diagnostics[key] == value


def test_replay_both_forms_after_task_round_trip():
    task = _task()
    assert METHOD in task.capabilities()
    assert task.check(method="triangle_finner").status == "not_ruled_out"
    result = task.check(method=METHOD)
    _check_result(result, MARGIN)
    body = compatibility_to_dict(task)
    digest = sha256(canonical_json(body).encode()).hexdigest()
    assert compatibility_id(task) == body["schema"] + ":" + digest
    restored = compatibility_from_dict(json.loads(json.dumps(body)))
    raw = json.loads(json.dumps(result.certificate.to_dict()))
    assert raw == _document(restored)
    for proof in (result.certificate, raw):
        checked = verify_rgb4_certificate(restored, proof, max_entries=64)
        _check_result(checked, MARGIN)
        assert checked.certificate.to_dict() == raw


@pytest.mark.parametrize("margin", [EPSILON, F(0), -EPSILON])
def test_asymmetric_refinement_at_the_exact_boundary(margin):
    # Only the first cyclic event changes. The fair-token coarse law is unchanged.
    task = _move((2, 3, 0), (1, 3, 0), MARGIN-margin)
    assert METHOD in task.capabilities()
    _check_result(task.check(method=METHOD), margin)
    if margin > 0:
        _check_result(verify_rgb4_certificate(task, _document(task)), margin)
    else:
        with pytest.raises(ValueError):
            verify_rgb4_certificate(task, _document(task))


def test_dephased_classical_control_remains_inconclusive_for_this_rule():
    strategy = rgb4_dephased_strategy()
    task = _task(RationalBehavior(strategy.scenario, strategy.probabilities()))
    _check_result(task.check(method=METHOD), F(-316875, 38614472))
    with pytest.raises(ValueError):
        verify_rgb4_certificate(task, _document(task))


def test_reordered_sources_endpoints_and_unscored_cells_change_the_binding():
    task = _task()
    proof = task.check(method=METHOD).certificate
    for changed in (_task(network=SourceNetwork(3, RGB4_NETWORK.sources[::-1])),
                    _task(network=SourceNetwork(3, ((2, 1), (2, 0), (0, 1)))),
                    _move((1, 0, 3), (2, 0, 3))):
        fresh = _document(changed)
        assert fresh["events"] == proof.to_dict()["events"]
        assert fresh["task_id"] != compatibility_id(task)
        _check_result(verify_rgb4_certificate(changed, fresh), MARGIN)
        with pytest.raises(ValueError):
            verify_rgb4_certificate(changed, proof)


def test_correctly_rebound_events_alone_cannot_prove_an_out_of_scope_exclusion():
    # The last transfer changes two unscored cells, conserving the total
    # token count and the entire inequality while violating the coarse law.
    for task in (_task(kind="quantum_finite"), _task(network=SourceNetwork(3, ((0, 1, 2),))),
                 _task(network=SourceNetwork(3, RGB4_NETWORK.sources + ((1, 2),))),
                 _move((1, 0, 3), (3, 1, 0))):
        assert METHOD not in task.capabilities()
        with pytest.raises(NotImplementedError):
            task.check(method=METHOD)
        with pytest.raises((TypeError, ValueError)):
            verify_rgb4_certificate(task, _document(task))
    scenario = Scenario((1, 2, 1), (4, 4, 4))
    extra = _task(RationalBehavior(scenario, rgb4_behavior().probabilities * 2))
    assert METHOD not in extra.capabilities()
    with pytest.raises(NotImplementedError):
        extra.check(method=METHOD)


def test_wire_shape_labels_and_exact_probabilities():
    task = _task()
    raw = _document(task)
    events = raw["events"]
    # Cyclic events have equal probabilities here. Their labels and order still matter.
    for altered in (events[:-1], events + events[:1], [events[0], *events[:0:-1]],
                    [*events[:3], events[2]]):
        with pytest.raises(ValueError):
            verify_rgb4_certificate(task, dict(raw, events=altered))
    for edits in ({"schema": "other"}, {"task_id": "other"}, {"margin": str(MARGIN)}):
        with pytest.raises(ValueError):
            verify_rgb4_certificate(task, {**raw, **edits})
    for edits in ({"outcomes": [True, 3, 0]}, {"outcomes": [1, 3, False]},
                  {"outcomes": [1.0, 3, 0]}, {"extra": 0}, {"probability": "50/2704"},
                  {"probability": str(F(25, 1352)-EPSILON)}, {"probability": 0}):
        altered = _document(task)
        altered["events"][1].update(edits)
        with pytest.raises((TypeError, ValueError)):
            verify_rgb4_certificate(task, altered)


def test_typed_certificate_is_untrusted_even_when_the_sum_is_correct():
    task = _task()
    proof = task.check(method=METHOD).certificate
    a, b, c, d = proof.probabilities
    for probabilities in ((a, b, c), (a, b+EPSILON, c-EPSILON, d), (a, False, b+c, d)):
        with pytest.raises((TypeError, ValueError)):
            verify_rgb4_certificate(task, replace(proof, probabilities=probabilities))


def test_proof_and_unscored_behavior_entries_obey_replay_budgets():
    task = _move((1, 0, 3), (2, 0, 3))
    proof = task.check(method=METHOD).certificate
    for data in (proof, proof.to_dict()):
        for limits in ({"max_entries": 63}, {"max_scalar_bits": 50}, {"max_bytes": 10}):
            with pytest.raises(ValueError):
                verify_rgb4_certificate(task, data, **limits)
    with pytest.raises(ValueError):
        verify_rgb4_certificate(task, proof.to_dict(), max_scalar_chars=3)
    with pytest.raises(ValueError):
        task.check(method=METHOD, max_scalar_bits=50)


def test_joint_denominator_can_exceed_the_budget_on_individual_cells():
    # Preserve each coarse mass by changing only its fine split. The margin
    # has three coprime denominator factors, which never share an input cell.
    values = list(rgb4_behavior().probabilities)
    for event, other, denominator in zip(EVENTS[1:], ((2, 3, 0), (0, 2, 3), (3, 0, 2)),
                                         (2**31, 3**20, 5**14), strict=True):
        values[RGB4_SCENARIO.output_index(event)] = F(1, denominator)
        values[RGB4_SCENARIO.output_index(other)] = F(1, 8) - F(1, denominator)
    task = _task(RationalBehavior(RGB4_SCENARIO, values))
    result = task.check(method=METHOD, max_scalar_bits=64)
    assert result.margin > 0 and result.margin.denominator.bit_length() > 64
    assert verify_rgb4_certificate(task, result.certificate.to_dict(), max_scalar_bits=64) == result


def test_check_applies_input_limits_before_testing_coarse_masses(monkeypatch):
    from nonlocalgames.networks import rgb4, rgb4_certificate

    def unexpected(*args):
        pytest.fail("Coarse probabilities computed before checking the scalar budget")

    task = _move((1, 0, 3), (2, 0, 3))
    for module in (rgb4, rgb4_certificate):
        monkeypatch.setattr(module, "has_fair_token_law", unexpected)
    with pytest.raises(ValueError, match="max_bits"):
        task.check(method=METHOD, max_scalar_bits=50)
    assert task.check(method="triangle_finner").status == "not_ruled_out"
