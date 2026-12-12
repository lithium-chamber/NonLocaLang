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


def _biased_laws(p):
    q = 1 - p
    # Unconditional probabilities of an AB correction on 00 and 11.
    # Their sum is pq and q*u + p*v = (q³ + p³)/2.
    u, v = (1 - p - p*p) / 2, (3*p - 1 - p*p) / 2
    if not (0 <= u <= q*q and 0 <= v <= p*p):
        raise ValueError("Invalid conditional correction probabilities")

    def copy_law(masses):
        return tuple(mass if k == s else 0
                     for k, mass in enumerate(masses) for s in range(len(masses)))

    # A copies (mark, coin, fair bit). B and C copy (mark, fair bit).
    alice = tuple(weight * outcome / 2
                  for weight, trigger in ((q, u / (q*q)), (p, v / (p*p)))
                  for outcome in (1 - trigger, trigger) for _ in range(2))
    other = copy_law((q/2, q/2, p/2, p/2))
    return copy_law(alice), other, other


def _biased_output(i, j, kept, incoming):
    if i == j:
        return 0
    s_i, b_i = divmod(kept, 2)
    s_j, b_j = divmod(incoming, 2)
    coin = 0
    if i == 0:
        s_i, coin = divmod(s_i, 2)
    elif j == 0:
        s_j, coin = divmod(s_j, 2)
    correction = coin if {i, j} == {0, 1} and s_i == s_j else 0
    if j == (i + 1) % 3:
        correction ^= 1 ^ int(s_i == 1 and s_j == 0)
    return b_i ^ b_j ^ correction


def cycle_parity_biased_strategy(p="2/5") -> ClassicalWiringStrategy:
    """Realize error p(1−p) with independent origins and biased neighbor marks.

    The clockwise probability p is rational in [(3−√5)/2, 1/2]. A's
    copied coin controls the same correction in both directions of AB.
    It cancels on a transposition, so each pair still errs exactly on a
    mutual mark. The two three-cycle errors differ only when all marks
    agree. The correction splits that event into equal probability halves.
    """
    p = parse_rational(p)
    if not 0 < p <= Fraction(1, 2) or p * (1 - p) * (5 - 2*p) < 1:
        raise ValueError("Require 0 < p <= 1/2 and p(1-p)(5-2p) >= 1")
    if p == Fraction(1, 2):
        return cycle_parity_quarter_strategy()
    sizes = (8, 4, 4)
    responses = {
        (i, j): tuple(int(a == _biased_output(i, j, k, s))
                      for k, s, a in product(range(sizes[i]), range(sizes[j]), range(2)))
        for i, j in product(range(3), repeat=2)
    }
    return ClassicalWiringStrategy(_ARENA, sizes, sizes, _biased_laws(p), responses)
