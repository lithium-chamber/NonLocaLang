"""Exhaustive small POVM families and independent least-setting proof checks."""
from dataclasses import replace
from fractions import Fraction as F
from itertools import combinations

import pytest
import sympy as sp

from nonlocalgames.identifiability import (
    Ambiguity, LeastSettings, NoLeastSettings, ReadoutTask, Recovery,
    decide_identifiability, decide_least_settings, verify_least_settings,
)
from nonlocalgames.quantum.exact import ExactBudget, ExactBudgetExceeded, RationalMatrix
from nonlocalgames.quantum.exact.algebra import add, identity, scale, subtract


_I = identity(2)
_ZERO = scale(_I, 0)
_Z = (RationalMatrix([[1, 0], [0, 0]]), RationalMatrix([[0, 0], [0, 1]]))
_X = tuple(RationalMatrix([["1/2", x], [x, "1/2"]]) for x in (F(1, 2), F(-1, 2)))
_Y = tuple(RationalMatrix([["1/2", 0], [0, "1/2"]], [[0, -y], [y, 0]])
           for y in (F(1, 2), F(-1, 2)))
_SPLIT_X = (scale(_X[0], F(1, 3)), _X[1], scale(_X[0], F(2, 3)))
_XY = tuple(scale(e, F(1, 2)) for e in _X + _Y)
_TARGET = add(_X[0], scale(_Y[0], 2))
_INVALID = (TypeError, ValueError)


def _inputs(target, blocks):
    return ReadoutTask(target, tuple(e for block in blocks for e in block)), tuple(map(len, blocks))


def _matrix(m):
    return sp.Matrix(m.real) + sp.I * sp.Matrix(m.imag)


def _effects(blocks, indices):
    return tuple(_matrix(e) for i in indices for e in blocks[i])


def _sufficient_sets(target, blocks):
    # A spanning set of physical density matrices for qubit tomography.
    probes = tuple(map(_matrix, (*_Z, _X[0], _Y[0])))

    def column(m):
        return sp.Matrix([(rho * m).trace().expand() for rho in probes])

    target_column = column(_matrix(target))
    valid = set()
    for n in range(len(blocks) + 1):
        for indices in combinations(range(len(blocks)), n):
            data = sp.ones(4, 1)
            for effect in _effects(blocks, indices):
                data = data.row_join(column(effect))
            if data.rank() == data.row_join(target_column).rank():
                valid.add(indices)
    return valid


def _check_recovery(target, effects, proof):
    assert isinstance(proof, Recovery)
    reconstructed = sp.eye(2) * proof.offset
    for c, e in zip(proof.coefficients, effects, strict=True):
        reconstructed += c * e
    assert reconstructed == _matrix(target)


def _check_ambiguity(target, effects, proof):
    assert isinstance(proof, Ambiguity)
    a, b = _matrix(proof.first), _matrix(proof.second)
    assert a.trace() == b.trace() == 1 and a.is_positive_semidefinite and b.is_positive_semidefinite
    assert all(((a - b) * e).trace().expand() == 0 for e in effects)
    assert ((a - b) * _matrix(target)).trace().expand() != 0


