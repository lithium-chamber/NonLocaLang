"""Adversarial replay of supplied five-route sign calibrations and obstructions."""
from contextlib import contextmanager
from fractions import Fraction
import json

import pytest

from nonlocalgames.protocols import calibration_replay, five_route_calibration as producer
from nonlocalgames.protocols.calibration_replay import verify_five_route_calibration as verify
from nonlocalgames.protocols.fermion_reference import reference_target
from nonlocalgames.protocols.quadratic import Quadratic
from nonlocalgames.protocols.quadratic_behavior import QuadraticBehavior, QuadraticWiringTarget


ORDINARY = "ordinary_tensor"
GAUGE = {"receiver": 1, "incoming_sender": 1, "question": 0}


def _case(target):
    result = producer.assess_five_route_calibration(target, statistics=ORDINARY)
    return target, json.loads(json.dumps(result.to_dict()))


@pytest.fixture(scope="module")
def ordinary():
    return _case(reference_target(statistics=ORDINARY))


@pytest.fixture(scope="module")
def parity():
    return _case(reference_target())


@pytest.fixture(scope="module")
def unmatched(ordinary):
    target, _ = ordinary
    s = target.arena.scenario
    branches = dict(zip(target.arena.routes, target.behaviors, strict=True))
    p = Quadratic(0, Fraction(1, 3))
    row = {(0, 0, 0): p, (3, 0, 0): 1-p}
    branches[1, 0, 2] = QuadraticBehavior(s, (row.get(a, Quadratic(0))
                                              for _ in s.inputs for a in s.outputs))
    return _case(QuadraticWiringTarget(target.arena, branches))


@contextmanager
def _forged(case):
    target, report = case
    changed = json.loads(json.dumps(report))
    yield changed
    with pytest.raises((TypeError, ValueError)):
        verify(target, changed, statistics=ORDINARY)


