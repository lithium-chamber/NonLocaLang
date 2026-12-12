"""Recomputed hashes never replace event, table, physicality or budget checks."""
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction as F

import pytest

from nonlocalgames.protocols.interactive import ReplayLimits, TwoProverProgram, TwoRoundProgram
from nonlocalgames.protocols.interactive.examples import split_bell_label, two_prover_bit_relay
from nonlocalgames.protocols.interactive.wire import (
    _identities, _tables, program_to_dict, replay_document,
)
from nonlocalgames.quantum.exact import ExactBudgetExceeded


@pytest.fixture
def separate():
    pair = two_prover_bit_relay()
    return program_to_dict(TwoProverProgram.from_tables(*pair, bob_questions_by_case=(0, 1, 0, 1)))


@pytest.fixture
def memory():
    return program_to_dict(TwoRoundProgram.from_tables(*split_bell_label("dephase")))


def _rehash(data):
    data.update(_identities(data["interface"], data["verifier"], data["strategy"]))
    return data


def _no_matrix(*args, **kwargs):
    pytest.fail("Matrix construction started before admission")


def test_independent_protocol_and_experiment_pins(memory, monkeypatch):
    retain = program_to_dict(TwoRoundProgram.from_tables(*split_bell_label()))
    assert replay_document(retain, expected_protocol_id=memory["protocol_id"]).result.acceptance_probability == 1
    assert replay_document(memory, expected_protocol_id=retain["protocol_id"]).result.acceptance_probability == F(1, 2)
    monkeypatch.setattr(_tables, "matrix_from_dict", _no_matrix)
    with pytest.raises(ValueError, match="expected ID"):
        replay_document(memory, expected_id=retain["experiment_id"])
    with pytest.raises(ValueError, match="protocol ID"):
        replay_document(memory, expected_id=memory["experiment_id"], expected_protocol_id="different")
    for key in ("schema", "interface_id", "protocol_id", "strategy_id", "experiment_id"):
        with pytest.raises(ValueError):
            replay_document({**memory, key: "changed"})
    with pytest.raises(ValueError):
        replay_document({**memory, "limits": {"max_dense_work": 100000000}})
    with pytest.raises(ValueError):
        replay_document(memory, max_bytes=100)


def test_counterfactual_forwarding_and_secret_read_rejected_after_rehash(separate):
    # x=0 implies Alice's y=1 is impossible, even with nonzero case prior.
    cases = separate["verifier"]["cases"]
    cases[0]["after_first"][1]["question"] = 1
    with pytest.raises(ValueError, match="CaseQuestion"):
        replay_document(_rehash(separate))
    cases[0]["probability"], cases[1]["probability"] = "0", "1/2"
    with pytest.raises(ValueError, match="CaseQuestion"):
        replay_document(_rehash(separate))
    cases[0]["after_first"][1]["question"] = 0
    # Transferring the prior from (x,coin)=(0,0) to (0,1) leaves only (1,1) winning.
    assert replay_document(_rehash(separate)).result.acceptance_probability == F(1, 4)
    separate["strategy"]["bob"][0]["alice_answer"] = 1
    with pytest.raises(ValueError):
        replay_document(_rehash(separate))


@pytest.mark.parametrize("change", [
    lambda d: d["interface"].update(question_rule="case_only"),
    lambda d: d["interface"]["dimensions"].update(first=True),
    lambda d: d["interface"]["dimensions"].update(second=1),
    lambda d: d["verifier"].update(bob_questions_by_case=[0]*4),
    lambda d: d["verifier"]["cases"][0].update(probability="2/8"),
    lambda d: d["verifier"]["cases"][0].update(probability=0.25),
    lambda d: d["verifier"]["cases"][0].update(question=False),
    lambda d: d["verifier"]["cases"][0]["state"]["real"][0].__setitem__(0, "0"),
    lambda d: d["verifier"]["cases"][0]["state"]["imag"][0].__setitem__(0, 0),
    lambda d: d["verifier"]["cases"][0]["after_first"][0]["accept"][0]["real"][0].__setitem__(0, "2"),
    lambda d: d["strategy"]["first"][0]["outcomes"][0][0].update(weight="0"),
    lambda d: d["strategy"]["first"][0]["outcomes"][0][0].update(weight=True),
    lambda d: d["strategy"]["final"][0].update(history=[0, 0, 0, 0]),
    lambda d: d["strategy"]["final"][0].update(history=[0, 1, 0]),
    lambda d: d["strategy"]["final"][0]["effects"][0]["real"][0].__setitem__(0, "1"),
])
def test_rehashed_invalid_memory_protocol(memory, change):
    change(memory)
    with pytest.raises((TypeError, ValueError)):
        replay_document(_rehash(memory))


def test_resigned_visibility_change_is_a_different_query(separate):
    other = deepcopy(separate)
    other["interface"]["question_rule"] = "after_answer"
    del other["verifier"]["bob_questions_by_case"]
    assert replay_document(_rehash(other)).result == replay_document(separate).result
    with pytest.raises(ValueError, match="protocol ID"):
        replay_document(other, expected_protocol_id=separate["protocol_id"])
    with pytest.raises(ValueError):
        replay_document(replay_document(separate).to_dict(include_transcripts=True))


def _limits(**options):
    defaults = ReplayLimits()
    return replace(defaults, exact=replace(defaults.exact, **options))


def test_preflight_dimensions_before_any_matrix(memory, separate, monkeypatch):
    monkeypatch.setattr(_tables, "matrix_from_dict", _no_matrix)
    for limits in (_limits(max_joint_dimension=3), _limits(max_psd_size=7)):
        with pytest.raises(ExactBudgetExceeded):
            replay_document(memory, limits=limits)
    with pytest.raises(ExactBudgetExceeded):
        replay_document(separate, limits=_limits(max_parties=1))


def test_aggregate_counts_and_work_apply_to_original_tables(memory, separate):
    # Four joint states, sixteen scalar acceptance tests, two Kraus operators,
    # four final effects. Matrix entries count complex scalars in both directions.
    entries = 4*16 + 16 + 2*4 + 4*16
    replay_document(memory, limits=_limits(max_matrix_entries=entries))
    for cap in (_limits(max_matrix_entries=entries-1), _limits(max_events=15),
                _limits(max_scalar_bits=2), ReplayLimits(max_dense_work=1),
                ReplayLimits(max_kraus_terms=1)):
        with pytest.raises(ExactBudgetExceeded):
            replay_document(memory, limits=cap)
    with pytest.raises(ExactBudgetExceeded):
        replay_document(separate, limits=ReplayLimits(max_kraus_terms=1))


def test_export_rejects_wrong_register_before_normalizing():
    program = TwoRoundProgram.from_tables(*split_bell_label())
    p, delivery, first, *rest = program.events
    forged = replace(program, events=(p, delivery, replace(first, register=p.second), *rest))
    with pytest.raises(ValueError, match="deliveries"):
        program_to_dict(forged)