@pytest.mark.parametrize("target,blocks,status", [
    (_I, (), "least"),
    (_ZERO, (_Z, _Y, (_I,)), "least"),
    (_Y[0], (), "insufficient"),
    (_Y[0], (_X, _Z, _SPLIT_X), "insufficient"),
    (_TARGET, (_Z, _SPLIT_X, (_I,), _Y, _Z), "least"),
    (_X[0], (_Z, _SPLIT_X, _Z), "least"),
    (_Y[0], (_Y, _Y), "no_least"),
    (_TARGET, (_X, _Y, _X), "no_least"),
    (_TARGET, (_XY, _X, _Y), "no_least"),
])
def test_exhaustive_subset_oracle_and_full_certificate(target, blocks, status):
    valid = _sufficient_sets(target, blocks)
    indices = tuple(range(len(blocks)))
    intersection = tuple(i for i in indices if all(i in s for s in valid))
    expected = "insufficient" if not valid else "least" if intersection in valid else "no_least"
    task, sizes = _inputs(target, blocks)
    result = decide_least_settings(task, sizes)
    proof = result.certificate
    checked = verify_least_settings(task, sizes, proof)
    assert checked.status == result.status == expected == status
    assert checked.task_id == result.task_id
    if status == "insufficient":
        _check_ambiguity(target, _effects(blocks, indices), proof)
        return

    assert proof.selected in valid
    _check_recovery(target, _effects(blocks, proof.selected), proof.recovery)
    if status == "least":
        assert isinstance(proof, LeastSettings)
        assert proof.selected == intersection
        for i, ambiguity in zip(proof.selected, proof.omissions, strict=True):
            others = tuple(j for j in indices if j != i)
            _check_ambiguity(target, _effects(blocks, others), ambiguity)
    else:
        assert isinstance(proof, NoLeastSettings)
        assert proof.omitted in proof.selected
        alternative = tuple(j for j in indices if j != proof.omitted)
        common = tuple(j for j in proof.selected if j != proof.omitted)
        assert alternative in valid and common not in valid
        _check_recovery(target, _effects(blocks, alternative), proof.alternative)
        _check_ambiguity(target, _effects(blocks, common), proof.intersection)


def test_unique_minimum_size_still_need_not_be_least():
    # One setting randomizes between X and Y with a recorded branch. It
    # suffices alone, yet the two separately calibrated settings also suffice.
    blocks = (_XY, _X, _Y)
    assert _sufficient_sets(_TARGET, blocks) == {(0,), (0, 1), (0, 2), (1, 2), (0, 1, 2)}
    task, sizes = _inputs(_TARGET, blocks)
    single = Recovery(F(0), (F(2), F(0), F(4), F(0)))
    separate = Recovery(F(0), (F(1), F(0), F(2), F(0)))
    proof = NoLeastSettings((0,), single, 0, separate, Ambiguity(*_X))
    assert verify_least_settings(task, sizes, proof).status == "no_least"


def test_omitting_a_necessary_setting_must_leave_every_other_setting_available():
    recovery = Recovery(F(0), (F(1), F(0), F(2), F(0)))
    proof = LeastSettings((0, 1), recovery, (Ambiguity(*_X), Ambiguity(*_Y)))
    task, sizes = _inputs(_TARGET, (_X, _Y, _Z))
    assert verify_least_settings(task, sizes, proof).status == "least"
    for bad in (
        replace(proof, selected=(1, 0)), replace(proof, selected=(0, 0)),
        replace(proof, selected=(False, 1)), replace(proof, selected=(0, 3)),
        replace(proof, selected=(-1, 1)), replace(proof, omissions=proof.omissions[:1]),
        replace(proof, omissions=proof.omissions[::-1]),
        replace(proof, recovery=replace(recovery, offset=F(1))),
        Ambiguity(*_Y), recovery,
    ):
        with pytest.raises(_INVALID):
            verify_least_settings(task, sizes, bad)
    # The proof still works on the selected settings alone. The extra X
    # setting distinguishes the pair offered for the first omission.
    duplicated, _ = _inputs(_TARGET, (_X, _Y, _X))
    with pytest.raises(_INVALID):
        verify_least_settings(duplicated, sizes, proof)


def test_no_least_requires_two_recoveries_and_ambiguity_on_their_intersection():
    task, sizes = _inputs(_TARGET, (_X, _Y, _X))
    xy = Recovery(F(0), (F(1), F(0), F(2), F(0)))
    yx = Recovery(F(0), (F(2), F(0), F(1), F(0)))
    proof = NoLeastSettings((0, 1), xy, 0, yx, Ambiguity(*_X))
    assert verify_least_settings(task, sizes, proof).status == "no_least"
    for bad in (
        replace(proof, recovery=yx), replace(proof, alternative=xy),
        replace(proof, omitted=2), replace(proof, omitted=False),
        replace(proof, intersection=Ambiguity(*_Y)),
        replace(proof, intersection=Ambiguity(_X[0], _X[0])),
    ):
        with pytest.raises(_INVALID):
            verify_least_settings(task, sizes, bad)


