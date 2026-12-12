"""Which complete calibrated settings are indispensable for observable recovery?"""
from dataclasses import dataclass
from hashlib import sha256
from typing import Literal

from ..core.identity import canonical_json
from ..core.numeric_data import positive_budget
from ..quantum.exact import ExactBudgetExceeded
from ..quantum.exact.algebra import add
from ..quantum.exact.budgets import coerce_budget
from .decision import _Elimination, _propose
from .model import Ambiguity, ReadoutTask, Recovery
from .verify import _admit, _check, _fingerprint


@dataclass(frozen=True, slots=True)
class LeastSettings:
    """One recovery and a full-minus-one ambiguity for each selected setting."""

    selected: tuple[int, ...]
    recovery: Recovery
    omissions: tuple[Ambiguity, ...]


@dataclass(frozen=True, slots=True)
class NoLeastSettings:
    """Two sufficient subsets whose intersection does not determine the target."""

    selected: tuple[int, ...]
    recovery: Recovery
    omitted: int
    alternative: Recovery
    intersection: Ambiguity


@dataclass(frozen=True, slots=True)
class SettingsResult:
    task_id: str
    status: Literal["least", "no_least", "insufficient"]
    certificate: LeastSettings | NoLeastSettings | Ambiguity


def _without(indices, omitted):
    return tuple(i for i in indices if i != omitted)


def _settings_id(readout_id, sizes):
    key = canonical_json({"readout_id": readout_id, "sizes": sizes})
    return "nonlocalgames.trusted_settings.v1:" + sha256(key.encode()).hexdigest()


class _Settings:
    """Validate the full collection once, then restrict the ordered effects by block."""

    def __init__(self, task, sizes, budget, max_settings):
        if not isinstance(task, ReadoutTask) or type(sizes) is not tuple:
            raise TypeError("Expected a ReadoutTask and tuple of setting sizes")
        if len(sizes) > positive_budget(max_settings, "max_settings"):
            raise ExactBudgetExceeded("Measurement count exceeds max_settings")
        if any(type(n) is not int or n < 1 for n in sizes) or sum(sizes) != len(task.effects):
            raise ValueError("Positive setting sizes must partition the ordered effects")
        self.b = coerce_budget(budget)
        self.unit = _admit(task, self.b)
        self.task = task
        self.all = tuple(range(len(sizes)))
        self.blocks = []
        start = 0
        for size in sizes:
            block = task.effects[start:start+size]
            total = block[0]
            for effect in block[1:]:
                total = add(total, effect, budget=self.b)
            if total != self.unit:
                raise ValueError("Each setting must be a complete POVM")
            self.blocks.append(block)
            start += size
        self.task_id = _settings_id(_fingerprint(task, self.b), sizes)

    def subset(self, indices):
        effects = tuple(e for i in indices for e in self.blocks[i])
        return ReadoutTask(self.task.target, effects)

    def proof(self, indices, certificate, kind):
        if type(certificate) is not kind:
            raise TypeError(f"Expected a {kind.__name__} certificate")
        result = _check(self.subset(indices), certificate, self.unit, self.b)
        return result.certificate

    def verify(self, certificate):
        if type(certificate) is Ambiguity:
            self.proof(self.all, certificate, Ambiguity)
            return SettingsResult(self.task_id, "insufficient", certificate)
        if type(certificate) not in (LeastSettings, NoLeastSettings):
            raise TypeError("Expected a settings certificate")
        selected = certificate.selected
        if (type(selected) is not tuple or len(selected) > len(self.all)
                or any(type(i) is not int or i not in self.all for i in selected)
                or tuple(sorted(set(selected))) != selected):
            raise ValueError("Selected settings must be distinct, increasing and in range")
        recovery = self.proof(selected, certificate.recovery, Recovery)
        if type(certificate) is LeastSettings:
            omissions = certificate.omissions
            if type(omissions) is not tuple or len(omissions) != len(selected):
                raise ValueError("Require one omission witness per selected setting")
            for i, witness in zip(selected, omissions, strict=True):
                self.proof(_without(self.all, i), witness, Ambiguity)
            return SettingsResult(self.task_id, "least", LeastSettings(selected, recovery, omissions))
        i = certificate.omitted
        if type(i) is not int or i not in selected:
            raise ValueError("The omitted setting must belong to the selected subset")
        alternative = self.proof(_without(self.all, i), certificate.alternative, Recovery)
        self.proof(_without(selected, i), certificate.intersection, Ambiguity)
        proof = NoLeastSettings(selected, recovery, i, alternative, certificate.intersection)
        return SettingsResult(self.task_id, "no_least", proof)


def verify_least_settings(task, sizes, certificate, *, budget=None, max_settings=32):
    """Check the supplied recovery and ambiguity proofs without subset search."""
    return _Settings(task, sizes, budget, max_settings).verify(certificate)


def decide_least_settings(task, sizes, *, budget=None, max_updates=2_000_000,
                          max_settings=32) -> SettingsResult:
    """Find a sufficient subset contained in every sufficient subset, if one exists.

    Each setting is a contiguous block of effects summing to identity. An
    elimination budget applies across all subsets examined in the search.
    There are at most 1 + 2*len(sizes) span tests. Exhaustion raises an error.
    """
    cap = positive_budget(max_updates, "max_updates")
    collection = _Settings(task, sizes, budget, max_settings)
    solver = _Elimination(collection.b, cap)

    def propose(indices):
        return _propose(collection.subset(indices), collection.unit, collection.b, solver)

    selected = collection.all
    recovery = propose(selected)
    if isinstance(recovery, Ambiguity):
        return collection.verify(recovery)
    omissions = []
    for i in collection.all:
        smaller = _without(selected, i)
        result = propose(smaller)
        if isinstance(result, Recovery):
            selected, recovery = smaller, result
            continue
        # Failure to delete i locally does not yet prove that every
        # sufficient subset requires i. Restore all other settings first.
        alternative = result if selected == collection.all else propose(_without(collection.all, i))
        if isinstance(alternative, Recovery):
            return collection.verify(NoLeastSettings(selected, recovery, i, alternative, result))
        omissions.append(alternative)
    return collection.verify(LeastSettings(selected, recovery, tuple(omissions)))
