"""Check exactly which low-dimensional source contracts imply a local linear value."""
from fractions import Fraction as F
from itertools import combinations

import numpy as np
import pytest

from nonlocalgames import Game, Resource, ResourceSpec, Scenario
from nonlocalgames.analysis import certify_quantum_strategy
from nonlocalgames.claims import (
    GapClaim, ValueClaim, assess_gap, assess_value, assessment_to_dict, claim_from_dict,
    claim_id, claim_to_dict, make_evidence,
)
from nonlocalgames.core.identity import resource_id
from nonlocalgames.games import chsh
from nonlocalgames.networks import SourceNetwork
from nonlocalgames.quantum import FixedState
from nonlocalgames.quantum.exact import ExactQuantumStrategy, exact_chsh_strategy
from nonlocalgames.quantum.exact.algebra import identity


_Q = ResourceSpec("quantum_finite")
_LOCAL = ResourceSpec("local")
_TRIANGLE = SourceNetwork(3, ((0, 1), (1, 2), (2, 0)))
_ALL_CUTS = ((0,), (1,), (2,))


def _ppt(dims, cuts, **kwargs):
    return ResourceSpec("quantum_finite", dims, state_constraint="ppt", ppt_cuts=cuts, **kwargs)


def _network(dims, sources, *, cuts=(), product=False):
    return ResourceSpec("quantum_finite", dims, shared_randomness="forbidden",
                        network=SourceNetwork(3, sources), ppt_cuts=cuts,
                        state_constraint="ppt" if cuts else "product" if product else "any")


@pytest.fixture(scope="module")
def chsh_proofs():
    game = chsh()
    local = make_evidence(game, _LOCAL, "local_enumeration",
                          {"strategy": ((0, 0), (0, 0)), "value": "3/4"})
    point = certify_quantum_strategy(game, exact_chsh_strategy())
    return local, make_evidence(game, _Q, "quantum_strategy", point.witness)


@pytest.fixture(scope="module")
def signed():
    # The last two parties play CHSH with rewards -2 and -5. The spectator
    # has one input and one output. Every local table loses at least one edge.
    def reward(x, a):
        return -2 if (a[1] ^ a[2]) == x[1] * x[2] else -5

    game = Game.from_rule(Scenario((1, 2, 2), (1, 2, 2)), reward)
    local = make_evidence(game, _LOCAL, "local_enumeration",
                          {"strategy": ((0,), (0, 0), (0, 0)), "value": "-11/4"})
    return game, local


def _check_local(game, spec, local, value):
    claim = ValueClaim(spec, "at_most", value)
    restored = claim_from_dict(game, claim_to_dict(game, claim))
    assert restored == claim
    result = assess_value(game, restored, (local,))
    assert result.truth == "proved" and result.execution == "completed"
    assert result.schema == "nonlocalgames.reduced_claim_assessment.v1"
    assert result.claim_id == claim_id(game, claim)
    assert result.target_resource_ids == (resource_id(spec),)
    interval, = result.intervals
    assert interval.target_resource_id == resource_id(spec)
    assert interval.resource == Resource.QUANTUM_FINITE and interval.value_model == Resource.LOCAL
    assert interval.lower == interval.upper == value
    assert interval.lower_refs == interval.upper_refs == (local.artifact_id,)
    assert result.checks[0].resource == Resource.LOCAL
    equality = assess_gap(game, GapClaim(spec, _LOCAL))
    assert equality.execution == "completed" and equality.truth == "disproved"


def _unsupported(game, spec, evidence):
    threshold = assess_value(game, ValueClaim(spec, "at_most", 1), evidence)
    gap = assess_gap(game, GapClaim(_Q, spec), evidence)
    for result in (threshold, gap):
        assert result.truth == "unknown" and result.execution == "unsupported"


@pytest.mark.parametrize("spec", [
    _ppt((2, 2), ((0,),)),
    _ppt((2, 3), ((1,),), shared_randomness="forbidden"),
    _ppt((3, 2), ((0,),), measurement_class="projective"),
    _ppt((2, 3), ((0,),), network=SourceNetwork(2, ((1, 0),)), shared_randomness="forbidden"),
])
def test_chsh_gap_keeps_exact_ppt_scope_and_entangled_witness_separate(chsh_proofs, spec):
    game = chsh()
    local, point = chsh_proofs
    _check_local(game, spec, local, F(3, 4))
    point_only = assess_value(game, ValueClaim(spec, "at_least", "4/5"), (point,))
    assert point_only.execution == "completed" and point_only.truth == "unknown"
    assert point_only.intervals[0].lower is None
    for higher in (_Q, ResourceSpec("quantum_finite", (2, 2))):
        claim = GapClaim(higher, spec, "1/10")
        result = assess_gap(game, claim, chsh_proofs)
        assert result.execution == "completed" and result.truth == "proved"
        ids = (resource_id(higher), resource_id(spec))
        assert result.target_resource_ids == ids
        assert result.claim_id == claim_id(game, claim)
        high, low = assessment_to_dict(result)["intervals"]
        assert (high["target_resource_id"], low["target_resource_id"]) == ids
        assert high["resource"] == low["resource"] == "quantum_finite"
        assert high["value_model"] == "quantum_finite" and low["value_model"] == "local"
        assert high["lower_refs"] == [point.artifact_id]
        assert low["lower_refs"] == low["upper_refs"] == [local.artifact_id]


