"""Search for contradictory XOR constraints with total failure probability below one."""
from dataclasses import dataclass
from fractions import Fraction
from heapq import heappop, heappush

from ..core.scalar_wire import parse_rational


class ParityBudgetExceeded(ValueError):
    """Search or verification exhausted a declared count limit."""


@dataclass(frozen=True, slots=True)
class ParityLimits:
    max_variables: int = 256
    max_equations: int = 20_000
    max_states: int = 65_536
    max_transitions: int = 1_000_000
    max_cells: int = 1_000_000
    max_scalar_bits: int = 4096

    def __post_init__(self):
        for name in self.__dataclass_fields__:
            if type(getattr(self, name)) is not int or getattr(self, name) <= 0:
                raise ValueError(f"{name} must be a positive integer")


@dataclass(frozen=True, slots=True)
class ParityEquation:
    """The XOR of distinct binary variables should equal parity, failing with probability error."""
    variables: tuple[int, ...]
    parity: int
    error: Fraction


def _mask(eq, limits):
    if not isinstance(eq, ParityEquation) or type(eq.variables) is not tuple:
        raise TypeError("Expected a ParityEquation with a tuple of variable indices")
    if type(eq.parity) is not int or eq.parity not in (0, 1):
        raise ValueError("Invalid parity bit")
    if not eq.variables:
        raise ValueError("Expected a nonempty set of variables")
    if len(eq.variables) > limits.max_variables:
        raise ParityBudgetExceeded("Parity equation exceeds max_variables")
    mask = eq.parity  # bit zero represents the right side
    for index in eq.variables:
        if type(index) is not int or index < 0:
            raise ValueError("Parity variables must be nonnegative integer indices")
        if index >= limits.max_variables:
            raise ParityBudgetExceeded("Parity equation exceeds max_variables")
        bit = 2 << index
        if mask & bit:
            raise ValueError("Duplicate variable in a parity equation")
        mask |= bit
    return mask


def _reduce(mask, proof, basis):
    for pivot in sorted(basis, reverse=True):
        if mask & (1 << pivot):
            vector, origin = basis[pivot]
            mask ^= vector
            proof ^= origin
    return mask, proof


def _indices(bits):
    return tuple(i for i in range(bits.bit_length()) if bits & (1 << i))


def find_parity_obstruction(equations, *, limits=ParityLimits()) -> tuple[int, ...] | None:
    """Return indices with XOR 0=1 and minimum total error below one, or None.

    A common distribution over all variables would have to violate at least
    one selected equation on each draw. The caller must independently derive
    and check the error probabilities in its own physical model.
    """
    if not isinstance(limits, ParityLimits) or type(equations) is not tuple:
        raise TypeError("Expected a tuple of equations and ParityLimits")
    if len(equations) > limits.max_equations:
        raise ParityBudgetExceeded("Parity system exceeds max_equations")
    rows = []
    for eq in equations:
        mask = _mask(eq, limits)
        cost = parse_rational(eq.error, max_bits=limits.max_scalar_bits)
        if not 0 <= cost <= 1:
            raise ValueError("Parity error must lie in [0, 1]")
        rows.append((mask, cost))

    # Quotient by the zero-cost span. Keep a bitset of original rows so
    # a contradiction in the quotient lifts to actual input equations.
    basis = {}
    for i, (mask, cost) in enumerate(rows):
        if cost:
            continue
        vector, proof = _reduce(mask, 1 << i, basis)
        if vector == 1:
            return _indices(proof)
        if vector:
            basis[vector.bit_length()-1] = vector, proof

    edges = {}
    for i, (mask, cost) in enumerate(rows):
        if not 0 < cost < 1:
            continue
        vector, proof = _reduce(mask, 1 << i, basis)
        if vector and (vector not in edges or cost < edges[vector][0]):
            edges[vector] = cost, proof

    # A walk from zero to the lone right-hand bit is a contradiction.
    # Positive costs let us remove repeated edges and prune distances >= 1.
    distance = {0: Fraction(0)}
    previous = {}
    queue = [(Fraction(0), 0)]
    steps = 0
    while queue:
        cost, state = heappop(queue)
        if cost != distance[state]:
            continue
        if state == 1:
            proof = 0
            while state:
                state, origin = previous[state]
                proof ^= origin
            return _indices(proof)
        for vector, (weight, origin) in edges.items():
            steps += 1
            if steps > limits.max_transitions:
                raise ParityBudgetExceeded("Parity search exceeds max_transitions")
            dest = state ^ vector
            new = parse_rational(cost + weight, max_bits=limits.max_scalar_bits)
            if new >= distance.get(dest, 1):
                continue
            if dest not in distance and len(distance) >= limits.max_states:
                raise ParityBudgetExceeded("Parity search exceeds max_states")
            distance[dest] = new
            previous[dest] = state, origin
            heappush(queue, (new, dest))
    return None
