"""Exact cycle contraction in paired sent-port indices (ordinary tensor product)."""
from fractions import Fraction
from itertools import product

from ..core.numeric_data import positive_budget
from ..quantum.exact import ExactBudgetExceeded
from ..quantum.exact.scalars import exact_scalar

_ZERO = Fraction(0)


def _cycles(route, sent):
    # Public routes list the sender at a receiver. Transfer products follow
    # the opposite lookup, from a sent port to its receiving laboratory.
    following = [0]*len(route)
    for receiver, sender in enumerate(route):
        following[sender] = receiver
    seen = set()
    for root in sorted(range(len(route)), key=sent.__getitem__):
        if root in seen:
            continue
        cycle = []
        i = root
        while i not in seen:
            seen.add(i)
            i = following[i]
            cycle.append(i)
        # The smallest sent dimension in this cycle is the first incoming
        # index, so intermediate product tables fit the transfer size bound.
        yield tuple(cycle)


def plan(arena, kept, sent, views, budget, max_work):
    """Bound transfer slots, complex products and trace summands before contraction."""
    limit = positive_budget(max_work, "max_work")
    s = arena.scenario
    slots = work = 0
    for i, j in views:
        count = s.input_sizes[i]*s.output_sizes[i]*(sent[i]*sent[j])**2
        slots += count
        work += count*kept[i]**2
    if slots > budget.max_matrix_entries:
        raise ExactBudgetExceeded("Quantum wiring transfers exceed max_matrix_entries")
    schedule = {}
    for route in arena.routes:
        cycles = tuple(_cycles(route, sent))
        for cycle in cycles:
            start = sent[cycle[-1]]**2
            work += s.entries * start
            for prev, current in zip(cycle, cycle[1:]):
                work += s.entries * start * (sent[prev]*sent[current])**2
        schedule[route] = cycles
    if work > limit:
        raise ExactBudgetExceeded("Quantum wiring contraction exceeds max_work")
    return schedule, work


def _sum_products(pairs, bits):
    real = imag = _ZERO
    for (a, b), (c, d) in pairs:
        if (a or b) and (c or d):
            real = exact_scalar(real + a*c - b*d, max_bits=bits)
            imag = exact_scalar(imag + a*d + b*c, max_bits=bits)
    return real, imag


def _entry(matrix, i, j):
    return matrix.real[i][j], matrix.imag[i][j]


def _transfer(state, effect, k, sent, incoming, bits):
    # ρ[(u,s),(v,t)] E[(v,b),(u,a)]. The reversal is the Born trace,
    # including the imaginary sign. Rows (a,b) address the incoming port.
    def cell(a, b, s, t):
        return _sum_products((
            (_entry(state, u*sent+s, v*sent+t), _entry(effect, v*incoming+b, u*incoming+a))
            for u, v in product(range(k), repeat=2)), bits)

    return tuple(tuple(cell(a, b, s, t) for s, t in product(range(sent), repeat=2))
                 for a, b in product(range(incoming), repeat=2))


def _multiply(left, right, bits):
    columns = tuple(zip(*right, strict=True))
    return tuple(tuple(_sum_products(zip(row, column, strict=True), bits) for column in columns)
                 for row in left)


def _trace(cycle, matrices, bits):
    matrix = matrices[cycle[0]]
    for i in cycle[1:]:
        matrix = _multiply(matrix, matrices[i], bits)
    real = imag = _ZERO
    for i, row in enumerate(matrix):
        a, b = row[i]
        real = exact_scalar(real+a, max_bits=bits)
        imag = exact_scalar(imag+b, max_bits=bits)
    if imag or not 0 <= real <= 1:
        raise ArithmeticError("Invalid exact quantum cycle probability")
    return real


def contract(strategy, schedule, bits):
    """Yield each route's complete input-major table, reusing transfers across routes."""
    cache = {}
    for (i, j), questions in strategy.responses.items():
        for x, povm in enumerate(questions):
            for a, effect in enumerate(povm):
                cache[i, j, x, a] = _transfer(strategy.preparations[i], effect, strategy.keep_sizes[i],
                                                strategy.send_sizes[i], strategy.send_sizes[j], bits)
    s = strategy.arena.scenario
    inputs, outputs = s.inputs, s.outputs
    for route, cycles in schedule.items():
        values = []
        for x in inputs:
            for a in outputs:
                matrices = tuple(cache[i, j, x[i], a[i]] for i, j in enumerate(route))
                p = Fraction(1)
                for cycle in cycles:
                    p = exact_scalar(p*_trace(cycle, matrices, bits), max_bits=bits)
                values.append(p)
        yield route, values
