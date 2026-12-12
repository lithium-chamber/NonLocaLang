"""Data-only conversion of bounded, nonrecursive readout proof forms."""
from ..core.numeric_data import positive_budget
from ..quantum.exact import ExactBudgetExceeded, RationalMatrix
from ..quantum.exact.scalars import exact_scalar, scalar_string
from ..quantum.exact.serialization import matrix_from_dict, matrix_to_dict
from .model import Ambiguity, Recovery
from .settings import LeastSettings, NoLeastSettings


def fields(data, *names):
    if type(data) is not dict or data.keys() != set(names):
        raise ValueError(f"Expected readout fields {names}")


def bounded(items, count, label, *, kind=list):
    if type(items) is not kind:
        raise TypeError(f"Expected a {kind.__name__} for {label}")
    if len(items) > count:
        raise ExactBudgetExceeded(f"Too many {label}")
    return items


class ProofCodec:
    """Count all supplied ambiguity matrices together, even for repeated omissions."""

    def __init__(self, budget, max_settings):
        self.b = budget
        self.max_settings = positive_budget(max_settings, "max_settings")
        self.entries = 0

    def _charge(self, d):
        self.entries += d*d
        if self.entries > self.b.max_matrix_entries:
            raise ExactBudgetExceeded("Readout proof exceeds max_matrix_entries")

    def _write_matrix(self, matrix):
        if not isinstance(matrix, RationalMatrix):
            raise TypeError("Expected a rational density matrix")
        self._charge(matrix.dimension)
        return matrix_to_dict(matrix, budget=self.b)

    def _write_pair(self, pair):
        if type(pair) is not Ambiguity:
            raise TypeError("Expected an ambiguity")
        return {"kind": "ambiguity", "first": self._write_matrix(pair.first),
                "second": self._write_matrix(pair.second)}

    def _write_formula(self, formula):
        if type(formula) is not Recovery:
            raise TypeError("Expected a recovery")
        coefficients = bounded(formula.coefficients, self.b.max_events, "coefficients", kind=tuple)

        def text(x):
            return scalar_string(exact_scalar(x, max_bits=self.b.max_scalar_bits))

        return {"kind": "recovery", "offset": text(formula.offset),
                "coefficients": list(map(text, coefficients))}

    def encode(self, certificate):
        if type(certificate) is Ambiguity:
            return self._write_pair(certificate)
        if type(certificate) is Recovery:
            return self._write_formula(certificate)
        if type(certificate) not in (LeastSettings, NoLeastSettings):
            raise TypeError("Expected a readout certificate")
        selected = bounded(certificate.selected, self.max_settings, "settings", kind=tuple)
        parts = {"selected": list(selected), "recovery": self._write_formula(certificate.recovery)}
        if type(certificate) is LeastSettings:
            pairs = bounded(certificate.omissions, self.max_settings, "omissions", kind=tuple)
            return {"kind": "least", **parts, "omissions": list(map(self._write_pair, pairs))}
        return {"kind": "no_least", **parts, "omitted": certificate.omitted,
                "alternative": self._write_formula(certificate.alternative),
                "intersection": self._write_pair(certificate.intersection)}

    def _read_pair(self, data, d):
        fields(data, "kind", "first", "second")
        if data["kind"] != "ambiguity":
            raise ValueError("Expected an ambiguity")
        self._charge(d)
        self._charge(d)
        return Ambiguity(matrix_from_dict(data["first"], d, budget=self.b),
                         matrix_from_dict(data["second"], d, budget=self.b))

    def _read_formula(self, data):
        fields(data, "kind", "offset", "coefficients")
        if data["kind"] != "recovery":
            raise ValueError("Expected a recovery")
        coefficients = bounded(data["coefficients"], self.b.max_events, "coefficients")

        def scalar(x):
            if type(x) is not str:
                raise ValueError("Recovery scalars require canonical rational strings")
            return exact_scalar(x, max_bits=self.b.max_scalar_bits)

        return Recovery(scalar(data["offset"]), tuple(map(scalar, coefficients)))

    def decode(self, data, d):
        if type(data) is not dict:
            raise ValueError("Expected a readout certificate object")
        kind = data.get("kind")
        if kind == "ambiguity":
            return self._read_pair(data, d)
        if kind == "recovery":
            return self._read_formula(data)
        if kind not in ("least", "no_least"):
            raise ValueError("Unknown readout certificate kind")
        extra = ("omissions",) if kind == "least" else ("omitted", "alternative", "intersection")
        fields(data, "kind", "selected", "recovery", *extra)
        selected = tuple(bounded(data["selected"], self.max_settings, "settings"))
        recovery = self._read_formula(data["recovery"])
        if kind == "least":
            pairs = bounded(data["omissions"], self.max_settings, "omissions")
            return LeastSettings(selected, recovery, tuple(self._read_pair(p, d) for p in pairs))
        return NoLeastSettings(selected, recovery, data["omitted"],
                               self._read_formula(data["alternative"]),
                               self._read_pair(data["intersection"], d))
