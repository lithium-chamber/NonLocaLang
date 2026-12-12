"""Exact observables and certificates for a common state under calibrated readouts."""
from collections.abc import Mapping, Set
from dataclasses import dataclass
from fractions import Fraction
from itertools import islice

from ..quantum.exact import ExactBudgetExceeded, RationalMatrix
from ..quantum.exact.budgets import coerce_budget
from ..quantum.exact.scalars import exact_scalar


@dataclass(frozen=True, slots=True)
class ReadoutTask:
    """Determine tr(target ρ) from the ordered tr(E_i ρ) for every density ρ.

    Each E_i is one trusted effect, possibly from a different measurement.
    Positivity and physical bounds are checked at decision and proof admission.
    """
    target: RationalMatrix
    effects: tuple[RationalMatrix, ...]

    def __post_init__(self):
        if not isinstance(self.target, RationalMatrix) or type(self.effects) is not tuple:
            raise TypeError("Expected a rational target and an ordered tuple of readout effects")
        for effect in self.effects:
            if not isinstance(effect, RationalMatrix):
                raise TypeError("Each effect must be a RationalMatrix")
            if effect.dimension != self.target.dimension:
                raise ValueError("Readout and target dimensions must agree")


@dataclass(frozen=True, slots=True)
class Recovery:
    """Proposed affine expression, with one coefficient per effect in task order."""
    offset: Fraction
    coefficients: tuple[Fraction, ...]

    def recover(self, probabilities, *, budget=None) -> Fraction:
        """Evaluate the formula on exact probabilities. Does not establish joint feasibility."""
        b = coerce_budget(budget)
        if type(self.coefficients) is not tuple:
            raise TypeError("Recovery coefficients must be a tuple")
        n = len(self.coefficients)
        if n > b.max_events:
            raise ExactBudgetExceeded("Recovery exceeds max_events")
        if isinstance(probabilities, (str, bytes, bytearray, Mapping, Set)):
            raise TypeError("Supply probabilities as separate exact scalars")
        observations = tuple(islice(iter(probabilities), n + 1))
        if len(observations) != n:
            raise ValueError("Supply one probability per readout effect")
        value = exact_scalar(self.offset, max_bits=b.max_scalar_bits)
        for coefficient, observation in zip(self.coefficients, observations, strict=True):
            p = exact_scalar(observation, max_bits=b.max_scalar_bits)
            if not 0 <= p <= 1:
                raise ValueError("Readout probabilities must lie in [0, 1]")
            c = exact_scalar(coefficient, max_bits=b.max_scalar_bits)
            value = exact_scalar(value + c*p, max_bits=b.max_scalar_bits)
        return value


@dataclass(frozen=True, slots=True)
class Ambiguity:
    """Two supplied states proposed to agree on all effects and disagree on the target."""
    first: RationalMatrix
    second: RationalMatrix


@dataclass(frozen=True, slots=True)
class ReadoutResult:
    """A checked universal recovery rule or an explicit indistinguishable pair."""
    task_id: str
    certificate: Recovery | Ambiguity
    common_probabilities: tuple[Fraction, ...] | None = None
    target_values: tuple[Fraction, Fraction] | None = None

    @property
    def identifiable(self) -> bool:
        return isinstance(self.certificate, Recovery)
