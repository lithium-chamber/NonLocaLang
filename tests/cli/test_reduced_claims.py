"""Linear-value reductions keep distinct query identities and original evidence scopes."""
import json
from pathlib import Path

import pytest

from nonlocalgames import ResourceSpec
from nonlocalgames.claims import (
    GapClaim, ValueClaim, claim_id, claim_to_dict, evidence_to_dict, make_evidence,
)
from nonlocalgames.cli import main
from nonlocalgames.core.identity import resource_id, verifier_id
from nonlocalgames.core.serialization import to_dict
from nonlocalgames.discovery import representative_evidence, xor3_game
from nonlocalgames.networks import SourceNetwork
from nonlocalgames.quantum.states import FixedState


GAME = xor3_game(10)
QUANTUM = ResourceSpec("quantum_finite")
PRODUCT = ResourceSpec("quantum_finite", state_constraint="product")
PRIVATE = ResourceSpec("local", shared_randomness="forbidden")
GRAPH = SourceNetwork(2, ((1, 0),))
NETWORK = ResourceSpec("local", network=GRAPH, shared_randomness="forbidden")
PRODUCT_NETWORK = ResourceSpec("quantum_finite", (1, 3), measurement_class="projective",
                               state_constraint="product", network=GRAPH, shared_randomness="forbidden")


@pytest.fixture(scope="module")
def witnesses():
    return representative_evidence(10)


def _files(folder, claim, artifacts):
    folder.mkdir(exist_ok=True)
    paths = []
    definition = claim_to_dict(GAME, claim)
    assert definition["schema"] == "nonlocalgames.claim_definition.v1"
    for name, data in (("game", to_dict(GAME)), ("definition", definition),
                       ("evidence", [evidence_to_dict(a) for a in artifacts])):
        path = folder / name
        path.write_text(json.dumps(data), encoding="utf-8")
        paths.append(str(path))
    return paths


def _run(capsys, *args):
    main(list(args))
    return json.loads(capsys.readouterr().out)


def _scope(receipt, *targets):
    assert receipt["schema"] == "nonlocalgames.reduced_claim_assessment.v1"
    assert receipt["execution"] == "completed"
    assert receipt["target_resource_ids"] == [resource_id(r) for r in targets]
    for row, resource in zip(receipt["intervals"], targets, strict=True):
        assert row["target_resource_id"] == resource_id(resource)
        assert row["resource"] == resource.kind.value
        assert row["value_model"] == ("quantum_finite" if resource == QUANTUM else "local")
        assert isinstance(row["rule"], str) and row["rule"]
    return receipt["intervals"]


@pytest.mark.parametrize("target", [PRIVATE, NETWORK, PRODUCT, PRODUCT_NETWORK])
def test_linear_threshold_replays_only_the_local_value(tmp_path, capsys, witnesses, target):
    local, point = witnesses
    claim = ValueClaim(target, "at_least", "4/5")
    receipt = _run(capsys, "claim", *_files(tmp_path, claim, witnesses))
    assert receipt["claim_id"] == claim_id(GAME, claim) and receipt["truth"] == "disproved"
    bound, = _scope(receipt, target)
    assert bound["lower"] == bound["upper"] == "7/9"
    assert bound["lower_refs"] == bound["upper_refs"] == [local.artifact_id]
    # The entangled witness still attains its unrestricted score on the very same verifier.
    assert {c["artifact_id"]: c["resource"] for c in receipt["checks"]} == {
        local.artifact_id: "local", point.artifact_id: "quantum_finite"}


