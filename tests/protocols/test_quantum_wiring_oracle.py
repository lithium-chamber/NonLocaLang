"""Independent dense Born calculation in the global kept/sent tensor space."""
from fractions import Fraction as F
from itertools import product
from math import lcm, prod

import numpy as np

from nonlocalgames import Scenario
from nonlocalgames.protocols.cycle_quantum import cycle_parity_quantum_strategy
from nonlocalgames.protocols.quantum import ExactQuantumWiringStrategy
from nonlocalgames.protocols.wiring import WiringArena, WiringTarget
from nonlocalgames.quantum.exact import RationalMatrix
from nonlocalgames.quantum.exact.algebra import identity, scale, subtract


def _tensor(matrices):
    # Clear each denominator. Object arrays of Python integers keep all
    # Kronecker products and the final complex trace exact.
    real, imag, denominator = np.array([[1]], dtype=object), np.array([[0]], dtype=object), 1
    for matrix in matrices:
        grids = matrix.real, matrix.imag
        d = lcm(*(x.denominator for grid in grids for row in grid for x in row))
        r, s = (np.array([[x.numerator * (d // x.denominator) for x in row] for row in grid],
                         dtype=object) for grid in grids)
        real, imag = (np.kron(real, r) - np.kron(imag, s),
                      np.kron(real, s) + np.kron(imag, r))
        denominator *= d
    return real, imag, denominator


def _compare_every_cell(strategy):
    target = strategy.evaluate()
    assert isinstance(target, WiringTarget) and target.arena == strategy.arena
    scenario = target.arena.scenario
    real, imag, denominator = _tensor(strategy.preparations)
    dims = tuple(n for ports in zip(strategy.keep_sizes, strategy.send_sizes, strict=True)
                 for n in ports)
    source_indices = np.arange(prod(dims)).reshape(dims)
    for route, branch in zip(target.arena.routes, target.behaviors, strict=True):
        # From K0,S0,K1,S1,... to K0,S_route[0],K1,S_route[1],... on both ket and bra.
        axes = tuple(axis for i, j in enumerate(route) for axis in (2*i, 2*j+1))
        order = source_indices.transpose(axes).ravel()
        re, im = real[np.ix_(order, order)], imag[np.ix_(order, order)]
        for (x, a), observed in zip(product(scenario.inputs, scenario.outputs),
                                    branch.probabilities, strict=True):
            er, ei, d = _tensor(strategy.responses[i, j][x[i]][a[i]] for i, j in enumerate(route))
            assert (re * ei.T + im * er.T).sum() == 0
            expected = F((re * er.T - im * ei.T).sum(), denominator*d)
            assert observed == expected, (route, x, a)
    return dict(zip(target.arena.routes, target.behaviors, strict=True))


def _projector(amplitudes):
    norm = sum(a*a + b*b for a, b in amplitudes)
    return RationalMatrix(
        [[F(a*c+b*d, norm) for c, d in amplitudes] for a, b in amplitudes],
        [[F(b*c-a*d, norm) for c, d in amplitudes] for a, b in amplitudes])


def test_complex_unequal_ports_late_questions_and_disjoint_cycles():
    scenario = Scenario((2, 1, 2, 1), (2, 2, 2, 2))
    fixed, forward, reverse, disjoint = (0, 1, 2, 3), (2, 0, 1, 3), (1, 2, 0, 3), (1, 0, 3, 2)
    arena = WiringArena(scenario, (forward, reverse, fixed, disjoint))
    keep, send = (2, 1, 2, 1), (2, 1, 3, 2)
    preparations = (
        _projector(((1, 0), (0, 1), (0, 1), (3, -1))), identity(1),
        _projector(((2, 1), (0, 1), (1, 1), (1, 0), (-2, 1), (0, 3))),
        _projector(((1, 0), (1, 2))),
    )

    def readout(i, j, x):
        n = keep[i] * send[j]
        if i == j and x == 0:
            # A returned port can be tested jointly against its original pure state.
            yes = preparations[i]
        else:
            seed = 3*i + 2*j + x
            ket = tuple((k+1, (seed+k) % 5 - 2) for k in range(n))
            yes = scale(_projector(ket), F(1 + seed % 4, 5))
        return yes, subtract(identity(n), yes)

    views = {(i, j) for route in arena.routes for i, j in enumerate(route)}
    responses = {(i, j): tuple(readout(i, j, x) for x in range(scenario.input_sizes[i]))
                 for i, j in views}
    strategy = ExactQuantumWiringStrategy(arena, keep, send, preparations, responses)
    branches = _compare_every_cell(strategy)
    assert branches[fixed].probabilities[0] == 1
    assert branches[fixed].probabilities[16] != 1
    assert branches[forward] != branches[reverse]
    # Both swaps create correlations internally, but the cycles have disjoint sources.
    def zero(*parties):
        return branches[disjoint].marginal(parties, (0, 0, 0, 0))[(0,)*len(parties)]

    assert zero(0, 1) != zero(0) * zero(1)
    assert zero(2, 3) != zero(2) * zero(3)
    assert zero(0, 1, 2, 3) == zero(0, 1) * zero(2, 3)


def test_all_forty_cycle_parity_cells_in_the_full_six_qubit_space():
    strategy = cycle_parity_quantum_strategy(r="39/50")
    assert strategy.keep_sizes == strategy.send_sizes == (2, 2, 2)
    branches = _compare_every_cell(strategy)
    assert len(branches) == 5 and all(len(b.probabilities) == 8 for b in branches.values())
