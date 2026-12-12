"""Exact readout certificates checked against independent physical state probes."""
from dataclasses import FrozenInstanceError
from fractions import Fraction as F
from itertools import combinations

import pytest
import sympy as sp

from nonlocalgames.identifiability import (
    Ambiguity, ReadoutTask, Recovery, decide_identifiability, verify_identifiability,
)
from nonlocalgames.quantum.exact import ExactBudget, ExactBudgetExceeded, RationalMatrix
from nonlocalgames.quantum.exact.algebra import trace_product


_HALF = F(1, 2)
_Z0 = RationalMatrix([[1, 0], [0, 0]])
_Z1 = RationalMatrix([[0, 0], [0, 1]])
_X_PLUS = RationalMatrix([[_HALF, _HALF], [_HALF, _HALF]])
_MIXED = RationalMatrix([[_HALF, 0], [0, _HALF]])
_Y = RationalMatrix([[0, 0], [0, 0]], [[0, -1], [1, 0]])
_Y_PLUS = RationalMatrix(_MIXED.real, [[0, -_HALF], [_HALF, 0]])
_Y_MINUS = RationalMatrix(_MIXED.real, [[0, _HALF], [-_HALF, 0]])
_NOISY_X = RationalMatrix([[_HALF, F(1, 4)], [F(1, 4), _HALF]])
_NOISY_Y = RationalMatrix([["1/3", 0], [0, "1/3"]], [[0, "-1/5"], ["1/5", 0]])
_SIGNED = RationalMatrix([["-10/7", "1/28"], ["1/28", "-10/7"]], _Y_PLUS.imag)
_INVALID = (TypeError, ValueError)


def _matrix(m):
    return sp.Matrix(m.real) + sp.I * sp.Matrix(m.imag)


def _read(state, observable):
    value, imaginary = trace_product(state, observable)
    assert imaginary == 0
    return value


def _check(task, expected):
    result = decide_identifiability(task)
    assert result.identifiable is expected
    proof = result.certificate
    checked = verify_identifiability(task, proof)
    assert checked.task_id == result.task_id
    assert checked.identifiable is expected
    if expected:
        assert isinstance(proof, Recovery)
        assert checked.common_probabilities is checked.target_values is None
        assert isinstance(proof.offset, F) and all(isinstance(c, F) for c in proof.coefficients)
        reconstructed = proof.offset * sp.eye(task.target.dimension)
        for c, effect in zip(proof.coefficients, task.effects, strict=True):
            reconstructed += c * _matrix(effect)
        assert reconstructed == _matrix(task.target)
    else:
        assert isinstance(proof, Ambiguity)
        for state in (proof.first, proof.second):
            rho = _matrix(state)
            assert rho.is_hermitian and rho.trace() == 1
            assert rho.is_positive_semidefinite
        assert checked.common_probabilities == tuple(_read(proof.first, e) for e in task.effects)
        assert checked.common_probabilities == tuple(_read(proof.second, e) for e in task.effects)
        assert checked.target_values == (_read(proof.first, task.target), _read(proof.second, task.target))
        assert checked.target_values[0] != checked.target_values[1]
    return result


def test_affine_reconstruction_from_two_noncommuting_noisy_effects():
    task = ReadoutTask(_SIGNED, (_NOISY_Y, _NOISY_X))
    result = _check(task, True)
    proof = result.certificate
    assert proof == Recovery(F(-7, 3), (F(5, 2), F(1, 7)))
    assert proof.recover((F(8, 15), _HALF)) == F(-13, 14)
    for state in (_Y_PLUS, _Y_MINUS, _Z0, _X_PLUS, _MIXED):
        probabilities = tuple(_read(state, e) for e in task.effects)
        assert proof.recover(probabilities) == _read(state, task.target)
    assert sum(_read(_Y_PLUS, e) for e in task.effects) > 1
    reordered = ReadoutTask(task.target, task.effects[::-1])
    assert _check(reordered, True).task_id != result.task_id
    with pytest.raises(_INVALID):
        verify_identifiability(reordered, proof)
    with pytest.raises(FrozenInstanceError):
        task.effects = ()


