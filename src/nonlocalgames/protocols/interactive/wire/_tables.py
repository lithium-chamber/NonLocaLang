"""Wire tables for the two fixed schedules, using the exact complex matrix codec."""
from collections import Counter

from ....quantum.exact.budgets import bounded_dimension
from ....quantum.exact.scalars import exact_scalar, scalar_string
from ....quantum.exact.serialization import matrix_from_dict, matrix_to_dict
from .._plan import _bounded, _label
from ..events import TwoRoundProgram
from ..model import (
    BobMove, Continuation, FinalMove, FirstMove, KrausTerm, LocalHistory, LocalStrategy,
    PrivateCase, TwoProverProtocol, TwoProverStrategy, TwoRoundProtocol,
)
from ..two_prover_events import CaseQuestion, TwoProverProgram


def fields(data, *expected):
    if type(data) is not dict or data.keys() != set(expected):
        raise ValueError(f"Expected interactive fields {expected}")


def encode_tables(program, limits):
    """Lower only checked bindings into the canonical role order of each interface."""
    def matrix(value):
        return matrix_to_dict(value, budget=limits.exact)

    def scalar(value):
        return scalar_string(exact_scalar(value, max_bits=limits.exact.max_scalar_bits))

    def first(moves):
        return [{"question": move.question, "outcomes": [
            [{"weight": scalar(term.weight), "operator": matrix(term.operator)} for term in group]
            for group in move.outcomes]} for move in moves]

    def final(move):
        h = move.history
        return {"history": [h.first_question, h.first_answer, h.second_question],
                "effects": list(map(matrix, move.effects))}

    verifier = {}
    rule = "after_answer"
    if type(program) is TwoProverProgram:
        protocol, strategy = program.lower(limits=limits)
        schedule = "two_prover"
        dimensions = {"reference": protocol.reference_dimension,
                      "alice": protocol.alice_dimension, "bob": protocol.bob_dimension}
        select = program.events[5]
        if type(select) is CaseQuestion:
            rule = "case_only"
            verifier["bob_questions_by_case"] = list(select.by_case)
        moves = {"alice": first(strategy.alice),
                 "bob": [{"question": m.question, "effects": list(map(matrix, m.effects))}
                         for m in strategy.bob]}
    else:
        protocol, strategy = program.lower()
        schedule = "two_round"
        dimensions = {"reference": protocol.reference_dimension,
                      "first": protocol.message_dimension, "second": protocol.second_message_dimension}
        moves = {"first": first(strategy.first), "final": list(map(final, strategy.final))}
    verifier["cases"] = [
        {"probability": scalar(c.probability), "question": c.question, "state": matrix(c.state),
         "after_first": [{"question": v.question, "accept": list(map(matrix, v.accept))}
                         for v in c.after_first]} for c in protocol.cases]
    return {"schedule": schedule, "dimensions": dimensions, "question_rule": rule}, verifier, moves


class _Reader:
    """Bound nested arrays and cumulative matrix allocation during decoding."""

    def __init__(self, limits):
        self.exact = limits.exact
        self.max_kraus_terms = limits.max_kraus_terms
        self.counts = Counter()

    def array(self, values, name, *, kraus=False):
        if type(values) is not list or (not values and not kraus):
            raise ValueError(f"Invalid interactive array for {name}")
        self.counts[name] += len(values)
        _bounded(self.counts[name], self.max_kraus_terms if kraus else self.exact.max_events, name)
        return values

    def matrix(self, data, dimension):
        self.counts["entries"] += dimension**2
        _bounded(self.counts["entries"], self.exact.max_matrix_entries, "total matrix entries")
        return matrix_from_dict(data, dimension, budget=self.exact)

    def scalar(self, value):
        if type(value) is not str:
            raise ValueError("Interactive probabilities and weights require canonical rational strings")
        return exact_scalar(value, max_bits=self.exact.max_scalar_bits)

    def cases(self, rows, r, joint):
        for case in self.array(rows, "private cases"):
            fields(case, "probability", "question", "state", "after_first")
            continuations = []
            for v in self.array(case["after_first"], "continuations"):
                fields(v, "question", "accept")
                effects = tuple(self.matrix(e, r) for e in self.array(v["accept"], "transcript leaves"))
                continuations.append(Continuation(_label(v["question"]), effects))
            yield PrivateCase(self.scalar(case["probability"]), _label(case["question"]),
                              self.matrix(case["state"], joint), tuple(continuations))

    def first(self, rows, dim):
        for move in self.array(rows, "first moves"):
            fields(move, "question", "outcomes")
            outcomes = []
            for group in self.array(move["outcomes"], "instrument outcomes"):
                terms = []
                for term in self.array(group, "max_kraus_terms", kraus=True):
                    fields(term, "weight", "operator")
                    terms.append(KrausTerm(self.scalar(term["weight"]), self.matrix(term["operator"], dim)))
                outcomes.append(tuple(terms))
            yield FirstMove(_label(move["question"]), tuple(outcomes))

    def final(self, rows, dim, separate):
        for move in self.array(rows, "final moves"):
            fields(move, "question" if separate else "history", "effects")
            effects = tuple(self.matrix(e, dim) for e in self.array(move["effects"], "POVM outcomes"))
            if separate:
                yield BobMove(_label(move["question"]), effects)
            else:
                history = move["history"]
                if type(history) is not list or len(history) != 3:
                    raise ValueError("Local history requires exactly three labels")
                yield FinalMove(LocalHistory(*map(_label, history)), effects)


def decode_tables(interface, verifier, moves, limits):
    """Build only the typed schedule named by a fixed and validated interface."""
    reader = _Reader(limits)
    separate = interface["schedule"] == "two_prover"
    case_only = interface["question_rule"] == "case_only"
    if separate:
        _bounded(2, limits.exact.max_parties, "max_parties")
    early, late = ("alice", "bob") if separate else ("first", "second")
    final = "bob" if separate else "final"
    dims = interface["dimensions"]
    r, q1, q2 = (bounded_dimension(dims[name], limits.exact) for name in ("reference", early, late))
    joint = bounded_dimension(r*q1*q2, limits.exact)
    _bounded(2*joint, limits.exact.max_psd_size, "max_psd_size")
    fields(moves, early, final)
    by_case = None
    if case_only:
        fields(verifier, "cases", "bob_questions_by_case")
        labels = reader.array(verifier["bob_questions_by_case"], "case-only Bob questions")
        by_case = tuple(map(_label, labels))
    else:
        fields(verifier, "cases")
    cases = tuple(reader.cases(verifier["cases"], r, joint))
    first = tuple(reader.first(moves[early], q1))
    last = tuple(reader.final(moves[final], q2 if separate else q1*q2, separate))
    if separate:
        return TwoProverProgram.from_tables(
            TwoProverProtocol(reference_dimension=r, alice_dimension=q1, bob_dimension=q2, cases=cases),
            TwoProverStrategy(first, last), bob_questions_by_case=by_case)
    return TwoRoundProgram.from_tables(TwoRoundProtocol(r, q1, cases, q2), LocalStrategy(first, last))
