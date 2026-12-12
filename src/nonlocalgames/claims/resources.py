"""Set inclusions and separate, score-only reductions of restricted resources."""
from ..core.resources import Resource, ResourceSpec, StateConstraint

STANDARD_CHAIN = (Resource.LOCAL, Resource.QUANTUM_FINITE, Resource.QUANTUM_CLOSURE,
                  Resource.QUANTUM_COMMUTING, Resource.NONSIGNALLING)


def is_standard(resource):
    # Compare normalized dataclass fields, without serializing optional matrix data.
    return type(resource) is ResourceSpec and resource == ResourceSpec(resource.kind)


def includes(larger, smaller):
    """Set inclusion only; it must not be reused to infer attainment or membership."""
    return STANDARD_CHAIN.index(Resource(larger)) >= STANDARD_CHAIN.index(Resource(smaller))


def forces_product(caps):
    """At most one nontrivial Hilbert factor makes every joint state a product."""
    return caps is not None and sum(d > 1 for d in caps) <= 1


def linear_model(resource, parties):
    """Return a standard value model and its rule, or None when unsupported.

    All reductions here retain deterministic responses and give only local
    behaviors or mixtures thereof. They do not transport individual behaviors
    in the reverse direction. Explicit reconstruction guards new restrictions.
    """
    if is_standard(resource):
        return resource.kind, 'standard_value.v1'
    if type(resource) is not ResourceSpec or resource.fixed_state is not None:
        return None
    network = resource.network
    if network is not None and network.parties != parties:
        return None
    if resource.local_dimensions is not None and len(resource.local_dimensions) != parties:
        return None
    if resource.kind == Resource.LOCAL:
        expected = ResourceSpec('local', shared_randomness='forbidden', network=network)
        rule = 'classical_network_linear_value.v1' if network else 'private_local_linear_value.v1'
    elif resource.kind == Resource.QUANTUM_FINITE and resource.state_constraint == StateConstraint.PRODUCT:
        expected = ResourceSpec('quantum_finite', resource.local_dimensions, state_constraint='product',
                                shared_randomness=resource.shared_randomness,
                                measurement_class=resource.measurement_class, network=network)
        rule = 'product_network_linear_value.v1' if network else 'product_state_linear_value.v1'
    elif resource.kind == Resource.QUANTUM_FINITE and forces_product(resource.local_dimensions):
        # PPT cuts are automatic on products. Every stated cap is positive,
        # so deterministic projectors with trivial independent sources fit.
        expected = ResourceSpec('quantum_finite', resource.local_dimensions,
                                state_constraint=resource.state_constraint, ppt_cuts=resource.ppt_cuts,
                                shared_randomness=resource.shared_randomness,
                                measurement_class=resource.measurement_class, network=network)
        rule = 'at_most_one_nontrivial_factor_local_value.v1'
    else:
        return None
    return (Resource.LOCAL, rule) if resource == expected else None
