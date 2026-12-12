"""Independent certificate checks using full operators and exact Born traces."""
from hashlib import sha256

from ..core.identity import canonical_json
from ..quantum.exact import ExactBudgetExceeded, RationalMatrix, verify_psd_complex
from ..quantum.exact.algebra import add, identity, scale, subtract, trace_product
from ..quantum.exact.budgets import coerce_budget
from ..quantum.exact.scalars import exact_scalar
from ..quantum.exact.serialization import matrix_to_dict
from .model import Ambiguity, ReadoutResult, ReadoutTask, Recovery

SCHEMA = "nonlocalgames.trusted_readout.v1"


def _fingerprint(task, b):
    # Stream length-prefixed matrices, starting with the target. Matrix
    # order fixes the correspondence between effects and coefficients.
    digest = sha256()
    for matrix in (task.target, *task.effects):
        data = canonical_json(matrix_to_dict(matrix, budget=b)).encode()
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return SCHEMA + ":" + digest.hexdigest()


def _admit(task, b):
    if not isinstance(task, ReadoutTask):
        raise TypeError("Expected a ReadoutTask")
    d = task.target.dimension
    if len(task.effects) > b.max_events:
        raise ExactBudgetExceeded("Readout count exceeds max_events")
    if (1 + len(task.effects)) * d*d > b.max_matrix_entries:
        raise ExactBudgetExceeded("Readout matrices exceed max_matrix_entries")
    if 2*d > b.max_psd_size:
        raise ExactBudgetExceeded("Readout realification exceeds max_psd_size")
    task.target.check_budget(b)
    for effect in task.effects:
        effect.check_budget(b)
    if not task.target.is_hermitian():
        raise ValueError("Readout target must be Hermitian")
    unit = identity(d, budget=b)
    for effect in task.effects:
        verify_psd_complex(effect, budget=b)
        verify_psd_complex(subtract(unit, effect, budget=b), budget=b)
    return unit


def _verify_recovery(task, proof, unit, b):
    if type(proof.coefficients) is not tuple or len(proof.coefficients) != len(task.effects):
        raise ValueError("Supply exactly one recovery coefficient per effect")
    offset = exact_scalar(proof.offset, max_bits=b.max_scalar_bits)
    coefficients = tuple(exact_scalar(c, max_bits=b.max_scalar_bits) for c in proof.coefficients)
    recovered = scale(unit, offset, budget=b)
    for coefficient, effect in zip(coefficients, task.effects, strict=True):
        if coefficient:
            recovered = add(recovered, scale(effect, coefficient, budget=b), budget=b)
    if recovered != task.target:
        raise ValueError("Recovery does not reproduce the target operator")
    return ReadoutResult(_fingerprint(task, b), Recovery(offset, coefficients))


def _expectation(operator, state, b):
    real, imag = trace_product(operator, state, budget=b)
    if imag:
        raise ArithmeticError("Non-real expectation of a Hermitian operator")
    return real


def _verify_ambiguity(task, proof, b):
    for state in (proof.first, proof.second):
        if not isinstance(state, RationalMatrix):
            raise TypeError("Ambiguity witnesses must be rational density matrices")
        if state.dimension != task.target.dimension:
            raise ValueError("Ambiguity witness dimension differs from the task")
        if state.trace(budget=b) != (1, 0):
            raise ValueError("Ambiguity witness must have trace one")
        verify_psd_complex(state, budget=b)
    observations = []
    for effect in task.effects:
        value = _expectation(effect, proof.first, b)
        if value != _expectation(effect, proof.second, b):
            raise ValueError("States disagree on a calibrated effect")
        observations.append(value)
    values = (_expectation(task.target, proof.first, b), _expectation(task.target, proof.second, b))
    if values[0] == values[1]:
        raise ValueError("States must differ on the target expectation")
    return ReadoutResult(_fingerprint(task, b), proof, tuple(observations), values)


def _check(task, certificate, unit, b):
    if type(certificate) is Recovery:
        return _verify_recovery(task, certificate, unit, b)
    if type(certificate) is Ambiguity:
        return _verify_ambiguity(task, certificate, b)
    raise TypeError("Expected a Recovery or Ambiguity certificate")


def verify_identifiability(task, certificate, *, budget=None) -> ReadoutResult:
    """Check any proposed recovery or ambiguity without performing span elimination."""
    b = coerce_budget(budget)
    return _check(task, certificate, _admit(task, b), b)