def test_trace_alone_overcomplete_readouts_and_alternative_certificates():
    assert _check(ReadoutTask(_MIXED, ()), True).certificate.recover(()) == _HALF
    assert _check(ReadoutTask(RationalMatrix([[-17]]), ()), True).certificate.recover(()) == -17
    _check(ReadoutTask(_Y, ()), False)
    task = ReadoutTask(_Z0, (_Z0, _Z1, _Z0, _MIXED))
    _check(task, True)
    for proof in (Recovery(F(1), (F(0), F(-1), F(0), F(0))),
                  Recovery(F(0), (_HALF, F(0), _HALF, F(0)))):
        assert verify_identifiability(task, proof).identifiable


def test_imaginary_null_direction_and_independent_counterexample():
    task = ReadoutTask(_Y, (_Z0, _NOISY_X, _Z1))
    _check(task, False)
    pair = Ambiguity(_Y_PLUS, _Y_MINUS)
    assert not verify_identifiability(task, pair).identifiable
    assert not verify_identifiability(task, Ambiguity(pair.second, pair.first)).identifiable
    for changed in (ReadoutTask(_Z1, task.effects), ReadoutTask(_Y, (*task.effects, _NOISY_Y))):
        with pytest.raises(_INVALID):
            verify_identifiability(changed, pair)


def test_population_and_phase_must_cancel_in_the_ambiguity():
    # Reading this effect fixes p0/2 + Im(rho_10)/2 + 1/4. Any ambiguity
    # in p0 must trade an equal and opposite amount of imaginary coherence.
    mixed_axis = RationalMatrix([["3/4", 0], [0, "1/4"]], [[0, "-1/4"], ["1/4", 0]])
    pair = _check(ReadoutTask(_Z0, (mixed_axis,)), False).certificate
    a, b = pair.first, pair.second
    assert a.real[0][0] - b.real[0][0] == b.imag[1][0] - a.imag[1][0] != 0
    _check(ReadoutTask(_Z0, (mixed_axis, _NOISY_Y)), True)


def test_tiny_exact_signal_changes_the_verdict():
    delta = F(1, 2**180)
    effect = RationalMatrix(_MIXED.real, [[0, -delta], [delta, 0]])
    _check(ReadoutTask(_Y, (_MIXED,)), False)
    task = ReadoutTask(_Y, (effect,))
    proof = _check(task, True).certificate
    assert proof.coefficients == (1 / delta,)
    assert proof.recover((_HALF + delta,)) == 1
    with pytest.raises(_INVALID):
        verify_identifiability(task, Recovery(proof.offset + delta, proof.coefficients))


def _qutrit_probes():
    # Nine projectors onto basis states and two relative phases per basis pair.
    def grid(m, part):
        return [[F(part(v)) for v in row] for row in m.tolist()]

    basis = [sp.eye(3).col(j) for j in range(3)]
    projectors = [v * v.H for v in basis]
    for u, v in combinations(basis, 2):
        for phase in (1, sp.I):
            ket = u + phase * v
            projectors.append(ket * ket.H / 2)
    return tuple(RationalMatrix(grid(m, sp.re), grid(m, sp.im)) for m in projectors)


def test_qutrit_decisions_against_full_physical_probe_rank():
    probes = _qutrit_probes()
    responses = sp.Matrix([[_read(state, effect) for effect in probes] for state in probes])
    assert responses.rank() == 9
    # The rows are physical states. Comparing ranks of sampled affine functions
    # avoids choosing a coordinate convention for Hermitian matrices.
    for indices in ((0, 3, 1, 7, 2), (8, 7, 8, 1, 0, 5), (2, 5, 1, 4, 7, 8, 6, 3)):
        effects = tuple(probes[i] for i in indices)
        observed = sp.ones(9, 1).row_join(responses[:, indices])
        rank = observed.rank()
        for target in (probes[4], probes[2], probes[7]):
            column = sp.Matrix([_read(state, target) for state in probes])
            expected = observed.row_join(column).rank() == rank
            _check(ReadoutTask(target, effects), expected)


