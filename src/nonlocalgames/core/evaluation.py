"""Recheck task witnesses while preserving resource and evidence distinctions."""
from ..analysis import AnalysisResult
from ..classical import DeterministicStrategy
from .value_reductions import local_result_label, local_value_rule


def evaluate(task, strategy):
    """Evaluate a valid local table, finite quantum strategy, or network witness.

    Local optimizers keep their historical response-table representation.
    Accepting those tables here provides an exact witness check; it never
    promotes a supplied witness score to an optimum claim.
    """
    r = task.resource
    if r.network is not None:
        from ..networks.tasks import evaluate as evaluate_network
        return evaluate_network(task, strategy)
    from ..quantum.strategy import QuantumStrategy
    if isinstance(strategy, QuantumStrategy):
        from ..quantum.validation import evaluate as evaluate_quantum
        return evaluate_quantum(task, strategy)
    from ..quantum.exact import ExactQuantumStrategy
    if isinstance(strategy, ExactQuantumStrategy):
        from ..quantum.exact.evaluation import evaluate as evaluate_exact
        return evaluate_exact(task, strategy)
    rule = local_value_rule(r, task.game.scenario.parties)
    if rule is None:
        raise NotImplementedError("Deterministic table evaluation requires an admitted local value rule")
    if isinstance(strategy, DeterministicStrategy):
        if strategy.scenario != task.game.scenario:
            raise ValueError("Witness and task scenarios differ")
        witness = strategy
    else:
        witness = DeterministicStrategy(task.game.scenario, strategy)
    return AnalysisResult(witness.score(task.game), local_result_label(r), "deterministic_witness_evaluation",
                          "exact_witness", "evaluated",
                          {"certified": True, "value_rule": rule, "witness_kind": "deterministic_response_tables",
                           "shared_randomness": r.shared_randomness.value,
                           "scope": "supplied witness score; optimality is not asserted"}, witness.responses)
