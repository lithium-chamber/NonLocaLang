"""Five hidden three-lab wirings with noisy parity on the moving cycle."""
from fractions import Fraction
from itertools import permutations, product

from ..core.game import Scenario
from ..core.scalar_wire import parse_rational
from ..networks.behavior import RationalBehavior
from .classical import ClassicalWiringStrategy
from .wiring import WiringArena, WiringTarget


_SCENARIO = Scenario((1, 1, 1), (2, 2, 2))
_ARENA = WiringArena(_SCENARIO, (r for r in permutations(range(3)) if r != (0, 1, 2)))


def _error_probability(error):
    probability = parse_rational(error)
    if not 0 <= probability <= 1:
        raise ValueError("Cycle parity error must lie in [0, 1]")
    return probability


def _moving(route):
    return tuple(i for i, sender in enumerate(route) if i != sender)


def _branch_behavior(route, error):
    active = _moving(route)
    desired = int(len(active) == 2)
    multiplicity = 2 ** (len(active) - 1)

    def probability(outputs):
        if any(a for i, a in enumerate(outputs) if i not in active):
            return 0
        return (error if sum(outputs) % 2 != desired else 1 - error) / multiplicity

    return RationalBehavior(_SCENARIO, tuple(map(probability, _SCENARIO.outputs)))


def cycle_parity_target(error=0) -> WiringTarget:
    """Use even parity on three-cycles and odd parity on transpositions.

    Each moving string is uniform conditional on its parity, with the wrong
    parity of total mass error. A receiver of its own port always outputs zero.
    """
    error = _error_probability(error)
    return WiringTarget(_ARENA, {r: _branch_behavior(r, error) for r in _ARENA.routes})


def _copied_strategy(arena, size, responses):
    law = tuple(Fraction(int(k == s), size) for k, s in product(range(size), repeat=2))
    sizes = (size,) * 3
    return ClassicalWiringStrategy(arena, sizes, sizes, (law,) * 3, responses)


def cycle_parity_branch_strategy(route, error=0) -> ClassicalWiringStrategy:
    """Realize an individual branch using copied fair bits and one private flip.

    Neighbor differences of independent bits are uniform over even cycle
    strings. The first moving site selects the requested parity class. Its
    response here is specific to the singleton arena.
    """
    error = _error_probability(error)
    arena = WiringArena(_SCENARIO, (route,))
    route, = arena.routes
    if route not in _ARENA.routes:
        raise ValueError("Cycle parity requires a nonidentity route")
    active = _moving(route)
    responses = {}
    for i, sender in enumerate(route):
        flip = int(i == active[0] and len(active) == 2)
        noise = error if i == active[0] else 0
        if sender == i:
            responses[i, sender] = (1, 0) * 4
        else:
            responses[i, sender] = tuple(
                noise if a != (k ^ s ^ flip) else 1 - noise
                for k, s, a in product(range(2), repeat=3))
    return _copied_strategy(arena, 2, responses)


def _quarter_output(i, j, kept, incoming):
    if i == j:
        return 0
    s_i, b_i = divmod(kept, 2)
    s_j, b_j = divmod(incoming, 2)
    # In A→B→C→A only A→B carries the correction. In reverse, two
    # neighbors disagree on the correction unless they mark each other.
    correction = int({i, j} == {0, 1} and s_i == s_j == 0)
    if j == (i + 1) % 3:
        mutual = int(s_i == 1 and s_j == 0)
        correction ^= 1 ^ mutual
    return b_i ^ b_j ^ correction


def cycle_parity_quarter_strategy() -> ClassicalWiringStrategy:
    """One independent classical strategy for all five routes at error 1/4.

    Each port carries a copy of two fair bits (s_i, b_i). Mark neighbor
    i+1 modulo three for s_i=1 and i−1 otherwise. Each transposition errs
    exactly on a mutual mark. The forward three-cycle errs for s_A=s_B=0.
    The reverse parity differs only for 000 and 111, exchanging one error
    pattern for the other. The independent b bits randomize within parity.
    """
    responses = {
        (i, j): tuple(int(a == _quarter_output(i, j, k, s))
                      for k, s, a in product(range(4), range(4), range(2)))
        for i, j in product(range(3), repeat=2)
    }
    return _copied_strategy(_ARENA, 4, responses)