@pytest.mark.parametrize("first,second", [
    (_Y_PLUS, _Y_PLUS), (_MIXED, _X_PLUS), (_Y_PLUS, _Z0), (_Y_PLUS, RationalMatrix([[1]])),
    (_Y_PLUS, RationalMatrix([[_HALF, 0], [0, 1]])),
    (_Y_PLUS, RationalMatrix([[_HALF, 1], [1, _HALF]])),
    (_Y_PLUS, RationalMatrix([[_HALF, 1], [0, _HALF]])),
])
def test_reject_false_or_nonphysical_ambiguity(first, second):
    task = ReadoutTask(_Y, (_Z0,))
    with pytest.raises(_INVALID):
        verify_identifiability(task, Ambiguity(first, second))


@pytest.mark.parametrize("offset,coefficients", [
    (F(0), ()), (F(0), (F(1), F(0))), (F(1), (F(1),)),
    (0.0, (F(1),)), (F(0), (True,)), (F(0), (1.0,)),
])
def test_reject_invalid_recovery(offset, coefficients):
    with pytest.raises(_INVALID):
        verify_identifiability(ReadoutTask(_Z0, (_Z0,)), Recovery(offset, coefficients))


@pytest.mark.parametrize("probabilities", [(), (F(1), F(0)), (True,), (0.5,), (F(-1, 5),), (F(6, 5),),
                                           "1", {0: 1}, {F(0)}])
def test_recovery_requires_one_exact_probability_per_effect(probabilities):
    with pytest.raises(_INVALID):
        Recovery(F(0), (F(1),)).recover(probabilities)


@pytest.mark.parametrize("target,effects", [
    (RationalMatrix([[0, 1], [0, 0]]), ()),
    (_Y, (RationalMatrix([[1]]),)),
    (_Y, (RationalMatrix([[0, 1], [0, 0]]),)),
    (_Y, (RationalMatrix([["1/3", "1/2"], ["1/2", "1/3"]]),)),
    (_Y, (RationalMatrix([["2/3", "1/2"], ["1/2", "2/3"]]),)),
    (_Y, (RationalMatrix([[1, 0], [0, 0]], [[0, 1], [-1, 0]]),)),
    (_Y, (None,)), (None, ()),
])
def test_reject_malformed_tasks_and_spectral_violations(target, effects):
    with pytest.raises(_INVALID):
        decide_identifiability(ReadoutTask(target, effects))


def test_algebraically_correct_recovery_still_requires_a_physical_effect():
    with pytest.raises(ValueError):
        verify_identifiability(ReadoutTask(_Y, (_Y,)), Recovery(F(0), (F(1),)))


def test_exact_size_limits_on_discovery_and_verification():
    task = ReadoutTask(_SIGNED, (_NOISY_Y, _NOISY_X))
    fits = ExactBudget(max_events=2, max_matrix_entries=12, max_joint_dimension=2, max_psd_size=4)
    proof = decide_identifiability(task, budget=fits).certificate
    assert verify_identifiability(task, proof, budget=fits).identifiable
    for limit in (ExactBudget(max_events=1), ExactBudget(max_matrix_entries=11),
                  ExactBudget(max_joint_dimension=1), ExactBudget(max_psd_size=3),
                  ExactBudget(max_scalar_bits=3)):
        with pytest.raises(ExactBudgetExceeded):
            decide_identifiability(task, budget=limit)
        with pytest.raises(ExactBudgetExceeded):
            verify_identifiability(task, proof, budget=limit)
    with pytest.raises(ExactBudgetExceeded):
        proof.recover((_HALF, _HALF), budget=ExactBudget(max_events=1))
    with pytest.raises(ExactBudgetExceeded):
        decide_identifiability(task, max_updates=1)


@pytest.mark.parametrize("limit", [False, True, 0, -1, 1.0])
def test_invalid_elimination_limit(limit):
    with pytest.raises(_INVALID):
        decide_identifiability(ReadoutTask(_SIGNED, (_NOISY_Y, _NOISY_X)), max_updates=limit)
