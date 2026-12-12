"""A rational three-source quantum realization of the five cycle-parity laws."""
from fractions import Fraction

from ..core.scalar_wire import parse_rational
from ..quantum.exact import RationalMatrix
from ..quantum.exact.algebra import add, identity, kron, scale, subtract
from ..quantum.exact.references import _cat_state, _pauli, _povm
from .cycle_parity import _ARENA
from .quantum import ExactQuantumWiringStrategy


def cycle_parity_quantum_strategy(r="39/50") -> ExactQuantumWiringStrategy:
    """Realize parity error (1−r²)/2 using one Bell pair and two independent bits.

    A prepares Φ+ on its kept and sent qubits. Each of B and C copies a
    private fair bit into both ports in the computational basis. A Z factor
    on a copied bit flips the output sign when that bit is one. These signs
    cancel in cycle parities and randomize the strings within each parity.
    """
    r = parse_rational(r)
    if not 0 <= r <= 1 or r**4 + r*r > 1:
        raise ValueError("Require 0 <= r <= 1 and r^4 + r^2 <= 1")

    bell = _cat_state(4, None)
    copied = RationalMatrix(tuple(
        tuple(Fraction(1, 2) if i == j and i in (0, 3) else 0 for j in range(4))
        for i in range(4)))
    x, _, z = _pauli(None)
    unit = identity(4)
    zz = kron(z, z)
    # Keys are (receiver, sender). Tensor order is kept ⊗ incoming. The
    # incoming observables at B and C square to (r⁴+r²) I on A's Bell arm.
    observables = {
        (0, 0): unit, (1, 1): unit, (2, 2): unit,
        (0, 1): zz,
        (0, 2): kron(x, z),
        (1, 0): kron(z, add(scale(z, -r*r), scale(x, -r))),
        (2, 0): kron(z, subtract(scale(z, r), scale(x, r*r))),
        (1, 2): scale(zz, r),
        (2, 1): scale(zz, -r),
    }
    responses = {key: (_povm(observable, None),) for key, observable in observables.items()}
    sizes = (2, 2, 2)
    return ExactQuantumWiringStrategy(_ARENA, sizes, sizes, (bell, copied, copied), responses)