def test_replay_all_decisions_without_calibration_search(ordinary, parity, unmatched, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Replayed by running the calibration solver")

    for module in (producer, calibration_replay):
        for name in ("assess_five_route_calibration", "_solve"):
            monkeypatch.setattr(module, name, forbidden, raising=False)
    for target, report in (ordinary, parity, unmatched):
        result = verify(target, report, statistics=ORDINARY)
        assert isinstance(result, producer.FiveRouteCalibration)
        assert result.to_dict() == report


def test_equivalent_witnesses_and_reordered_parity_proof(ordinary, parity):
    target, report = ordinary
    # Bob's Z setting on a returned port is unbiased. A swap here is invisible.
    changed = json.loads(json.dumps(report))
    changed["swap_sign_labels"].append(GAUGE)
    next(r for r in changed["by_route"] if r["route"][1] == 1)["swap_sign_labels"].append(GAUGE)
    assert verify(target, changed, statistics=ORDINARY).to_dict() == changed
    target, report = parity
    changed = json.loads(json.dumps(report))
    equations = changed["conflict"]["equations"]
    equations.reverse()
    changed["by_route"].reverse()
    for eq in equations:
        eq["contexts"].reverse()
    assert verify(target, changed, statistics=ORDINARY).to_dict() == changed


def test_bind_report_to_requested_statistics_target_and_family(ordinary, parity):
    target, report = ordinary
    # The two encodings predict identical tables, but make different physical assumptions.
    with pytest.raises(ValueError):
        verify(target, report, statistics="fermionic_even_pair")
    for key, value in (("schema", "other"), ("family", "general"), ("compatible", 1),
                       ("statistics", "fermionic_even_pair"), ("extra", None),
                       ("target_id", parity[1]["target_id"]), ("swap_sign_labels", None),
                       ("conflict", parity[1]["conflict"])):
        with _forged(ordinary) as data:
            data[key] = value
    with pytest.raises(ValueError):
        verify(target, report, statistics=ORDINARY, max_bytes=10)
    with pytest.raises(ValueError):
        verify(target, report, statistics=ORDINARY, max_scalar_bits=2)


def test_check_joint_and_individual_witnesses_and_route_coverage(ordinary, parity, unmatched):
    # Bob's other setting on the same port *is* observable.
    for swaps in ([dict(GAUGE, question=1)], [GAUGE, GAUGE], [dict(GAUGE, question=False)]):
        with _forged(ordinary) as data:
            data["swap_sign_labels"] = swaps
    with _forged(ordinary) as data:
        data["by_route"].pop()
    with _forged(ordinary) as data:
        data["by_route"][0] = data["by_route"][1]
    with _forged(ordinary) as data:
        data["by_route"][0]["route"][0] = False
    with _forged(ordinary) as data:
        data["by_route"][0]["swap_sign_labels"] = [GAUGE]  # not a view on this route
    for wrong in (None, []):
        with _forged(parity) as data:
            next(r for r in data["by_route"] if r["swap_sign_labels"])["swap_sign_labels"] = wrong
    with _forged(unmatched) as data:
        next(r for r in data["by_route"] if r["swap_sign_labels"] is None)["swap_sign_labels"] = []


def test_null_route_when_each_row_matches_but_no_one_assignment_fits(ordinary):
    # Change Bob's sign on just one joint input. This preserves nonsignalling
    # but is not a function of his own question and incoming sender.
    target, _ = ordinary
    branches = dict(zip(target.arena.routes, target.behaviors, strict=True))
    route, s = (1, 2, 0), target.arena.scenario
    entries = list(branches[route].probabilities)
    start = 64 * s.input_index((0, 1, 1))
    entries[start:start+64] = [
        entries[start + s.output_index((a, (0, 2, 1, 3)[b], c))] for a, b, c in s.outputs]
    branches[route] = QuadraticBehavior(s, entries)
    altered, report = _case(QuadraticWiringTarget(target.arena, branches))
    assert report["conflict"]["kind"] == "inconsistent_parities"
    result = verify(altered, report, statistics=ORDINARY)
    assert [r.route for r in result.by_route if r.swap_sign_labels is None] == [route]


def test_row_implication_and_xor_contradiction_are_both_required(parity, unmatched):
    with _forged(parity) as data:
        # Still sums to 0 = 1, but two of the row implications are false.
        for eq in data["conflict"]["equations"][:2]:
            eq["parity"] ^= 1
    with _forged(parity) as data:
        data["conflict"]["equations"].pop()
    with _forged(parity) as data:
        equations = data["conflict"]["equations"]
        equations.extend([equations[0]] * 2)  # unchanged XOR, duplicated constraint
    with _forged(parity) as data:
        eq = data["conflict"]["equations"][0]
        eq["parity"] = bool(eq["parity"])
    with _forged(parity) as data:
        data["conflict"]["equations"][0]["contexts"][0]["route"] = [0, 2, 1]
    with _forged(parity) as data:
        data["conflict"] = unmatched[1]["conflict"]
    with _forged(unmatched) as data:
        data["conflict"]["route"] = [0, 2, 1]  # unchanged branch


def test_equal_view_conflict_is_separate_and_exact(parity, unmatched):
    key = "equal_view_marginal_conflict"
    assert unmatched[1][key]["first_probability"] == ["0", "1/3"]
    target, report = unmatched
    changed = json.loads(json.dumps(report))
    event = changed[key]
    for suffix in ("route", "probability"):
        first, second = "first_" + suffix, "second_" + suffix
        event[first], event[second] = event[second], event[first]
    assert verify(target, changed, statistics=ORDINARY).to_dict() == changed
    with _forged(unmatched) as data:
        data[key] = None
    with _forged(parity) as data:
        data[key] = unmatched[1][key]
    for field, value in (("first_probability", ["0", "2/6"]),
                         ("first_probability", ["0", "1/4"]),
                         ("second_probability", ["1/4", "1/1000000000000000000000"]),
                         ("receiver", False), ("incoming_sender", 2)):
        with _forged(unmatched) as data:
            data[key][field] = value
