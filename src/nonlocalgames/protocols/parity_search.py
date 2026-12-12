"""Compile binary wiring tables into exact parity constraints over shared local views."""
from fractions import Fraction

from ..analysis.parity import ParityBudgetExceeded, ParityEquation, ParityLimits, find_parity_obstruction
from ..core.scalar_wire import parse_rational
from .wiring_parity import (
    WiringParityTest, WiringParityCertificate, WiringParityResult, _admit, verify_wiring_parity,
)


def _walsh(row, bits):
    """All subset sign expectations in binary mask order, with last receiver fastest."""
    values = list(row)
    width = 1
    while width < len(values):
        for start in range(0, len(values), width*2):
            for i in range(start, start+width):
                a, b = values[i], values[i+width]
                values[i] = parse_rational(a+b, max_bits=bits)
                values[i+width] = parse_rational(a-b, max_bits=bits)
        width *= 2
    return values


def find_wiring_parity(target, *, limits=ParityLimits()):
    """Search all nonempty receiver subsets at every route and question.

    A completed search without an obstruction gives unknown. Search budgets
    raise exceptions. Every exclusion is replayed on the original probabilities.
    """
    identifier = _admit(target, limits)
    arena, scenario = target.arena, target.arena.scenario
    n = scenario.parties
    width = 1 << n
    count = 2 * len(arena.routes) * (scenario.entries // width) * (width - 1)
    if count > limits.max_equations:
        raise ParityBudgetExceeded("All wiring parity tests exceed max_equations")
    labels, equations, tests = {}, [], []
    for route, branch in zip(arena.routes, target.behaviors, strict=True):
        for j, x in enumerate(scenario.inputs):
            views = tuple(labels.setdefault((i, route[i], x[i]), len(labels)) for i in range(n))
            if len(labels) > limits.max_variables:
                raise ParityBudgetExceeded("Shared local views exceed max_variables")
            row = branch.probabilities[j*width:(j+1)*width]
            for mask, mean in enumerate(_walsh(row, limits.max_scalar_bits)):
                if not mask:
                    continue
                selected = tuple(i for i in range(n) if mask & (1 << (n-1-i)))
                variables = tuple(views[i] for i in selected)
                for parity, loss in enumerate(((1-mean)/2, (1+mean)/2)):
                    equations.append(ParityEquation(variables, parity, Fraction(loss)))
                    tests.append(WiringParityTest(route, x, selected, parity))
    indices = find_parity_obstruction(tuple(equations), limits=limits)
    if indices is None:
        return WiringParityResult(identifier)
    proof = WiringParityCertificate(identifier, tuple(tests[i] for i in indices))
    return verify_wiring_parity(target, proof, limits=limits)
