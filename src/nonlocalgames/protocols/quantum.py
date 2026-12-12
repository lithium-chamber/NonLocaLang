"""Independent rational quantum sources and shared post-routing POVMs."""
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from ..networks.behavior import RationalBehavior
from ..quantum.exact import ExactBudget, ExactBudgetExceeded, RationalMatrix, verify_psd_complex
from ..quantum.exact.algebra import add, identity
from ..quantum.exact.budgets import bounded_dimension, coerce_budget
from ._quantum_cycles import contract, plan
from .wiring import WiringArena, WiringTarget, _index


def _tuple(values, size, name):
    if type(values) is not tuple or len(values) != size:
        raise ValueError(f"Expected a tuple of {size} {name}")
    return values


def _layout(arena, keep_sizes, send_sizes, b):
    """Bound every input matrix by its actual source or local measurement size."""
    if not isinstance(arena, WiringArena):
        raise TypeError("Expected WiringArena")
    scenario = arena.scenario
    n = scenario.parties
    if n > b.max_parties or len(arena.routes)*scenario.entries > b.max_events:
        raise ExactBudgetExceeded("Quantum wiring exceeds max_parties or max_events")
    keep = tuple(bounded_dimension(x, b) for x in _tuple(keep_sizes, n, "kept dimensions"))
    send = tuple(bounded_dimension(x, b) for x in _tuple(send_sizes, n, "sent dimensions"))
    views = {(i, j) for route in arena.routes for i, j in enumerate(route)}

    def slots(i, j):
        dim = bounded_dimension(keep[i]*send[j], b)
        if 2*dim > b.max_psd_size:
            raise ExactBudgetExceeded("Quantum wiring realification exceeds max_psd_size")
        return dim**2

    entries = sum(slots(i, i) for i in range(n))
    entries += sum(slots(i, j)*scenario.input_sizes[i]*scenario.output_sizes[i] for i, j in views)
    if entries > b.max_matrix_entries:
        raise ExactBudgetExceeded("Quantum wiring input exceeds max_matrix_entries")
    return keep, send, views


def _matrix(matrix, dimension, b):
    if not isinstance(matrix, RationalMatrix):
        raise TypeError("Quantum wiring requires RationalMatrix inputs")
    if matrix.dimension != dimension:
        raise ValueError("Matrix dimension differs from the ordered port pair")
    matrix.check_budget(b)


@dataclass(frozen=True, init=False)
class ExactQuantumWiringStrategy:
    """Product of independent kept ⊗ sent densities with kept ⊗ incoming measurements.

    The response mapping is keyed by (receiver, sender), then indexed by
    the local question and outcome. All routes reuse those very same POVMs.
    No ancilla, extra common randomness or fermionic exchange rule is implicit.
    """
    arena: WiringArena
    keep_sizes: tuple[int, ...]
    send_sizes: tuple[int, ...]
    preparations: tuple[RationalMatrix, ...]
    responses: Mapping
    _budget: ExactBudget = field(repr=False, compare=False)

    def __init__(self, arena, keep_sizes, send_sizes, preparations, responses, *, budget=None):
        b = coerce_budget(budget)
        kept, sent, views = _layout(arena, keep_sizes, send_sizes, b)
        s = arena.scenario
        for i, state in enumerate(_tuple(preparations, s.parties, "source densities")):
            _matrix(state, kept[i]*sent[i], b)
        if not isinstance(responses, Mapping) or len(responses) != len(views):
            raise ValueError("Provide exactly the reachable (receiver, sender) response tables")
        tables = {}
        for key, questions in responses.items():
            i, j = (_index(label, s.parties, "view") for label in _tuple(key, 2, "view indices"))
            if (i, j) not in views or (i, j) in tables:
                raise ValueError("Unknown or duplicate quantum wiring view")
            for povm in _tuple(questions, s.input_sizes[i], "question rows"):
                for effect in _tuple(povm, s.output_sizes[i], "outcome effects"):
                    _matrix(effect, kept[i]*sent[j], b)
            tables[i, j] = questions
        if tables.keys() != views:
            raise ValueError("Missing quantum wiring view")

        for state in preparations:
            if state.trace(budget=b) != (1, 0):
                raise ValueError("Each independent preparation must have trace one")
            verify_psd_complex(state, budget=b)
        for (i, j), questions in tables.items():
            unit = identity(kept[i]*sent[j], budget=b)
            for povm in questions:
                total = None
                for effect in povm:
                    verify_psd_complex(effect, budget=b)
                    total = effect if total is None else add(total, effect, budget=b)
                if total != unit:
                    raise ValueError("Quantum wiring POVM must sum to identity")

        for key, value in (("arena", arena), ("keep_sizes", kept), ("send_sizes", sent),
                           ("preparations", preparations), ("responses", MappingProxyType(tables)),
                           ("_budget", b)):
            object.__setattr__(self, key, value)

    def evaluation_work(self, *, max_work=10_000_000):
        """Count transfer products, matrix products and cycle trace summands."""
        return plan(self.arena, self.keep_sizes, self.send_sizes, self.responses, self._budget, max_work)[1]

    def evaluate(self, *, max_work=10_000_000) -> WiringTarget:
        """Contract every branch exactly and validate the resulting conditional laws."""
        b = self._budget
        schedule, _ = plan(self.arena, self.keep_sizes, self.send_sizes, self.responses, b, max_work)
        tables = {r: RationalBehavior(self.arena.scenario, p, max_entries=b.max_events)
                  for r, p in contract(self, schedule, b.max_scalar_bits)}
        return WiringTarget(self.arena, tables)
