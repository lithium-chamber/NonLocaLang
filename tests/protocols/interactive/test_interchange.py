"""Successful exact replay and the distinctions preserved by the four identities."""
from dataclasses import asdict, replace
from fractions import Fraction as F
import json

from nonlocalgames.protocols.interactive import (
    FinalMove, LocalHistory, LocalStrategy, TwoProverProgram, TwoRoundProgram, TwoRoundProtocol,
    replay, replay_two_prover,
)
from nonlocalgames.protocols.interactive.examples import (
    delayed_basis, split_bell_label, two_prover_bit_relay,
)
from nonlocalgames.protocols.interactive.hypercube import hypercube_slice
from nonlocalgames.protocols.interactive.noisy_memory import noisy_split_bell_label
from nonlocalgames.protocols.interactive.retained_phase import retained_verifier_phase
from nonlocalgames.protocols.interactive.wire import program_to_dict, replay_document
from nonlocalgames.quantum.exact.algebra import identity, kron, scale


IDS = ("interface_id", "protocol_id", "strategy_id", "experiment_id")


def _round_trip(program, score, rule="after_answer"):
    single = isinstance(program, TwoRoundProgram)
    original = (replay if single else replay_two_prover)(program)
    assert original.acceptance_probability == score
    data = json.loads(json.dumps(program_to_dict(program), allow_nan=False))
    checked = replay_document(data, expected_id=data["experiment_id"])
    assert checked.program.lower() == program.lower()
    assert checked.result == original
    ids = {key: getattr(checked, key) for key in IDS}
    assert ids == {key: data[key] for key in IDS}
    assert len(set(ids.values())) == 4 and all(ids.values())
    summary = {"schema": "nonlocalgames.interactive_result.v1", **ids,
               "schedule": "two_round" if single else "two_prover", "question_rule": rule,
               "acceptance_probability": str(score), "leaf_count": len(original.transcripts),
               "guarantee": "exact_strategy_score"}
    assert checked.to_dict() == summary
    leaves = [{**asdict(t), "probability": str(t.probability), "accepted_mass": str(t.accepted_mass)}
              for t in original.transcripts]
    assert checked.to_dict(include_transcripts=True) == {**summary, "transcripts": leaves}
    return checked


def _changed(left, right):
    return {key for key in IDS if getattr(left, key) != getattr(right, key)}


def test_complex_kraus_and_terminal_effects_and_explicit_zero_map():
    pair = noisy_split_bell_label("phase_plus", readout="xy_parity")
    _round_trip(TwoRoundProgram.from_tables(*pair), F(17, 26))
    pair = retained_verifier_phase("conjugate")
    _round_trip(TwoProverProgram.from_tables(*pair, bob_questions_by_case=(0,)), F(9, 25),
                "case_only")
    late = _round_trip(TwoRoundProgram.from_tables(*delayed_basis()), 1)
    impossible = [t for t in late.result.transcripts if t.history.first_answer == 1]
    assert len(impossible) == 8 and all(t.probability == t.accepted_mass == 0 for t in impossible)


def test_delivery_order_and_local_register_names_have_no_wire_identity():
    for program in (TwoRoundProgram.from_tables(*split_bell_label("dephase")),
                    TwoProverProgram.from_tables(*two_prover_bit_relay())):
        events = list(program.events)
        reference = replace(events[0].reference, name="private_reference")
        for i in (0, 10):
            events[i] = replace(events[i], reference=reference)
        for i in (1, 6):
            events[i], events[i+1] = events[i+1], events[i]
        renamed = replace(program, events=tuple(events))
        assert renamed != program and renamed.lower() == program.lower()
        assert program_to_dict(renamed) == program_to_dict(program)
        checked = _round_trip(renamed, F(1, 2))
        assert program_to_dict(checked.program) == program_to_dict(program)


