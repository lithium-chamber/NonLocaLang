"""A cycle-parity control with an extra external random selector shared by all labs."""
from itertools import permutations, product

from .classical import ClassicalWiringStrategy
from .cycle_parity import _ARENA, _copied_strategy


def _component(flips):
    responses = {(i, i): (1, 0) * 4 for i in range(3)}
    for edge, flip in flips.items():
        responses[edge] = tuple(int(a == (kept ^ sent ^ flip))
                                for kept, sent, a in product(range(2), repeat=3))
    return _copied_strategy(_ARENA, 2, responses)


def cycle_parity_mixture() -> tuple[ClassicalWiringStrategy, ...]:
    """Return five components whose uniform external mixture realizes error 1/5.

    Component k fails only route k in arena order. Each component uses
    independent copied bits whose differences give a uniform even string on
    the moving cycle. Its six directed flips determine the cycle parity.

    The mixture requires all three labs to use the same uniform component
    index, chosen independently of the route. The returned tuple is a control
    outside the independent classical wiring resource of assess_wiring.
    """
    edges = tuple(permutations(range(3), 2))  # (receiver, incoming sender)
    components = {}
    for bits in product(range(2), repeat=len(edges)):
        flips = dict(zip(edges, bits, strict=True))
        failures = []
        for route in _ARENA.routes:
            active = [(i, j) for i, j in enumerate(route) if i != j]
            parity = sum(flips[edge] for edge in active) % 2
            if parity != int(len(active) == 2):
                failures.append(route)
        if len(failures) == 1 and failures[0] not in components:
            components[failures[0]] = _component(flips)
            if len(components) == len(_ARENA.routes):
                return tuple(components[r] for r in _ARENA.routes)
    raise RuntimeError("Missing a single-failure assignment for a cycle-parity route")
