# Rational upper certificates for binary Bell games

For two parties with two answers each, a `binary_sos` artifact proves an
upper bound on the commuting-operator value. It also applies to the closure
and finite tensor-product models through the [claim rules](claims.md).
The certificate contains the factors of a sum of squares. The checker needs
only the finite verifier, the raw certificate and exact rational arithmetic.
It performs no optimization.

## A one-setting example

Let the reward be +1 for equal answers and −1 otherwise. With the convention
answer 0 has sign +1, the score operator is $A_0 B_0$. The identity
$I-A_0 B_0=(A_0-B_0)^2/2$ certifies an upper bound of one.

```python
from fractions import Fraction
from nonlocalgames import Game, Scenario, ResourceSpec
from nonlocalgames.certificates.binary_sos import binary_sos_payload, verify_binary_sos
from nonlocalgames.claims import ValueClaim, assess_value, make_evidence

game = Game.from_rule(Scenario((1, 1), (2, 2)), lambda x, a: 1 if a[0] == a[1] else -1)
a, b = (0, 0), (1, 0)
payload = binary_sos_payload(game, 1, [(Fraction(1, 2), {(a,): 1, (b,): -1})])
assert verify_binary_sos(game, payload) == 1
proof = make_evidence(game, ResourceSpec("quantum_commuting"), "binary_sos", payload)
query = ValueClaim(ResourceSpec("quantum_finite"), "at_most", 1)
assert assess_value(game, query, [proof]).truth == "proved"
```

The builder takes an iterable of pairs. Each pair specifies a positive weight
and a dictionary from a word to its real coefficient. Use integers or
`Fraction` values. A letter is a zero-based `(party, question)` pair. A word
is a tuple of zero, one or two letters in multiplication order, with `()`
denoting the identity. The builder serializes a proposal. Only replay checks it.

## What the checker verifies

For question pair $(x,y)$ and answer bits $(a,b)$, expand the score as

$$
H=\frac14\sum_{x,y,a,b}\mu(x,y)V(x,y,a,b)
 (I+(-1)^a A_x)(I+(-1)^b B_y).
$$

The table supplies every coefficient, including constants and single-party
terms. Zero-prior questions make no contribution to $H$ and remain part of
the exact verifier identity. Signed payoffs are allowed.

For a proposed bound $U$ the checker computes

$$
U I-H-\sum_i w_i P_i^\dagger P_i.
$$

It reverses the first word of each ordered term pair, separates letters by
party while preserving each party's order, and cancels adjacent equal
reflections within each party. This uses only self-adjointness, $A_x^2=B_y^2=I$
and cross-party commutation. All coefficients, including those of length-four
words, must vanish exactly. Positivity of each weight then proves $H\le U I$.
See the [coupled tilted examples](coupled-tilted.md) for non-XOR applications.

### Why the bound covers binary POVMs

A binary POVM gives a self-adjoint contraction $C=2E_0-I$. Append one qubit
for each party, initialized in $|0\rangle$. Replace each contraction of
Alice by the reflection

$$
\widehat C=C\otimes Z_A+\sqrt{I-C^2}\otimes X_A,
$$

with identity on Bob's ancilla. Use Bob's own ancilla for his reflections.
Squaring gives the identity because the coefficient operators commute and
the two Pauli matrices anticommute. Functional calculus preserves commutation
with the other party's operators. Compression onto the initial ancillas
recovers each contraction and every product of one Alice and one Bob
contraction. Those are all the monomials in $H$, so the dilation preserves
the score. There is no need to preserve products of same-party measurements
under compression. This argument transfers an upper bound. It supplies
neither an attaining strategy nor a dimension requirement.

## Artifact and limits

The payload schema is `nonlocalgames.binary_sos.v1` with fields `schema`,
`game_id`, `upper_bound` and `squares`. Each square has `weight` and a
nonempty `terms` array. A term has `coefficient` and `word`, an array of
two-integer letters. All rational scalars use reduced canonical strings.
An empty list of squares can certify an exact constant identity.

- `VerificationBudget.max_variables` independently limits the number of
  game cells and the total ordered-pair count $\sum_i |P_i|^2$, where
  $|P_i|$ counts the listed terms before simplification.
- Byte limits and [scalar limits](scalar-wire.md) apply before expansion.
  Each updated residual coefficient may use at most four times
  `max_wire_scalar_bits` in its numerator and denominator. Different term
  orders can cross that cap at different intermediate sums. Exhaustion
  gives an operational failure with unknown truth.
- This format supports real rational coefficients, even for complex
  strategies. Irrational bounds such as the sharp CHSH value need another
  representation or a rational enclosure. The existing symbolic CHSH
  checker uses its own algebraic representation.

No self-testing, hierarchy completeness or minimal factor degree follows
from accepting one certificate.