def test_answer_dependent_and_case_only_declarations_share_tables_and_all_leaves():
    pair = two_prover_bit_relay()
    general = _round_trip(TwoProverProgram.from_tables(*pair), F(1, 2))
    fixed = TwoProverProgram.from_tables(*pair, bob_questions_by_case=(0, 1, 0, 1))
    committed = _round_trip(fixed, F(1, 2), "case_only")
    assert general.program.lower() == committed.program.lower()
    assert general.result == committed.result
    assert _changed(general, committed) == {"interface_id", "protocol_id", "experiment_id"}
    forwarded = TwoProverProgram.from_tables(*two_prover_bit_relay(forward_answer=True))
    assert _changed(general, _round_trip(forwarded, 1)) == {"protocol_id", "experiment_id"}


def test_counterfactual_verifier_effect_is_bound_even_on_an_impossible_leaf():
    protocol, strategy = two_prover_bit_relay()
    original = _round_trip(TwoProverProgram.from_tables(protocol, strategy), F(1, 2))
    case, *rest = protocol.cases
    possible, impossible = case.after_first  # Alice answers 0 with certainty here.
    altered = replace(impossible, accept=impossible.accept[::-1])
    case = replace(case, after_first=(possible, altered))
    other = TwoProverProgram.from_tables(replace(protocol, cases=(case, *rest)), strategy)
    changed = _round_trip(other, F(1, 2))
    assert original.result == changed.result
    assert _changed(original, changed) == {"protocol_id", "experiment_id"}


def test_adding_an_unused_private_qubit_preserves_the_local_strategy_id():
    protocol, strategy = split_bell_label()
    original = _round_trip(TwoRoundProgram.from_tables(protocol, strategy), 1)
    unit = identity(2)
    mixed = scale(unit, F(1, 2))
    cases = []
    for case in protocol.cases:
        ack, = case.after_first
        follow = replace(ack, accept=tuple(kron(unit, e) for e in ack.accept))
        cases.append(replace(case, state=kron(mixed, case.state), after_first=(follow,)))
    lifted = replace(protocol, reference_dimension=2, cases=tuple(cases))
    other = _round_trip(TwoRoundProgram.from_tables(lifted, strategy), 1)
    assert original.result == other.result
    assert _changed(original, other) == {"interface_id", "protocol_id", "experiment_id"}


def test_different_channels_with_identical_bell_transcripts_have_distinct_strategy_ids():
    damping, twirl = (_round_trip(TwoRoundProgram.from_tables(*noisy_split_bell_label(channel)),
                                  F(81, 169)) for channel in ("damping", "pauli_twirl"))
    assert damping.result == twirl.result
    assert _changed(damping, twirl) == {"strategy_id", "experiment_id"}


def test_same_preparation_and_messages_under_different_ownership_schedules():
    protocol, strategy = two_prover_bit_relay()
    separate = _round_trip(TwoProverProgram.from_tables(protocol, strategy), F(1, 2))
    # All quantum wires are trivial. One prover may ignore its earlier history
    # and use the same coin-indexed readout as Bob on every local history.
    final = tuple(FinalMove(LocalHistory(x, y, v), strategy.bob[v].effects)
                  for x in range(2) for y in range(2) for v in range(2))
    single = TwoRoundProgram.from_tables(TwoRoundProtocol(1, 1, protocol.cases),
                                         LocalStrategy(strategy.alice, final))
    shared = _round_trip(single, F(1, 2))
    assert _changed(separate, shared) == set(IDS)


def test_hypercube_round_trip_preserves_private_cases_and_shared_bob_table():
    program = TwoProverProgram.from_tables(*hypercube_slice())
    data = json.loads(json.dumps(program_to_dict(program)))
    checked = replay_document(data)
    protocol, strategy = checked.program.lower()
    assert (protocol, strategy) == program.lower()
    assert len(protocol.cases) == 40 and len(strategy.bob) == 4
    assert checked.result.acceptance_probability == 1
    assert len(checked.result.transcripts) == 232
    assert {t.private_case for t in checked.result.transcripts} == set(range(40))
