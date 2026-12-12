"""Conservative claim inference from rechecked artifacts and explicit inclusions."""
from hashlib import sha256

from ..core.identity import canonical_json, resource_id, verifier_id
from ..core.scalar_wire import scalar_string
from .resources import includes, linear_model
from .admission import verify_evidence_bundle
from .dimensions import dimension_interval, dimension_only, gap_interval, gap_model, ordered_gap
from .types import (ClaimAssessment, ClaimIssue, DimensionClaimAssessment, DimensionGapAssessment,
                    ExecutionStatus, GapClaim, ReducedClaimAssessment, ReducedInterval,
                    TruthStatus, ValueClaim, ValueRelation,
                    VerificationBudget)


def claim_id(game, claim):
    if not isinstance(claim, (ValueClaim, GapClaim)):
        raise TypeError('Expected ValueClaim or GapClaim')
    payload = {'game_id': verifier_id(game), 'threshold': scalar_string(claim.threshold)}
    if isinstance(claim, ValueClaim):
        payload.update(kind='value', resource=resource_id(claim.resource), relation=claim.relation.value)
    elif isinstance(claim, GapClaim):
        payload.update(kind='gap_greater', higher=resource_id(claim.higher), lower=resource_id(claim.lower))
    else:
        raise TypeError('Expected ValueClaim or GapClaim')
    digest = sha256(canonical_json(payload).encode('utf-8')).hexdigest()
    return 'nonlocalgames.claim.v1:' + digest


def _failure(game, claim, code, message, evidence_id=None):
    return ClaimAssessment(claim_id(game, claim), verifier_id(game), TruthStatus.UNKNOWN, code,
                           issues=(ClaimIssue(code, message, evidence_id),))


def _threshold_verdict(claim, interval):
    lower, upper, threshold = interval.lower, interval.upper, claim.threshold
    truth = TruthStatus.UNKNOWN
    if claim.relation == ValueRelation.AT_LEAST:
        if lower is not None and lower >= threshold:
            truth = TruthStatus.PROVED
        elif upper is not None and upper < threshold:
            truth = TruthStatus.DISPROVED
    else:
        if upper is not None and upper <= threshold:
            truth = TruthStatus.PROVED
        elif lower is not None and lower > threshold:
            truth = TruthStatus.DISPROVED
    return truth


def _dimension_value(game, claim, artifacts, budget):
    if budget is not None and not isinstance(budget, VerificationBudget):
        raise TypeError('Expected VerificationBudget')
    caps = claim.resource.local_dimensions
    scope = dict(claim_id=claim_id(game, claim), game_id=verifier_id(game),
                 local_dimensions=caps, target_resource_id=resource_id(claim.resource))
    if len(caps) != game.scenario.parties:
        issue = ClaimIssue(ExecutionStatus.UNSUPPORTED, 'Dimension bounds must match the party count')
        return DimensionClaimAssessment(**scope, truth=TruthStatus.UNKNOWN, execution=issue.code, issues=(issue,))
    bundle = verify_evidence_bundle(game, artifacts, budget=budget)
    scope.update(verified_evidence=bundle.verified_evidence, numerical_hints=bundle.numerical_hints,
                 checks=bundle.checks)
    if bundle.execution != ExecutionStatus.COMPLETED:
        return DimensionClaimAssessment(**scope, truth=TruthStatus.UNKNOWN, execution=bundle.execution,
                                        issues=bundle.issues)
    interval, rules = dimension_interval(bundle, caps, scope['target_resource_id'])
    if _crossed(interval.lower, interval.upper):
        issue = ClaimIssue(ExecutionStatus.CONFLICT, 'Fitting witness exceeds the scoped dimension upper bound')
        return DimensionClaimAssessment(**scope, truth=TruthStatus.UNKNOWN, execution=issue.code,
                                        issues=(issue,))
    return DimensionClaimAssessment(**scope, truth=_threshold_verdict(claim, interval),
                                    execution=ExecutionStatus.COMPLETED, intervals=(interval,), derivation=rules)


def _gap_verdict(threshold, high, low):
    if high.lower is not None and low.upper is not None and high.lower - low.upper > threshold:
        return TruthStatus.PROVED
    if high.upper is not None and low.lower is not None and high.upper - low.lower <= threshold:
        return TruthStatus.DISPROVED
    return TruthStatus.UNKNOWN


def _crossed(lower, upper):
    return lower is not None and upper is not None and lower > upper


