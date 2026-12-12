"""Inequalities on shared classical views, including imperfect parities and late questions."""
from dataclasses import replace
from fractions import Fraction as F
from itertools import product
import json

import pytest

from nonlocalgames import Scenario
from nonlocalgames.analysis.parity import ParityBudgetExceeded, ParityLimits
from nonlocalgames.networks import RationalBehavior
from nonlocalgames.protocols import WiringArena, WiringTarget
from nonlocalgames.protocols.cycle_parity import cycle_parity_target
from nonlocalgames.protocols.examples import bit_exchange_target, inconsistent_alice_target
from nonlocalgames.protocols.parity_search import find_wiring_parity
from nonlocalgames.protocols.serialization import target_id
from nonlocalgames.protocols.wiring_parity import (
    WiringParityCertificate, WiringParityTest, verify_wiring_parity,
)


def _cycles(target):
    conditions = []
    for route in target.arena.routes:
        active = tuple(i for i, j in enumerate(route) if i != j)
        conditions.append(WiringParityTest(route, (0, 0, 0), active, int(len(active) == 2)))
    return WiringParityCertificate(target_id(target), tuple(conditions))


@pytest.mark.parametrize("error", [F(0), F(1, 10), F(1, 5)-F(1, 2**120)])
def test_direct_cycle_witness_and_discovery_match_without_sharing_search_code(error, monkeypatch):
    from nonlocalgames.protocols import parity_search

    target = cycle_parity_target(error)
    found = find_wiring_parity(target)
    assert found.truth == "disproved" and found.total_error == 5*error
    assert len(found.errors) == len(found.certificate.tests) == 5

    def no_search(*a, **kwargs):
        pytest.fail("Verifier invoked parity discovery")

    monkeypatch.setattr(parity_search, "find_parity_obstruction", no_search)
    monkeypatch.setattr(parity_search, "_walsh", no_search)
    assert verify_wiring_parity(target, json.loads(json.dumps(found.certificate.to_dict()))) == found
    explicit = verify_wiring_parity(target, _cycles(target))
    assert explicit.errors == (error,)*5


@pytest.mark.parametrize("error", [F(1, 5), F(1, 5)+F(1, 2**120), F(1, 4), F(1, 2), F(1)])
def test_nonviolating_parities_are_inconclusive(error):
    target = cycle_parity_target(error)
    result = find_wiring_parity(target)
    assert result.truth == "unknown" and result.total_error is None and not result.certificate
    with pytest.raises(ValueError, match="strictly"):
        verify_wiring_parity(target, _cycles(target))


def _chsh(error):
    s = Scenario((2, 2), (2, 2))
    route = (1, 0)
    arena = WiringArena(s, (route,))
    values = tuple((1-error if a ^ b == x*y else error)/2
                   for (x, y), (a, b) in product(s.inputs, s.outputs))
    return WiringTarget(arena, {route: RationalBehavior(s, values)})


def test_late_questions_are_distinct_local_variables():
    pr = _chsh(F(1, 8))
    violation = find_wiring_parity(pr)
    assert violation.truth == "disproved" and violation.total_error == F(1, 2)
    assert {t.questions for t in violation.certificate.tests} == set(pr.arena.scenario.inputs)
    assert find_wiring_parity(_chsh(F(1, 4))).truth == "unknown"
    # Two different questions at the same port do not cancel.
    a, b = (WiringParityTest((1, 0), (x, 1), (0, 1), x) for x in range(2))
    with pytest.raises(ValueError, match="shared local views"):
        verify_wiring_parity(pr, WiringParityCertificate(target_id(pr), (a, b)))


def test_shared_copy_control_and_nonbinary_scope():
    assert find_wiring_parity(bit_exchange_target()).truth == "unknown"
    with pytest.raises(ValueError, match="binary"):
        find_wiring_parity(inconsistent_alice_target())


def test_wrong_sender_cannot_cancel_even_with_same_party_and_question():
    target = cycle_parity_target()
    proof = _cycles(target)
    pair = next(t for t in proof.tests if t.parity)
    other = next(t for t in proof.tests if not t.parity)
    # Same receivers and inputs, but at least one sender changes across routes.
    wrong = replace(other, receivers=pair.receivers)
    with pytest.raises(ValueError, match="shared local views"):
        verify_wiring_parity(target, replace(proof, tests=(pair, wrong)))


def test_context_bindings_and_claimed_losses_cannot_be_forged():
    target = cycle_parity_target("1/10")
    raw = _cycles(target).to_dict()
    with pytest.raises(TypeError):
        verify_wiring_parity(target, WiringParityCertificate(target_id(target), (None,)))
    for change in ({"schema": "other"}, {"resource": "quantum_finite"},
                   {"total_error": "0"}, {"tests": []}, {"tests": raw["tests"][:1]*2}):
        with pytest.raises(ValueError):
            verify_wiring_parity(target, {**raw, **change})
    for change in ({"parity": True}, {"receivers": [1, 1]}, {"receivers": [2, 1]},
                   {"route": [0, 1, 2]}, {"route": [False, 2, 1]},
                   {"questions": [0, 0, 1]}, {"error": "0"}):
        tests = [{**raw["tests"][0], **change}, *raw["tests"][1:]]
        with pytest.raises(ValueError):
            verify_wiring_parity(target, {**raw, "tests": tests})
    changed = cycle_parity_target("1/4")
    with pytest.raises(ValueError, match="target"):
        verify_wiring_parity(changed, raw)
    with pytest.raises(ValueError, match="strictly"):
        verify_wiring_parity(changed, dict(raw, target_id=target_id(changed)))


def test_budget_refusal_never_yields_a_decision():
    target = cycle_parity_target("1/10")
    proof = _cycles(target)
    for limits in (ParityLimits(max_equations=4), ParityLimits(max_cells=39),
                   ParityLimits(max_variables=5)):
        with pytest.raises(ParityBudgetExceeded):
            find_wiring_parity(target, limits=limits)
        with pytest.raises(ParityBudgetExceeded):
            verify_wiring_parity(target, proof.to_dict(), limits=limits)
    with pytest.raises(ValueError):
        verify_wiring_parity(target, proof.to_dict(), max_bytes=20)
    for limits in (ParityLimits(max_states=1), ParityLimits(max_transitions=1)):
        with pytest.raises(ParityBudgetExceeded):
            find_wiring_parity(target, limits=limits)
        assert verify_wiring_parity(target, proof, limits=limits).total_error == F(1, 2)
