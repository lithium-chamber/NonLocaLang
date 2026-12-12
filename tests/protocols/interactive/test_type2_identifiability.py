"""Relate certified operator identifiability to the trusted two-bit replay."""
from fractions import Fraction as F

import pytest

from nonlocalgames.identifiability import decide_identifiability, verify_identifiability
from nonlocalgames.protocols.interactive import type2_diagnostics as type2
from nonlocalgames.quantum.exact import ExactBudget, ExactBudgetExceeded, RationalMatrix
from nonlocalgames.quantum.exact.algebra import trace_product


def _task(calibrated):
    n = 96 if calibrated else 64
    budget = ExactBudget(max_events=n, max_matrix_entries=(1+n)*256)
    task = type2.type2_readout_task(3, 1, calibrated=calibrated, budget=budget)
    assert len(task.effects) == n and task.target == type2.type2_preparation(3, 1)
    return task


def _observations(state):
    report = type2.diagnose_type2(state, mask=3, parity=1)
    r = report.readouts
    tables = (r.zz, r.hh, r.zh, r.hz, r.parity_x, r.parity_y)
    return tuple(p for table in tables for row in table for p in row), report.trusted_fidelity


def test_computed_ambiguity_survives_independent_two_prover_replay():
    task = _task(False)
    result = decide_identifiability(task)
    checked = verify_identifiability(task, result.certificate)
    assert not result.identifiable and not checked.identifiable
    left, right = checked.certificate.first, checked.certificate.second
    a, overlap_a = _observations(left)
    b, overlap_b = _observations(right)
    assert a[:64] == b[:64] == checked.common_probabilities
    assert checked.target_values == (overlap_a, overlap_b)
    assert a[64:] != b[64:] and overlap_a != overlap_b


def _asymmetric_state():
    # In Bob ⊗ Alice order, |11> + (2+i)|22> + 3i|12> + 4|03>, squared norm 31.
    amplitudes = [(0, 0)] * 16
    amplitudes[5], amplitudes[10], amplitudes[6], amplitudes[3] = (1, 0), (2, 1), (0, 3), (4, 0)
    return RationalMatrix(
        [[F(a*c+b*d, 31) for c, d in amplitudes] for a, b in amplitudes],
        [[F(b*c-a*d, 31) for c, d in amplitudes] for a, b in amplitudes])


def test_calibrated_recovery_on_ambiguous_pair_and_asymmetric_complex_state():
    task = _task(True)
    result = decide_identifiability(task)
    checked = verify_identifiability(task, result.certificate)
    assert result.identifiable and checked.identifiable
    low, high = type2.type2_ambiguity_pair(3, 1)
    asymmetric = _asymmetric_state()
    for state, expected in ((low, F(7, 10)), (high, F(4, 5)), (asymmetric, F(5, 31))):
        cells, overlap = _observations(state)
        assert checked.certificate.recover(cells) == overlap == expected
        if state is asymmetric:
            # Every setting is conditional and Bob varies fastest in the recorded cells.
            assert tuple(trace_product(e, state) for e in task.effects) == tuple((p, 0) for p in cells)


@pytest.mark.parametrize("calibrated,n", [(False, 64), (True, 96)])
def test_size_guards_precede_matrix_construction(monkeypatch, calibrated, n):
    def forbidden(*args, **kwargs):
        pytest.fail("Matrix built before checking the whole readout size")

    monkeypatch.setattr(type2, "RationalMatrix", forbidden)
    for budget in (ExactBudget(max_joint_dimension=15), ExactBudget(max_events=n-1),
                   ExactBudget(max_matrix_entries=(1+n)*256-1)):
        with pytest.raises(ExactBudgetExceeded):
            type2.type2_readout_task(3, 1, calibrated=calibrated, budget=budget)


def test_target_requires_a_sector_and_explicit_boolean_calibration_flag():
    with pytest.raises(ValueError):
        type2.type2_readout_task(None, None)
    with pytest.raises(TypeError):
        type2.type2_readout_task(1, 0, calibrated=1)
