"""Exact score and word-algebra checks independent of any SOS discovery method."""
from dataclasses import replace
from fractions import Fraction as F
import json

import pytest

from nonlocalgames import Game, ResourceSpec, Scenario
from nonlocalgames.certificates.binary_sos import binary_sos_payload, verify_binary_sos
from nonlocalgames.claims import (
    ValueClaim, VerificationBudget, assess_value, make_evidence, verify_artifact,
)
from nonlocalgames.claims.types import EvidenceError
from nonlocalgames.core.identity import verifier_id


A0, A1, B0, B1 = (0, 0), (0, 1), (1, 0), (1, 1)


def _constant(value=0):
    return Game.from_rule(Scenario((1, 1), (2, 2)), lambda x, a: value)


def _unit_square(game):
    # Direct wire data: a one-term identity square certifying 1 >= 0.
    return {
        'schema': 'nonlocalgames.binary_sos.v1', 'game_id': verifier_id(game),
        'upper_bound': '1',
        'squares': [{'weight': '1', 'terms': [{'coefficient': '1', 'word': []}]}],
    }


def _signed_promise():
    def reward(x, a):
        left, right = (-1)**a[0], (-1)**a[1]
        if x == (0, 0):
            return -2 + 3*left - 6*right
        if x == (1, 1):
            return F(1, 2) + F(9, 2)*left*right
        return 100

    return Game.from_rule(Scenario((2, 2), (2, 2)), reward,
                          distribution={(0, 0): F(1, 3), (1, 1): F(2, 3)})


def test_signed_promise_has_both_marginals_and_cross_party_product():
    # The average score operator is -I/3 + A0 - 2 B0 + 3 A1 B1.
    game = _signed_promise()
    squares = [(F(1, 2), {(): 1, (A0,): -1}), (1, {(): 1, (B0,): 1}),
               (F(3, 2), {(A1,): 1, (B1,): -1})]
    payload = json.loads(json.dumps(binary_sos_payload(game, F(17, 3), squares)))
    upper = verify_binary_sos(replace(game, name='same verifier'), payload)
    assert type(upper) is F and upper == F(17, 3)
    # A promised-out row leaves the score unchanged but belongs to the identity.
    altered = replace(game, payoff=game.payoff[:4] + (0,) + game.payoff[5:])
    with pytest.raises(ValueError):
        verify_binary_sos(altered, payload)
    assert verify_binary_sos(altered, dict(payload, game_id=verifier_id(altered))) == upper
    played = replace(game, payoff=(0,) + game.payoff[1:])
    with pytest.raises(ValueError):
        verify_binary_sos(played, dict(payload, game_id=verifier_id(played)))


def test_adjoint_reverses_words_but_local_questions_do_not_commute():
    game = Game.from_rule(Scenario((2, 1), (2, 2)), lambda x, a: (-1)**a[0],
                          distribution={(1, 0): 1})
    # P = A0 (I - A1). P†P = 2(I - A1) even when [A0, A1] != 0.
    valid = [(F(1, 2), {(A0,): 1, (A0, A1): -1})]
    assert verify_binary_sos(game, binary_sos_payload(game, 1, valid)) == 1
    # P = (I - A1) A0 instead gives 2(I - A0 A1 A0).
    invalid = [(F(1, 2), {(A0,): 1, (A1, A0): -1})]
    with pytest.raises(ValueError):
        verify_binary_sos(game, binary_sos_payload(game, 1, invalid))


def test_empty_sum_for_negative_constant_and_exact_residual():
    game = _constant(-1)
    payload = binary_sos_payload(game, -1, [])
    assert verify_binary_sos(game, payload) == -1
    with pytest.raises(ValueError):
        verify_binary_sos(game, dict(payload, upper_bound=str(-1 - F(1, 10**400))))


@pytest.mark.parametrize('inputs,outputs', [
    ((1,), (2,)), ((1, 1, 1), (2, 2, 2)), ((1, 1), (2, 3)), ((1, 1), (1, 2)),
])
def test_rejects_unsupported_games_even_for_identity_square(inputs, outputs):
    game = Game.from_rule(Scenario(inputs, outputs), lambda x, a: 0)
    with pytest.raises(ValueError):
        verify_binary_sos(game, _unit_square(game))


@pytest.mark.parametrize('value', [False, True, 1, 1.0, None, '2/2', '1.0', '+1', ' 1', '1e0', '1/0'])
@pytest.mark.parametrize('field', ['upper_bound', 'weight', 'coefficient'])
def test_wire_scalars_require_canonical_rationals(field, value):
    game = _constant()
    payload = _unit_square(game)
    square = payload['squares'][0]
    record = {'upper_bound': payload, 'weight': square, 'coefficient': square['terms'][0]}[field]
    record[field] = value
    with pytest.raises(ValueError):
        verify_binary_sos(game, payload)


@pytest.mark.parametrize('weight', ['0', '-1'])
def test_nonpositive_weight_rejected_even_when_identity_balances(weight):
    game = _constant()
    payload = _unit_square(game)
    payload['upper_bound'] = payload['squares'][0]['weight'] = weight
    with pytest.raises(ValueError):
        verify_binary_sos(game, payload)


