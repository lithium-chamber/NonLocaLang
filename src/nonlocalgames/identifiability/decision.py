"""Sparse exact span reduction for trusted measurements on a common unknown state."""
from fractions import Fraction

from ..core.numeric_data import positive_budget
from ..quantum.exact import ExactBudgetExceeded, RationalMatrix
from ..quantum.exact.algebra import add, scale, subtract
from ..quantum.exact.budgets import coerce_budget
from ..quantum.exact.scalars import exact_scalar
from .model import Ambiguity, ReadoutResult, ReadoutTask, Recovery
from .verify import _admit, _check


def _coordinates(matrix):
    # The dual coordinates pair with an undoubled upper triangle of a
    # Hermitian state. The imaginary term is positive since tr(Eρ) uses ρ_ji.
    d = matrix.dimension
    for i in range(d):
        yield matrix.real[i][i]
    for i in range(d):
        for j in range(i+1, d):
            yield 2*matrix.real[i][j]
            yield 2*matrix.imag[i][j]


class _Elimination:
    """Only independent rows carry coefficient maps, even with many repeated effects."""

    def __init__(self, budget, max_updates):
        self.bits = budget.max_scalar_bits
        self.remaining = max_updates
        self.basis = {}

    def update(self, value):
        self.remaining -= 1
        if self.remaining < 0:
            raise ExactBudgetExceeded("Readout elimination exceeds max_updates")
        return exact_scalar(value, max_bits=self.bits)

    def _subtract(self, row, factor, source):
        for j, x in source.items():
            y = self.update(row.get(j, 0) - factor*x)
            if y:
                row[j] = y
            else:
                row.pop(j, None)

    def reduce(self, matrix, combination):
        row = {i: self.update(v) for i, v in enumerate(_coordinates(matrix)) if v}
        # Each new row vanishes at every earlier pivot. Preserve insertion
        # order even when a new pivot has a smaller column number.
        for pivot, (vector, recipe) in self.basis.items():
            if pivot in row:
                factor = row[pivot]
                self._subtract(row, factor, vector)
                self._subtract(combination, factor, recipe)
        return row

    def insert(self, matrix, index):
        combination = {index: Fraction(1)}
        row = self.reduce(matrix, combination)
        if row:
            pivot = min(row)
            value = row[pivot]
            for table in (row, combination):
                for j in table:
                    table[j] = self.update(table[j]/value)
            self.basis[pivot] = row, combination

    def direction(self, free):
        # One residual coordinate is nonzero. Set its dual coordinate to
        # one, every other free coordinate to zero, then back-substitute.
        h = {free: Fraction(1)}
        for pivot, (row, _) in reversed(self.basis.items()):
            value = Fraction(0)
            for i, x in row.items():
                if i in h:
                    value = self.update(value - x*h[i])
            if value:
                h[pivot] = value
        return h


def _ambiguous_pair(unit, direction, b):
    d = unit.dimension
    real, imag = ([[0]*d for _ in range(d)] for _ in range(2))
    for i in range(d):
        real[i][i] = direction.get(i, 0)
    k = d
    for i in range(d):
        for j in range(i+1, d):
            real[i][j] = real[j][i] = direction.get(k, 0)
            imag[i][j] = direction.get(k+1, 0)
            imag[j][i] = -imag[i][j]
            k += 2
    h = RationalMatrix(real, imag, budget=b)
    # The maximum absolute row sum bounds the spectral radius. Use the
    # rational upper bound |Re| + |Im| for the modulus of each entry.
    bound = max(sum(abs(a)+abs(c) for a, c in zip(r, s)) for r, s in zip(h.real, h.imag))
    center = scale(unit, Fraction(1, d), budget=b)
    delta = scale(h, 1/(2*d*bound), budget=b)
    return Ambiguity(subtract(center, delta, budget=b), add(center, delta, budget=b))


def _propose(task, unit, b, solver):
    # A settings search may reuse the work counter across successive subproblems.
    solver.basis.clear()
    solver.insert(unit, 0)
    for i, effect in enumerate(task.effects, 1):
        solver.insert(effect, i)
    combination = {}
    residual = solver.reduce(task.target, combination)
    if residual:
        return _ambiguous_pair(unit, solver.direction(min(residual)), b)
    # The residual represents T + sum_j combination[j] * measurement[j].
    weights = tuple(-combination.get(j, Fraction(0)) for j in range(len(task.effects)+1))
    return Recovery(weights[0], weights[1:])


def decide_identifiability(task: ReadoutTask, *, budget=None, max_updates=2_000_000) -> ReadoutResult:
    """Decide whether the ordered effects determine the target mean for every state.

    Exact count or arithmetic exhaustion raises an exception. Both branches
    recheck their certificate without relying on the elimination coordinates.
    """
    b = coerce_budget(budget)
    solver = _Elimination(b, positive_budget(max_updates, "max_updates"))
    unit = _admit(task, b)
    return _check(task, _propose(task, unit, b, solver), unit, b)
