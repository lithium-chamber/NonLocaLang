"""Check both sufficiency and necessity against independent Type 2 protocol replay."""
from fractions import Fraction

from nonlocalgames.identifiability import decide_least_settings, verify_least_settings
from nonlocalgames.protocols.interactive.type2_diagnostics import (
    diagnose_type2, type2_preparation, type2_readout_task,
)


def _replay(state, proof):
    result = diagnose_type2(state, mask=1, parity=0)
    r = result.readouts
    tables = (r.zz, r.hh, r.zh, r.hz, r.parity_x, r.parity_y)
    cells = tuple(p for i in proof.selected for row in tables[i] for p in row)
    # For mask 01 and parity 0 the target is (|00,00⟩ + |10,10⟩)/√2.
    overlap = sum(state.real[i][j] for i in (0, 10) for j in (0, 10)) / 2
    assert proof.recovery.recover(cells) == result.trusted_fidelity == overlap
    return tables, overlap


def test_zz_and_two_parity_settings_suffice_and_each_is_indispensable():
    task = type2_readout_task(1, 0, calibrated=True)
    sizes = (16,) * 6
    result = decide_least_settings(task, sizes)
    assert result.status == "least"
    checked = verify_least_settings(task, sizes, result.certificate)
    assert checked == result
    proof = checked.certificate
    assert proof.selected == (0, 4, 5)
    assert len(proof.recovery.coefficients) == 48
    state = type2_preparation(1, 0, coherence=Fraction(1, 3))
    assert _replay(state, proof)[1] == Fraction(2, 3)
    for omitted, pair in zip(proof.selected, proof.omissions, strict=True):
        left, first = _replay(pair.first, proof)
        right, second = _replay(pair.second, proof)
        assert first != second
        # Every cell of the other five settings agrees, including HH, ZH and HZ.
        assert [i for i in range(6) if left[i] != right[i]] == [omitted]
