"""Checked value bounds for finite tensor-product POVM models with local dimension caps."""
from dataclasses import dataclass, field

from ..core.resources import Resource, ResourceSpec
from ..core.value_reductions import forces_product
from .resources import includes, linear_model
from .types import DimensionGapInterval, DimensionInterval

_DETERMINISTIC_CHECKERS = ('deterministic_score.v1', 'local_enumeration_replay.v1')
_FINITE_ATTAINMENT_CHECKERS = ('rational_quantum_strategy.v1', 'rational_xor_primal_clifford.v1')


def dimension_only(resource):
    return (type(resource) is ResourceSpec and resource.kind == Resource.QUANTUM_FINITE
            and resource.local_dimensions is not None
            and resource == ResourceSpec(Resource.QUANTUM_FINITE, resource.local_dimensions))


def _attainment_rule(check, caps):
    if not check.is_proof or check.attained_score is None:
        return None
    if check.resource == Resource.LOCAL and check.checker in _DETERMINISTIC_CHECKERS:
        return 'deterministic_embedding_dimension_one.v1'
    actual = check.actual_dimensions
    if (check.resource == Resource.QUANTUM_FINITE and check.checker in _FINITE_ATTAINMENT_CHECKERS
            and actual is not None and len(actual) == len(caps)
            and all(d <= cap for d, cap in zip(actual, caps))):
        return 'finite_witness_dimension_fit.v1'
    return None


def dimension_interval(bundle, caps, target_id):
    """Select fitting points and an upper bound valid under the ordered caps."""
    candidates = []
    for check in bundle.checks:
        rule = _attainment_rule(check, caps)
        if rule is not None:
            candidates.append((check.attained_score, check.artifact_id, rule))
    lower = max((score for score, _, _ in candidates), default=None)
    lower_refs = tuple(sorted({ref for score, ref, _ in candidates if score == lower}))
    rules = {rule for score, _, rule in candidates if score == lower}
    local = forces_product(caps)
    model = Resource.LOCAL if local else Resource.QUANTUM_FINITE
    bound = next(i for i in bundle.intervals if i.resource == model)
    if local:
        rules.add('at_most_one_nontrivial_factor_local_value.v1')
    elif bound.upper is not None:
        rules.add('unrestricted_upper_to_dimension_cap.v1')
    interval = DimensionInterval(Resource.QUANTUM_FINITE, lower, bound.upper,
                                 lower_refs, bound.upper_refs, target_resource_id=target_id,
                                 local_dimensions=caps)
    return interval, tuple(sorted(rules))


@dataclass(frozen=True)
class GapModel:
    """Equality compares values after reduction, independent of the derivation rule."""
    kind: Resource
    caps: tuple[int, ...] | None
    rule: str = field(compare=False)


def gap_model(spec, parties):
    """Return a comparable standard model, any remaining caps, and the value rule."""
    if dimension_only(spec):
        caps = spec.local_dimensions
        if len(caps) != parties:
            return None
        if not forces_product(caps):
            return GapModel(Resource.QUANTUM_FINITE, caps, 'dimension_bounded_povm.v1')
    standard = linear_model(spec, parties)
    if standard is None:
        return None
    kind, rule = standard
    return GapModel(kind, None, rule)


def ordered_gap(high, low):
    """Compare the two effective value scopes, including any remaining caps."""
    a, b = high.caps, low.caps
    if not includes(high.kind, low.kind):
        return False
    if a is None or low.kind == Resource.LOCAL:
        return True
    return b is not None and all(x >= y for x, y in zip(a, b, strict=True))


def gap_interval(bundle, spec, identifier, model):
    kind, rule = model.kind, model.rule
    if dimension_only(spec):
        source, rules = dimension_interval(bundle, spec.local_dimensions, identifier)
    else:
        source = next(i for i in bundle.intervals if i.resource == kind)
        rules = ()
    interval = DimensionGapInterval(
        resource=spec.kind, target_resource_id=identifier, local_dimensions=spec.local_dimensions,
        value_model=kind, rule=rule, lower=source.lower, upper=source.upper,
        lower_refs=source.lower_refs, upper_refs=source.upper_refs)
    return interval, tuple(sorted({rule, *rules}))