@pytest.mark.parametrize("spec", [
    _ppt((1, 2, 3), ((1,),)),
    _ppt((1, 3, 2), ((0, 2),)),
    _network((1, 2, 3), ((0, 2, 1),), cuts=((2,),)),
    _network((4, 2, 3), ((0,), (2, 1)), cuts=((1,),)),
    _network((2, 3, 2), ((0, 1), (2, 1), (1, 2)), cuts=((1,),)),
    _network((1, 8, 9), ((1, 0), (0, 2))),
    _network(None, ()),
    _network(None, ((0,), (1,), (0,), (2,))),
    _network(None, ((2,), (1,)), cuts=((0,),)),
    _network(None, ((0, 1, 2),), product=True),
])
def test_source_by_source_analysis_on_a_signed_score(signed, spec):
    game, local = signed
    _check_local(game, spec, local, F(-11, 4))


def test_triangle_requires_a_separating_cut_for_every_edge(signed):
    game, local = signed
    claims = set()
    for n in range(1, 4):
        for cuts in combinations(_ALL_CUTS, n):
            spec = _network((2, 2, 2), _TRIANGLE.sources, cuts=cuts)
            claims.add(claim_id(game, ValueClaim(spec, "at_most", "-11/4")))
            # A single cut leaves the opposite pair unconstrained.
            if n == 1:
                _unsupported(game, spec, (local,))
            else:
                _check_local(game, spec, local, F(-11, 4))
    assert len(claims) == 7


@pytest.mark.parametrize("spec", [
    _ppt((1, 2, 2), ((0,),)),
    _ppt((1, 2, 3), ((1, 2),)),
    _ppt((2, 2, 2), _ALL_CUTS),
    _network((1, 2, 3), ((1, 2, 0),), cuts=((0,),)),
    _network((1, 2, 2), ((0, 1), (1, 2))),
    _network((2, 2, 2), ((0, 1, 2),), cuts=_ALL_CUTS),
    _network((2, 3, 3), _TRIANGLE.sources, cuts=_ALL_CUTS),
    _network((2, 2, 4), ((0, 1), (2, 0)), cuts=_ALL_CUTS),
    _network(None, ((0, 1),), cuts=((0,),)),
    _network(None, ((0,), (1, 2))),
])
def test_no_reduction_from_an_idle_cut_or_one_uncovered_source(signed, spec):
    game, local = signed
    _unsupported(game, spec, (local,))


def test_transposing_a_trivial_spectator_allows_a_bell_pair(signed):
    game, local = signed
    pair = exact_chsh_strategy()
    # The first tensor factor has dimension one, so its partial transpose
    # acts as the identity on the entire density matrix.
    padded = ExactQuantumStrategy(pair.state, (((identity(1),),), *pair.measurements))
    assert padded.dimensions == (1, 2, 2)
    assert padded.score(game) > F(-11, 4)
    spectator = _ppt(padded.dimensions, ((0,),))
    separates_pair = _ppt(padded.dimensions, ((1,),))
    _unsupported(game, spectator, (local,))
    _check_local(game, separates_pair, local, F(-11, 4))
    assert resource_id(spectator) != resource_id(separates_pair)


@pytest.mark.parametrize("spec", [
    _ppt((2, 4), ((0,),)), _ppt((4, 2), ((0,),)), _ppt((3, 3), ((1,),)),
    _ppt(None, ((1,),)), _ppt((1, 2, 2), ((1,),)),
    _ppt((2, 2), ((0,),), fixed_state=FixedState(np.eye(4)/4, (2, 2))),
])
def test_large_unbounded_mismatched_or_numerically_fixed_states_remain_unsupported(chsh_proofs, spec):
    _unsupported(chsh(), spec, chsh_proofs)


def test_undeclared_party_count_cannot_make_an_improper_ppt_cut_valid():
    one_party = Game.from_rule(Scenario((1,), (2,)), lambda x, a: a[0])
    for cuts in (((0,),), ((1,),)):
        _unsupported(one_party, _ppt(None, cuts), ())


def test_query_reduction_does_not_extend_raw_evidence_admission(chsh_proofs):
    game = chsh()
    spec = _ppt((2, 2), ((0,),))
    for artifact in chsh_proofs:
        rebound = make_evidence(game, spec, artifact.kind, artifact.payload)
        receipt = assess_gap(game, GapClaim(_Q, spec), (rebound,))
        assert receipt.truth == "unknown" and receipt.execution == "unsupported"
        assert not receipt.verified_evidence
    hint = make_evidence(game, spec, "numerical_hint", {"guarantee": "exact", "value": "1"})
    result = assess_value(game, ValueClaim(spec, "at_least", "4/5"), (hint,))
    assert result.execution == "completed" and result.truth == "unknown"
    assert result.numerical_hints == (hint.artifact_id,)
