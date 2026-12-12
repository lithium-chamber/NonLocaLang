"""Input and allocation boundaries for exact factored quantum wiring."""
from fractions import Fraction as F

import pytest

from nonlocalgames import Scenario
from nonlocalgames.protocols.cycle_quantum import cycle_parity_quantum_strategy
from nonlocalgames.protocols.quantum import ExactQuantumWiringStrategy
from nonlocalgames.protocols.wiring import WiringArena
from nonlocalgames.quantum.exact import ExactBudget, ExactBudgetExceeded, RationalMatrix
from nonlocalgames.quantum.exact.algebra import identity, scale, subtract


def _data():
    s = cycle_parity_quantum_strategy()
    return dict(arena=s.arena, keep_sizes=s.keep_sizes, send_sizes=s.send_sizes,
                preparations=s.preparations, responses=dict(s.responses))


def test_tables_are_bound_to_receiver_sender_and_local_input_only():
    data = _data()
    tables = data["responses"]
    strategy = ExactQuantumWiringStrategy(**data)
    tables.clear()
    assert len(strategy.responses) == 9
    with pytest.raises(TypeError):
        strategy.responses[0, 1] = ()
    with pytest.raises(ValueError):
        ExactQuantumWiringStrategy(**data)
    for key in ((0, 1, (1, 2, 0)), (0, True), (0, 3)):
        data = _data()
        data["responses"][key] = data["responses"].pop((0, 1))
        with pytest.raises(ValueError):
            ExactQuantumWiringStrategy(**data)
    for wrong in ((), ((),), ((identity(4),),), ((identity(1), identity(1)),)):
        data = _data()
        data["responses"][0, 1] = wrong
        with pytest.raises(ValueError):
            ExactQuantumWiringStrategy(**data)


def test_reject_nonphysical_joint_sources_and_measurements():
    data = _data()
    unit = identity(4)
    bad = RationalMatrix([[1, 1, 0, 0], [1, 0, 0, 0], [0]*4, [0]*4])
    for state in (unit, bad, identity(1), (0,)):
        with pytest.raises((TypeError, ValueError)):
            ExactQuantumWiringStrategy(**dict(data, preparations=(state, *data["preparations"][1:])))
    # A zero probability subspace of the state cannot exempt a bad effect.
    outside = RationalMatrix([[0]*4, [0, -1, 0, 0], [0]*4, [0]*4])
    for row in ((unit, unit), (outside, subtract(unit, outside))):
        data["responses"][0, 0] = (row,)
        with pytest.raises(ValueError):
            ExactQuantumWiringStrategy(**data)


def test_preflight_input_layout_before_positivity(monkeypatch):
    from nonlocalgames.protocols import quantum

    data = _data()
    cap = ExactBudget(max_joint_dimension=4, max_matrix_entries=336, max_psd_size=8,
                      max_parties=3, max_events=40)
    assert ExactQuantumWiringStrategy(**data, budget=cap).evaluate() == cycle_parity_quantum_strategy().evaluate()
    monkeypatch.setattr(quantum, "verify_psd_complex", lambda *a, **kw: pytest.fail("unexpected PSD"))
    for limit in (ExactBudget(max_parties=2), ExactBudget(max_joint_dimension=3),
                  ExactBudget(max_events=39), ExactBudget(max_psd_size=7),
                  ExactBudget(max_matrix_entries=335), ExactBudget(max_scalar_bits=4)):
        with pytest.raises(ExactBudgetExceeded):
            ExactQuantumWiringStrategy(**data, budget=limit)
    for bad in ((True, 2, 2), (2, -1, 2), (2, 2)):
        with pytest.raises(ValueError):
            ExactQuantumWiringStrategy(**dict(data, send_sizes=bad))


def test_cache_and_contraction_work_are_bounded_before_transfers(monkeypatch):
    from nonlocalgames.protocols import _quantum_cycles

    s = cycle_parity_quantum_strategy()
    # 18 transfers with 16 entries and four kept-index terms per entry.
    # Each three-cycle needs two 4x4 products and a trace. Each swap
    # needs one product and two traces (including the fixed receiver).
    work = 18*16*4 + 8*(2*(2*64+4) + 3*(64+8))
    assert s.evaluation_work() == work
    assert s.evaluate(max_work=work) == s.evaluate()

    arena = WiringArena(Scenario((1,), (2,)), [(0,)])
    unit = identity(4)
    states = (scale(unit, F(1, 4)),)
    tables = {(0, 0): ((unit, scale(unit, 0)),)}
    tight = ExactQuantumWiringStrategy(arena, (1,), (4,), states, tables,
                                       budget=ExactBudget(max_matrix_entries=48))
    monkeypatch.setattr(_quantum_cycles, "_transfer", lambda *a: pytest.fail("unexpected allocation"))
    with pytest.raises(ExactBudgetExceeded, match="transfers"):
        tight.evaluate()
    with pytest.raises(ExactBudgetExceeded, match="max_work"):
        s.evaluate(max_work=work-1)
    with pytest.raises(ValueError):
        s.evaluate(max_work=True)