@pytest.mark.parametrize('word', [
    None, [0, 0], [[False, 0]], [[0, False]], [[1, 0.0]], [[2, 0]], [[0, -1]],
    [[1, 1]], [[0]], [[0, 0, 0]], [[0, 0], [1, 0], [0, 0]],
])
def test_rejects_invalid_generator_or_overlong_word_before_cancellation(word):
    game = _constant()
    payload = _unit_square(game)
    payload['squares'][0]['terms'][0]['word'] = word
    with pytest.raises(ValueError):
        verify_binary_sos(game, payload)


@pytest.mark.parametrize('change', [
    lambda p: p.update(schema='different'), lambda p: p.update(extra=True),
    lambda p: p['squares'][0].update(extra=True),
    lambda p: p['squares'][0]['terms'][0].update(extra=True),
    lambda p: p['squares'][0].update(weight='2'),
    lambda p: p['squares'][0]['terms'][0].update(coefficient='2'),
])
def test_modified_wire_record_fails_independent_check(change):
    game = _constant()
    payload = _unit_square(game)
    change(payload)
    with pytest.raises(ValueError):
        verify_binary_sos(game, payload)


def test_budget_bounds_table_and_total_square_expansion():
    game = Game.from_rule(Scenario((1, 1), (2, 2)),
                          lambda x, a: -4 if a == (0, 0) else 0)
    # P=(I+A)(I+B) satisfies P†P=4P. Two squares cost 2*4² products.
    terms = {(): 1, (A0,): 1, (B0,): 1, (A0, B0): 1}
    payload = binary_sos_payload(game, 0, [(F(1, 8), terms)]*2)
    assert verify_binary_sos(game, payload, budget=VerificationBudget(max_variables=40)) == 0
    constant = _constant()
    for game, payload, limit in [(game, payload, 22), (constant, binary_sos_payload(constant, 0, []), 3)]:
        with pytest.raises(EvidenceError) as error:
            verify_binary_sos(game, payload, budget=VerificationBudget(max_variables=limit))
        assert error.value.issue.code == 'budget_exceeded'


def test_admission_scopes_bound_and_preserves_operational_failures():
    game = _constant()
    payload = binary_sos_payload(game, 1, [(F(1, 121), {(): 11})])
    claim = ValueClaim(ResourceSpec('quantum_finite'), 'at_most', 1)
    source = ResourceSpec('quantum_commuting')
    artifact = make_evidence(game, source, 'binary_sos', payload)
    checked = verify_artifact(game, artifact)
    assert checked.upper == 1 and checked.lower is checked.attained_score is None
    assert assess_value(game, claim, [artifact]).truth == 'proved'
    for resource in ('quantum_finite', 'local', 'nonsignalling'):
        wrong = make_evidence(game, ResourceSpec(resource), 'binary_sos', payload)
        result = assess_value(game, claim, [wrong])
        assert result.execution == 'unsupported' and result.truth == 'unknown'
    forged = make_evidence(game, source, 'binary_sos', dict(payload, upper_bound='0'))
    result = assess_value(game, claim, [forged])
    assert result.execution == 'invalid_evidence' and result.truth == 'unknown'
    for budget in (VerificationBudget(max_wire_scalar_bits=5), VerificationBudget(max_wire_scalar_chars=3)):
        result = assess_value(game, claim, [artifact], budget=budget)
        assert result.execution == 'budget_exceeded' and result.truth == 'unknown'


def test_residual_growth_exhausts_work_budget_without_disproving_claim():
    # Each pair of weights sums to 1/8. Delaying the complements accumulates
    # more than 44 denominator bits despite individually small inputs.
    game = _constant()
    pairs = [(F(1, 8*p), F(p-1, 8*p)) for p in (101, 103, 107, 109, 113, 127, 131, 137)]
    budget = VerificationBudget(max_wire_scalar_bits=11)
    source = ResourceSpec('quantum_commuting')
    claim = ValueClaim(source, 'at_most', 1)

    def build(rows):
        payload = binary_sos_payload(game, 1, [(w, {(): 1}) for pair in rows for w in pair])
        return make_evidence(game, source, 'binary_sos', payload)

    assert assess_value(game, claim, [build(pairs)], budget=budget).truth == 'proved'
    delayed = build(zip(*pairs))
    limited = assess_value(game, claim, [delayed], budget=budget)
    assert limited.execution == 'budget_exceeded' and limited.truth == 'unknown'
    assert limited.issues[0].evidence_id == delayed.artifact_id
    assert assess_value(game, claim, [delayed]).truth == 'proved'


@pytest.mark.parametrize('bound', [0, 2])
def test_commutator_square_keeps_both_quartic_words(bound):
    game = Game.from_rule(Scenario((2, 1), (2, 2)), lambda x, a: 0)
    square = {(A0, A1): 1, (A1, A0): -1}
    with pytest.raises(ValueError, match="residual"):
        verify_binary_sos(game, binary_sos_payload(game, bound, [(1, square)]))
