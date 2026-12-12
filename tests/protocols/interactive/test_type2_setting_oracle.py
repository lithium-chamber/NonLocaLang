"""Independent Pauli certificates for the least set of trusted Type 2 readouts."""
from fractions import Fraction
from itertools import product

from nonlocalgames.identifiability import Ambiguity, LeastSettings, Recovery, verify_least_settings
from nonlocalgames.protocols.interactive.type2_diagnostics import type2_readout_task
from nonlocalgames.quantum.exact import RationalMatrix
from nonlocalgames.quantum.exact.algebra import trace_product


def _parity(mask, x):
    return (mask & x).bit_count() % 2


def _recovery(mask, t):
    # (k + C_Z + C_X - C_Y)/4. In ZZ the first two terms together
    # count twice the mass of identical words in the target sector.
    zz = tuple(Fraction(int(a == b and _parity(mask, a) == t), 2)
               for a, b in product(range(4), repeat=2))
    # In both calibrated settings each answer is 2*parity + sign_bit.
    xx = tuple(Fraction((-1)**(a + b), 4) if a//2 == b//2 == t else Fraction(0)
               for a, b in product(range(4), repeat=2))
    return Recovery(Fraction(0), zz + xx + tuple(-v for v in xx))


def _omission(mask, setting):
    # In local (parity, free) order take L = I ⊗ Z, Z ⊗ X or I ⊗ Y,
    # respectively. Set D = L ⊗ L for ZZ and PX, and D = -L ⊗ L for PY.
    # The free bit orders the two words within each sector numerically.
    free_mask = 1 if mask == 2 else 2
    shift = 0 if setting == "ZZ" else {1: 2, 2: 1, 3: 3}[mask]
    sign_mask = mask if setting == "PX" else free_mask

    def state(sign):
        # Y|f> = i(-1)^f |1-f>, so -Y ⊗ Y is a real signed permutation.
        # Apply (I + sign*D)/16 directly to each basis column in Bob ⊗ Alice order.
        rows = [[Fraction(0)]*16 for _ in range(16)]
        for b, a in product(range(4), repeat=2):
            col = 4*b + a
            row = 4*(b ^ shift) + (a ^ shift)
            rows[col][col] = Fraction(1, 16)
            rows[row][col] += Fraction(sign * (-1)**_parity(sign_mask, a ^ b), 16)
        return RationalMatrix(rows)

    return Ambiguity(state(-1), state(1))


def _check(mask, t):
    task = type2_readout_task(mask, t, calibrated=True)
    pairs = tuple(_omission(mask, setting) for setting in ("ZZ", "PX", "PY"))
    support = tuple(5*x for x in range(4) if _parity(mask, x) == t)
    for omitted, pair in zip((0, 4, 5), pairs, strict=True):
        for state, expected in ((pair.first, 0), (pair.second, Fraction(1, 8))):
            assert sum(state.real[i][j] for i in support for j in support) / 2 == expected
        assert all(trace_product(e, pair.first) == (Fraction(1, 16), 0)
                   for i, e in enumerate(task.effects) if i//16 != omitted)
    proof = LeastSettings(selected=(0, 4, 5), recovery=_recovery(mask, t), omissions=pairs)
    assert verify_least_settings(task, (16,)*6, proof).status == "least"


def test_analytic_settings_certificate_for_odd_parity_of_both_bits():
    _check(3, 1)
