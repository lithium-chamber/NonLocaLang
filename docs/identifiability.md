# Does a trusted measurement determine an observable?

Suppose the same unknown density matrix $\rho$ is measured under a finite
set of calibrated settings. We know the exact probabilities
$p_i=\operatorname{tr}(E_i\rho)$ of selected effects. For a Hermitian
target $T$, can we recover $\operatorname{tr}(T\rho)$ from those numbers
for **every** state on the specified space?

A `ReadoutTask` asks this question. Its input is a target and an ordered
tuple of effects over the complex rationals. Each effect must satisfy
$0\le E_i\le I$. They can come from different measurements and need not
sum to the identity. Signed observables are allowed as targets. The unknown
state can be mixed, with arbitrary complex entries.
[Portable readout files](readout-files.md) support separate discovery and
verification processes for both positive and negative certificates.

## A qubit example

The computational basis distinguishes the two diagonal populations. It
leaves the Y expectation ambiguous. Adding the Y-plus effect resolves it.

```python
from fractions import Fraction as F
from nonlocalgames.identifiability import ReadoutTask, decide_identifiability, verify_identifiability
from nonlocalgames.quantum.exact import RationalMatrix

z0 = RationalMatrix([[1, 0], [0, 0]])
y = RationalMatrix([[0, 0], [0, 0]], [[0, -1], [1, 0]])
half = F(1, 2)
y_plus = RationalMatrix([[half, 0], [0, half]], [[0, -half], [half, 0]])

task = ReadoutTask(y, (z0,))
ambiguous = decide_identifiability(task)
assert not ambiguous.identifiable
assert ambiguous.target_values[0] != ambiguous.target_values[1]
assert verify_identifiability(task, ambiguous.certificate) == ambiguous

extended = ReadoutTask(y, (z0, y_plus))
checked = decide_identifiability(extended)
assert checked.identifiable
assert checked.certificate.recover((half, F(3, 4))) == half
```

A `Recovery` contains an offset and ordered coefficients. An `Ambiguity`
contains two complete states. Each result binds the task by hashing a
sequence of length-prefixed canonical matrix documents, starting with the
target. The verifier accepts alternative valid certificates. A hash or a
previously computed result alone supplies no evidence.

## Decision and proof

The necessary and sufficient condition is

$$
T\in\operatorname{span}_{\mathbb R}\{I,E_1,\ldots,E_m\}.
$$

This is the single-observable version of the operator-system criterion for
state distinguishability in [Heinosaari, Mazzarella and Wolf, Proposition 2](https://arxiv.org/pdf/1109.5478#page=4).
The implementation uses sparse rational elimination. Each Hermitian
operator contributes a row containing its diagonal followed by
$2\operatorname{Re}E_{ij},2\operatorname{Im}E_{ij}$ for $i<j$.
The factor of two accounts for the conjugate entry, and the sign is
positive for the imaginary component because the trace pairs $E_{ij}$
with $\rho_{ji}$. The state coordinates use the undoubled upper triangle.

**If the target belongs to the span**, the elimination yields
$T=c_0 I+\sum_i c_i E_i$. All coefficients can be chosen rational since
the defining system is rational. Taking the trace against any density
gives $c_0+\sum_i c_i p_i$. The checker independently reconstructs the
whole matrix from the proposed coefficients, including its imaginary part.

**Otherwise**, choose a nonzero coordinate of the reduced target row.
Back-substitution gives a Hermitian $H$ orthogonal to the identity and
all effects, with $\operatorname{tr}(TH)\ne 0$. In particular
$\operatorname{tr}H=0$. Put

$$
M=\max_i\sum_j (|\operatorname{Re}H_{ij}|+|\operatorname{Im}H_{ij}|),
\qquad \rho_\pm=I/d\pm H/(2dM).
$$

The absolute eigenvalues of $H$ are at most $M$ by the maximum row sum,
so both states have eigenvalues at least $1/(2d)$ and trace one. Their
effect probabilities agree, yet their target expectations differ.
The checker revalidates both states with exact positivity checks and
recomputes all their traces. This construction rules out *any* universal
reconstruction function on this state domain, including nonlinear ones.

## Scope and limits

- A global ambiguity means at least one pair of states is indistinguishable.
  A particular observation can still determine a unique state. For instance,
  a Z-zero probability of one on a qubit fixes the state even though the
  entire Z measurement does not generally recover Y.
- Recovery evaluates a formula for exact probabilities. It checks the count,
  scalar format and individual ranges. It does not decide joint feasibility,
  account for sampling noise, certify the instruments or prove self-testing.
  A prior promise such as purity or a fixed preparation family changes the
  question.
- `ExactBudget` bounds dimension, realified PSD size, scalar bits, effect count
  (`max_events`) and total input entries $(1+m)d^2$. `max_updates` also bounds
  nonzero coordinate insertion and arithmetic updates during elimination.
  Its default is 2,000,000. Count and bit ceilings can reject an intermediate
  even if a final answer would be small. Exhaustion raises an exception and
  yields no identifiability verdict.
- [Type 2 diagnostics](type2-diagnostics.md) instantiate this generic test
  on joint dimension 16 with 64 or 96 calibrated outcome probabilities.
- For complete POVMs, [setting selection](measurement-settings.md)
  checks whether a least sufficient subset exists and which measurements
  it requires.
