"""Compare public and independent component choices on all five hidden routes."""
from collections import Counter
from fractions import Fraction as F
from itertools import product

from nonlocalgames.protocols import ClassicalWiringStrategy, assess_wiring
from nonlocalgames.protocols.cycle_mixture import cycle_parity_mixture
from nonlocalgames.protocols.cycle_parity import cycle_parity_target


def _extract_flips(component):
    assert isinstance(component, ClassicalWiringStrategy)
    assert component.keep_sizes == component.send_sizes == (2, 2, 2)
    assert component.preparations == ((F(1, 2), 0, 0, F(1, 2)),) * 3
    flips = {}
    for i, j in product(range(3), repeat=2):
        table = component.responses[i, j]
        if i == j:
            assert table == (1, 0) * 4
            continue
        flips[i, j] = table[:2].index(1)
        for k, s in product(range(2), repeat=2):
            start = 4*k + 2*s
            law = table[start:start+2]
            assert law in ((1, 0), (0, 1))
            assert law.index(1) ^ k ^ s == flips[i, j]
    return flips


def test_single_failure_on_every_draw_and_all_40_averaged_probabilities():
    target = cycle_parity_target("1/5")
    components = cycle_parity_mixture()
    assert type(components) is tuple and len(components) == len(target.arena.routes) == 5
    averaged = Counter()
    for failed, component in zip(target.arena.routes, components, strict=True):
        assert component.arena == target.arena
        flips = _extract_flips(component)
        replay = component.evaluate()
        for route, branch in zip(target.arena.routes, replay.behaviors, strict=True):
            outcomes = Counter()
            for bits in product(range(2), repeat=3):
                a = tuple(0 if i == j else bits[i] ^ bits[j] ^ flips[i, j]
                          for i, j in enumerate(route))
                required = int(any(i == j for i, j in enumerate(route)))
                assert (sum(a) % 2 != required) == (route == failed)
                outcomes[a] += 1
            for a, p in zip(product(range(2), repeat=3), branch.probabilities, strict=True):
                assert p == F(outcomes[a], 8)
                averaged[route, a] += p / 5

    for route, branch in zip(target.arena.routes, target.behaviors, strict=True):
        for a, p in zip(product(range(2), repeat=3), branch.probabilities, strict=True):
            assert p == averaged[route, a]


def test_separate_private_choices_do_not_implement_the_joint_mixture():
    target = cycle_parity_target("1/5")
    components = cycle_parity_mixture()
    result = assess_wiring(target, strategy=components)
    assert result.truth == "unknown" and result.execution == "invalid_evidence"

    # The same preparation law in every branch permits independent local
    # choices to be averaged directly in each response table.
    first = components[0]
    tables = {key: tuple(sum(column) / 5 for column in zip(
        *(c.responses[key] for c in components), strict=True)) for key in first.responses}
    private = ClassicalWiringStrategy(first.arena, first.keep_sizes, first.send_sizes,
                                     first.preparations, tables)
    assert private.evaluate() != target
    check = assess_wiring(target, strategy=private)
    assert check.truth == "unknown" and check.rule == "candidate_differs.v1"