def _dimension_gap(game, claim, artifacts, budget):
    if budget is not None and not isinstance(budget, VerificationBudget):
        raise TypeError('Expected VerificationBudget')
    targets = claim.higher, claim.lower
    ids = tuple(map(resource_id, targets))
    scope = dict(claim_id=claim_id(game, claim), game_id=verifier_id(game), target_resource_ids=ids)
    models = tuple(gap_model(spec, game.scenario.parties) for spec in targets)
    if None in models or not ordered_gap(*models):
        issue = ClaimIssue(ExecutionStatus.UNSUPPORTED, 'Unsupported or unordered dimension gap endpoints')
        return DimensionGapAssessment(**scope, truth=TruthStatus.UNKNOWN, execution=issue.code,
                                      issues=(issue,))
    bundle = verify_evidence_bundle(game, artifacts, budget=budget)
    scope.update(verified_evidence=bundle.verified_evidence, numerical_hints=bundle.numerical_hints,
                 checks=bundle.checks)
    if bundle.execution != ExecutionStatus.COMPLETED:
        return DimensionGapAssessment(**scope, truth=TruthStatus.UNKNOWN, execution=bundle.execution,
                                      issues=bundle.issues)
    (high, high_rules), (low, low_rules) = (
        gap_interval(bundle, spec, identifier, model)
        for spec, identifier, model in zip(targets, ids, models, strict=True))
    equal = models[0] == models[1]
    if (_crossed(high.lower, high.upper) or _crossed(low.lower, low.upper)
            or _crossed(low.lower, high.upper) or (equal and _crossed(high.lower, low.upper))):
        issue = ClaimIssue(ExecutionStatus.CONFLICT, 'Contradictory scoped dimension gap intervals')
        return DimensionGapAssessment(**scope, truth=TruthStatus.UNKNOWN, execution=issue.code,
                                      issues=(issue,))
    rules = tuple(f'{side}:{rule}' for side, group in (('higher', high_rules), ('lower', low_rules))
                  for rule in group)
    if equal:
        truth = TruthStatus.DISPROVED
        rules += ('equal_dimension_values_gap_zero.v1',)
    else:
        truth = _gap_verdict(claim.threshold, high, low)
    return DimensionGapAssessment(**scope, truth=truth, execution=ExecutionStatus.COMPLETED,
                                  intervals=(high, low), derivation=bundle.derivation + rules)


def _assess_linear(game, claim, artifacts, budget):
    if budget is not None and not isinstance(budget, VerificationBudget):
        raise TypeError('Expected VerificationBudget')
    resources = (claim.resource,) if isinstance(claim, ValueClaim) else (claim.higher, claim.lower)
    models = tuple(linear_model(r, game.scenario.parties) for r in resources)
    if None in models:
        return _failure(game, claim, ExecutionStatus.UNSUPPORTED,
                        'No supported linear value rule for this resource and scenario')
    kinds = tuple(kind for kind, _ in models)
    if isinstance(claim, GapClaim) and not includes(*kinds):
        return _failure(game, claim, ExecutionStatus.UNSUPPORTED,
                        'This gap claim does not follow the supported resource inclusion order')

    # The original envelopes always pass through ordinary proof admission.
    # Only the requested value intervals are eligible for reduction.
    bundle = verify_evidence_bundle(game, artifacts, budget=budget)
    reduced = any(rule != 'standard_value.v1' for _, rule in models)
    rules = bundle.derivation
    truth = TruthStatus.UNKNOWN
    intervals = bundle.intervals
    if bundle.execution == ExecutionStatus.COMPLETED:
        bounds = {i.resource: i for i in bundle.intervals}
        intervals = tuple(bounds[kind] for kind in kinds)
        if isinstance(claim, ValueClaim):
            truth = _threshold_verdict(claim, intervals[0])
        elif kinds[0] == kinds[1]:
            truth = TruthStatus.DISPROVED
            rules += ('equal_reduced_values_gap_zero.v1' if reduced else 'identical_resource_gap_zero',)
        else:
            truth = _gap_verdict(claim.threshold, *intervals)

    receipt = dict(claim_id=claim_id(game, claim), game_id=bundle.game_id, truth=truth,
                   execution=bundle.execution, verified_evidence=bundle.verified_evidence,
                   numerical_hints=bundle.numerical_hints, issues=bundle.issues, checks=bundle.checks)
    if not reduced:
        return ClaimAssessment(**receipt, intervals=intervals, derivation=rules)

    identifiers = tuple(map(resource_id, resources))
    scoped = ()
    if bundle.execution == ExecutionStatus.COMPLETED:
        scoped = tuple(ReducedInterval(
            resource=r.kind, target_resource_id=identifier, value_model=kind, rule=rule,
            lower=bound.lower, upper=bound.upper, lower_refs=bound.lower_refs, upper_refs=bound.upper_refs,
        ) for r, identifier, (kind, rule), bound in zip(resources, identifiers, models, intervals, strict=True))
        rules += tuple(f'value:{index}:{interval.rule}' for index, interval in enumerate(scoped))
    return ReducedClaimAssessment(**receipt, intervals=scoped, derivation=rules,
                                  target_resource_ids=identifiers)


def assess_value(game, claim, artifacts=(), *, budget=None):
    """Resolve a threshold under a standard model, a linear reduction or a dimension cap."""
    if not isinstance(claim, ValueClaim):
        raise TypeError('Expected ValueClaim')
    if dimension_only(claim.resource):
        return _dimension_value(game, claim, artifacts, budget)
    return _assess_linear(game, claim, artifacts, budget)


def assess_gap(game, claim, artifacts=(), *, budget=None):
    """Compare strict gaps using the proved linear values of the original contracts."""
    if not isinstance(claim, GapClaim):
        raise TypeError('Expected GapClaim')
    if dimension_only(claim.higher) or dimension_only(claim.lower):
        return _dimension_gap(game, claim, artifacts, budget)
    return _assess_linear(game, claim, artifacts, budget)
