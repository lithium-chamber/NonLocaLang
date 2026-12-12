"""Set inclusions and separate, score-only reductions of restricted resources."""
from ..core.resources import Resource, ResourceSpec
from ..core.value_reductions import local_value_rule

STANDARD_CHAIN = (Resource.LOCAL, Resource.QUANTUM_FINITE, Resource.QUANTUM_CLOSURE,
                  Resource.QUANTUM_COMMUTING, Resource.NONSIGNALLING)


def is_standard(resource):
    # Compare normalized dataclass fields, without serializing optional matrix data.
    return type(resource) is ResourceSpec and resource == ResourceSpec(resource.kind)


def includes(larger, smaller):
    """Set inclusion only; it must not be reused to infer attainment or membership."""
    return STANDARD_CHAIN.index(Resource(larger)) >= STANDARD_CHAIN.index(Resource(smaller))


def linear_model(resource, parties):
    """Select a standard model by exact equality of linear values only."""
    if is_standard(resource):
        return resource.kind, 'standard_value.v1'
    rule = local_value_rule(resource, parties)
    return None if rule is None else (Resource.LOCAL, rule)
