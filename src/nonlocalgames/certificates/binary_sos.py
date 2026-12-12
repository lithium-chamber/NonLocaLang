"""Check rational sums of Hermitian squares for bipartite binary Bell scores.

Each local generator is a reflection. Distinct parties commute. A term in a
square factor has at most two letters; products in the residual can have four.
The checker derives the Bell polynomial directly from the supplied verifier.
"""
from fractions import Fraction

from ..claims.types import EvidenceError, ExecutionStatus, VerificationBudget
from ..core.game import Game
from ..core.identity import JSONBudgetExceeded, canonical_json, verifier_id
from ..core.scalar_wire import ScalarBudgetExceeded, parse_rational, scalar_bits, scalar_string
from ..core.wire_validation import validate_game_numbers

SCHEMA = "nonlocalgames.binary_sos.v1"
Letter = tuple[int, int]
Word = tuple[Letter, ...]


def binary_sos_payload(game, upper_bound, squares):
    """Encode untrusted (positive weight, {word: coefficient}) pairs for verification.

    Use integers or Fractions. A letter is (party, question) with parties 0 and 1.
    Words are tuples in multiplication order, with () denoting the identity.
    """
    return {"schema": SCHEMA, "game_id": verifier_id(game),
            "upper_bound": scalar_string(upper_bound),
            "squares": [
                {"weight": scalar_string(weight), "terms": [
                    {"word": [list(letter) for letter in word],
                     "coefficient": scalar_string(coefficient)}
                    for word, coefficient in polynomial.items()]}
                for weight, polynomial in squares]}


def _reduce(word: Word) -> Word:
    # Cross-party commutation separates the stacks. Only adjacent repeats
    # within a stack cancel; distinct questions on one side stay ordered.
    stacks = ([], [])
    for letter in word:
        stack = stacks[letter[0]]
        if stack and stack[-1] == letter:
            stack.pop()
        else:
            stack.append(letter)
    return tuple(stacks[0] + stacks[1])


def _add(residual, word, value, bits):
    value += residual.get(word, 0)
    if scalar_bits(value) > bits:
        raise ScalarBudgetExceeded("Binary SOS residual coefficient exceeds its bit budget")
    if value:
        residual[word] = value
    else:
        residual.pop(word, None)


def _subtract_score(game, residual, bits):
    # Each outcome effect is (I + (-1)^a A_x) / 2 or its Bob counterpart.
    for i, ((x, y), p) in enumerate(zip(game.inputs, game.distribution, strict=True)):
        if not p:
            continue
        a, b = ((0, x),), ((1, y),)
        for j, reward in enumerate(game.payoff[4*i:4*i+4]):
            if not reward:
                continue
            v = -p * reward / 4
            _add(residual, (), v, bits)
            _add(residual, a, -v if j & 2 else v, bits)
            _add(residual, b, -v if j & 1 else v, bits)
            _add(residual, a + b, -v if j in (1, 2) else v, bits)


def _fields(data, names):
    if type(data) is not dict or data.keys() != names:
        raise ValueError("Unexpected binary SOS fields")


def _word(raw, sizes):
    if type(raw) is not list or len(raw) > 2:
        raise ValueError("A binary SOS factor word must have at most two letters")
    for letter in raw:
        if (type(letter) is not list or len(letter) != 2 or any(type(i) is not int for i in letter)
                or letter[0] not in (0, 1) or not 0 <= letter[1] < sizes[letter[0]]):
            raise ValueError("Invalid binary SOS letter (party, question)")
    return tuple(map(tuple, raw))


def _check(game, payload, budget):
    if game.scenario.output_sizes != (2, 2):
        raise ValueError("Binary SOS requires two parties with two outcomes each")
    if game.scenario.entries > budget.max_variables:
        raise EvidenceError(ExecutionStatus.BUDGET_EXCEEDED, "Binary SOS game table exceeds max_variables")
    validate_game_numbers(game, max_scalar_bits=budget.max_wire_scalar_bits,
                          max_scalar_chars=budget.max_wire_scalar_chars)
    canonical_json(payload, max_bytes=budget.max_artifact_bytes)
    _fields(payload, {"schema", "game_id", "upper_bound", "squares"})
    if payload["schema"] != SCHEMA or payload["game_id"] != verifier_id(game):
        raise ValueError("Binary SOS schema or verifier identity mismatch")
    squares = payload["squares"]
    if type(squares) is not list:
        raise ValueError("Binary SOS squares must be an array")
    work = 0
    for square in squares:
        _fields(square, {"weight", "terms"})
        terms = square["terms"]
        if type(terms) is not list or not terms:
            raise ValueError("Each binary SOS square needs a nonempty term array")
        work += len(terms)**2
        if work > budget.max_variables:
            raise EvidenceError(ExecutionStatus.BUDGET_EXCEEDED, "Binary SOS expansion exceeds max_variables")

    def scalar(raw):
        if type(raw) is not str:
            raise ValueError("Binary SOS coefficients must be canonical rational strings")
        return parse_rational(raw, max_bits=budget.max_wire_scalar_bits,
                              max_chars=budget.max_wire_scalar_chars, canonical=True)

    upper = scalar(payload["upper_bound"])
    bits = 4 * budget.max_wire_scalar_bits
    residual = {}
    _add(residual, (), upper, bits)
    _subtract_score(game, residual, bits)
    for square in squares:
        weight = scalar(square["weight"])
        if weight <= 0:
            raise ValueError("Binary SOS weights must be positive")
        polynomial = []
        for term in square["terms"]:
            _fields(term, {"word", "coefficient"})
            polynomial.append((_word(term["word"], game.scenario.input_sizes),
                               scalar(term["coefficient"])))
        for u, c in polynomial:
            for v, d in polynomial:
                # Real coefficients, self-adjoint letters, arbitrary ordered words.
                _add(residual, _reduce(u[::-1] + v), -weight*c*d, bits)
    if residual:
        raise ValueError(f"Nonzero binary SOS residual at word {next(iter(residual))}")
    return upper


def verify_binary_sos(game: Game, payload: dict, *, budget=None) -> Fraction:
    """Return U only after checking U I - score = sum w_i P_i† P_i exactly.

    The result upper-bounds the commuting value, including binary POVMs by
    simultaneous local reflection dilation. No attainment or dimension follows.
    max_variables caps both the game table and the number of ordered term pairs.
    """
    budget = VerificationBudget() if budget is None else budget
    if not isinstance(game, Game) or not isinstance(budget, VerificationBudget):
        raise TypeError("Expected a finite Game and VerificationBudget")
    try:
        return _check(game, payload, budget)
    except (JSONBudgetExceeded, ScalarBudgetExceeded) as error:
        raise EvidenceError(ExecutionStatus.BUDGET_EXCEEDED, str(error)) from error