def test_catalog_pools_a_gap_only_against_its_exact_restricted_contract(tmp_path, capsys, witnesses):
    local, point = witnesses
    claim = GapClaim(QUANTUM, PRODUCT)
    other = GapClaim(QUANTUM, PRODUCT_NETWORK)
    args = ["catalog", "--pool", "--include-inputs", "--verifier-id", verifier_id(GAME)]
    for index, (question, artifact) in enumerate(((claim, local), (claim, point), (other, point))):
        args.extend(["--bundle", *_files(tmp_path / str(index), question, [artifact])])
    result = _run(capsys, *args)
    assert result["matched_questions"] == 2 and result["summary"]["pooled_attempts"] == 1
    questions = {q["claim_id"]: q for q in result["questions"]}
    joined, separate = (questions[claim_id(GAME, c)] for c in (claim, other))
    assert separate["status"] == "unknown" and separate["pooled"] is None
    _scope(separate["members"][0]["assessment"], QUANTUM, PRODUCT_NETWORK)
    assert joined["definition"] == claim_to_dict(GAME, claim)
    assert [m["assessment"]["truth"] for m in joined["members"]] == ["unknown", "unknown"]
    assert joined["artifacts"] == {a.artifact_id: evidence_to_dict(a) for a in witnesses}
    pooled = joined["pooled"]
    receipt = pooled["assessment"]
    assert receipt["truth"] == joined["status"] == "proved"
    high, low = _scope(receipt, QUANTUM, PRODUCT)
    assert high["lower"] == "187/225" and high["lower_refs"] == [point.artifact_id]
    assert high["upper"] is None
    assert low["upper"] == low["lower"] == "7/9" and low["upper_refs"] == [local.artifact_id]
    ordered = sorted(witnesses, key=lambda a: a.artifact_id)
    assert receipt == _run(capsys, "claim", *_files(tmp_path, claim, ordered))


def test_commuting_upper_but_no_entangled_lower_transfers_to_product(tmp_path, capsys):
    _, point, dual = representative_evidence(10, tight=True)
    claim = ValueClaim(PRODUCT, "at_least", "5/6")
    paths = _files(tmp_path, claim, (point, dual))
    # Legacy v1 resource documents omit the network field.
    path = Path(paths[1])
    definition = json.loads(path.read_text(encoding="utf-8"))
    definition["resource"].pop("network")
    definition["resource"]["schema"] = "nonlocalgames.resource.v1"
    path.write_text(json.dumps(definition), encoding="utf-8")
    receipt = _run(capsys, "claim", *paths)
    bound, = _scope(receipt, PRODUCT)
    assert receipt["truth"] == "unknown"
    assert bound["lower"] is None and bound["lower_refs"] == []
    assert bound["upper"] == "5/6" and bound["upper_refs"] == [dual.artifact_id]


def test_reduction_never_licenses_a_relabelled_proof_or_a_fixed_state(tmp_path, capsys, witnesses):
    local, point = witnesses
    for target, original in ((NETWORK, local), (PRODUCT, point)):
        artifact = make_evidence(GAME, target, original.kind, original.payload)
        claim = ValueClaim(target, "at_least", "7/9")
        receipt = _run(capsys, "claim", *_files(tmp_path, claim, [artifact]))
        assert receipt["execution"] == "unsupported" and receipt["truth"] == "unknown"
    fixed = ResourceSpec("quantum_finite", state_constraint="product",
                         fixed_state=FixedState([[1]], (1, 1)))
    claim = ValueClaim(fixed, "at_most", "7/9")
    receipt = _run(capsys, "claim", *_files(tmp_path, claim, [local]))
    assert receipt["execution"] == "unsupported" and receipt["truth"] == "unknown"


def test_binding_refuses_a_substituted_product_contract(tmp_path, capsys, witnesses):
    paths = _files(tmp_path, GapClaim(QUANTUM, PRODUCT), witnesses)
    path = Path(paths[1])
    definition = json.loads(path.read_text(encoding="utf-8"))
    definition["lower"]["measurement_class"] = "projective"
    path.write_text(json.dumps(definition), encoding="utf-8")
    with pytest.raises(SystemExit) as error:
        main(["claim", *paths])
    output = capsys.readouterr()
    assert error.value.code == 2 and not output.out and "identity" in output.err
