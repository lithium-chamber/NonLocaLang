"""Sufficient contract-level proofs of equality with the local linear value."""
from .resources import Resource, ResourceSpec, SharedRandomness, StateConstraint


def forces_product(caps):
    """At most one nontrivial Hilbert factor makes every joint state a product."""
    return caps is not None and sum(d > 1 for d in caps) <= 1


def _separable_source_rule(resource, parties):
    """Check each source after removing endpoints forced to have dimension one.

    Tracing out the other independent source factors preserves positivity
    under each specified partial transpose. A surviving pair can therefore
    use the 2×2 or 2×3 PPT criterion (Horodecki et al., quant-ph/9605038)
    when at least one declared cut separates its two endpoints.
    """
    graph = resource.network
    caps = resource.local_dimensions
    if graph is None and caps is None:
        return None
    sources = (range(parties),) if graph is None else graph.sources
    cuts = tuple(frozenset(cut) for cut in resource.ppt_cuts)
    used_ppt = False
    for source in sources:
        active = tuple(i for i in source if caps is None or caps[i] > 1)
        if len(active) < 2:
            continue
        if len(active) != 2 or caps is None or resource.state_constraint != StateConstraint.PPT:
            return None
        i, j = active
        if sorted((caps[i], caps[j])) not in ([2, 2], [2, 3]):
            return None
        if not any((i in cut) != (j in cut) for cut in cuts):
            return None
        used_ppt = True
    if used_ppt:
        return 'ppt_source_pairs_linear_value.v1' if graph else 'ppt_small_pair_linear_value.v1'
    return 'unshared_quantum_sources_linear_value.v1'


def local_value_rule(resource, parties):
    """Identify a proved linear-value reduction, never a behavior equivalence.

    Every covered model admits deterministic responses on trivial systems.
    A numerical state, even if close to separable, cannot supply the exact
    premise. Reconstruct the supported contract to reject additional fields.
    """
    if type(resource) is not ResourceSpec or resource.fixed_state is not None:
        return None
    graph, caps = resource.network, resource.local_dimensions
    if graph is not None and graph.parties != parties:
        return None
    if caps is not None and len(caps) != parties:
        return None
    if resource.kind == Resource.LOCAL:
        if resource != ResourceSpec('local', shared_randomness=resource.shared_randomness, network=graph):
            return None
        if graph is not None:
            return 'classical_network_linear_value.v1'
        if resource.shared_randomness == SharedRandomness.FORBIDDEN:
            return 'private_local_linear_value.v1'
        return 'standard_value.v1'
    if resource.kind != Resource.QUANTUM_FINITE:
        return None
    if resource != ResourceSpec('quantum_finite', caps, state_constraint=resource.state_constraint,
                                ppt_cuts=resource.ppt_cuts, shared_randomness=resource.shared_randomness,
                                measurement_class=resource.measurement_class, network=graph):
        return None
    if resource.state_constraint == StateConstraint.PRODUCT:
        return 'product_network_linear_value.v1' if graph else 'product_state_linear_value.v1'
    if forces_product(caps):
        return 'at_most_one_nontrivial_factor_local_value.v1'
    return _separable_source_rule(resource, parties)


def local_result_label(resource):
    """Keep the public resource label distinct from the reduction used to solve it."""
    if resource.network is not None:
        if resource.kind == Resource.LOCAL:
            return "classical_network"
        return "quantum_network_product" if resource.state_constraint == StateConstraint.PRODUCT else "quantum_network"
    if resource.kind == Resource.LOCAL:
        return "local_shared_randomness" if resource.shared_randomness == SharedRandomness.ALLOWED else "local_product"
    return "quantum_product" if resource.state_constraint == StateConstraint.PRODUCT else "quantum_finite"