def test_group_boundaries_bind_the_task_even_with_a_zero_outcome():
    task = ReadoutTask(_X[0], (*_X, _ZERO, *_Y))
    a = decide_least_settings(task, (2, 3))
    b = decide_least_settings(task, (3, 2))
    assert a.status == b.status == "least"
    assert a.task_id != b.task_id
    with pytest.raises(_INVALID):
        verify_least_settings(task, (3, 2), a.certificate)


@pytest.mark.parametrize("sizes", [(), (2,), (2, 3), (2, 0, 2), (-1, 5), (True, 3), (2.0, 2),
                                  [2, 2], (1, 3), (4,)])
def test_reject_bad_partitions_and_incomplete_povms(sizes):
    task, _ = _inputs(_I, (_X, _Y))
    trivial = LeastSettings((), Recovery(F(1), ()), ())
    with pytest.raises(_INVALID):
        decide_least_settings(task, sizes)
    with pytest.raises(_INVALID):
        verify_least_settings(task, sizes, trivial)


def test_even_ignored_blocks_must_be_positive_and_exactly_complete():
    tiny = F(1, 2**160)
    for block in ((scale(_I, 2), scale(_I, -1)), (_Z[0], subtract(_Z[1], scale(_Z[1], tiny))),
                  (_X[0], _X[1], scale(_I, tiny))):
        task, sizes = _inputs(_I, (_Z, block))
        with pytest.raises(ValueError):
            decide_least_settings(task, sizes)
        with pytest.raises(ValueError):
            verify_least_settings(task, sizes, LeastSettings((), Recovery(F(1), ()), ()))


def test_settings_count_and_full_effect_budgets_apply_before_selecting_a_subset():
    task, sizes = _inputs(_X[0], (_Z, _SPLIT_X, _Y))
    fits = ExactBudget(max_events=7, max_matrix_entries=32)
    proof = decide_least_settings(task, sizes, budget=fits, max_settings=3).certificate
    assert verify_least_settings(task, sizes, proof, budget=fits, max_settings=3).status == "least"
    for options in ({"max_settings": 2}, {"budget": ExactBudget(max_events=6)},
                    {"budget": ExactBudget(max_matrix_entries=31)}):
        with pytest.raises(ExactBudgetExceeded):
            decide_least_settings(task, sizes, **options)
        with pytest.raises(ExactBudgetExceeded):
            verify_least_settings(task, sizes, proof, **options)
    with pytest.raises(ExactBudgetExceeded):
        decide_least_settings(task, sizes, max_updates=1)
    for value in (True, 0, -1, 3.5):
        with pytest.raises(_INVALID):
            decide_least_settings(task, sizes, max_settings=value)
        with pytest.raises(_INVALID):
            verify_least_settings(task, sizes, proof, max_settings=value)


def test_update_budget_is_shared_across_subset_decisions():
    task, sizes = _inputs(_Z[0], (_Z,))
    # Find the budget for one successful full-set decision independently of
    # the implementation's choice of how many scalar updates each pivot costs.
    low, high = 0, 256
    while high - low > 1:
        mid = (low + high) // 2
        try:
            decide_identifiability(task, max_updates=mid)
        except ExactBudgetExceeded:
            low = mid
        else:
            high = mid
    assert decide_identifiability(task, max_updates=high).identifiable
    assert not decide_identifiability(ReadoutTask(_Z[0], ()), max_updates=high).identifiable
    with pytest.raises(ExactBudgetExceeded):
        decide_least_settings(task, sizes, max_updates=high)
