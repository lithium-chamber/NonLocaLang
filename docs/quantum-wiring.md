# Exact quantum strategies for hidden wirings

Use `ExactQuantumWiringStrategy` to evaluate one ordinary tensor-product
strategy over every route of a [wiring arena](wiring.md). Each origin supplies
a density on a kept and a sent system. The initial joint preparation is
their tensor product. After a passive permutation, the receiver's POVM
depends only on its own question and the incoming sender. A returned port
is measured together with its original partner.
The [portable replay guide](quantum-wiring-files.md) includes three
complete examples with independently checked classical exclusions.

## A quantum advantage with one entangled source

The [five parity tests](wiring-parity.md) admit a particularly small
quantum realization. The comparison uses a single set of preparations
and local POVMs across all five routes.

```python
from fractions import Fraction as F
from nonlocalgames.protocols.cycle_parity import cycle_parity_target
from nonlocalgames.protocols.cycle_quantum import cycle_parity_quantum_strategy
from nonlocalgames.protocols.parity_search import find_wiring_parity
from nonlocalgames.protocols.wiring_parity import verify_wiring_parity

strategy = cycle_parity_quantum_strategy("39/50")
target = strategy.evaluate()
assert target == cycle_parity_target(F(979, 5000))
exclusion = find_wiring_parity(target)
checked = verify_wiring_parity(target, exclusion.certificate)
assert checked.truth == "disproved" and checked.total_error == F(979, 1000)
```

The quantum score is 4021/5000 on **each** route. Under uniform sampling
its advantage over the optimal classical average 4/5 is 21/5000.
The certificate applies even with external shared classical randomness.
The [report proof](../report/sections/cycles/quantum.tex) derives all 40
probabilities. The example provides a lower bound on the quantum value.
It does not test the statistics of particle exchange.

Alice keeps half a Bell pair and sends the other half. Each other laboratory
keeps and sends copies of a private fair bit. Read out sign Z or X at Alice
according to the incoming source. Use the following raw observables on the
sent qubit when it arrives at Bob or Charlie, respectively.

$$
B=-r^2 Z-rX, \qquad C=r Z-r^2 X .
$$

If Bob receives Charlie's port, generate a sign of mean $r$. If Charlie
receives Bob's port, use mean $-r$. Idle laboratories output zero.
On moving sites add the XOR of the available private bits to the answer,
taking Alice's private bit as zero. This masks the outputs uniformly
within each parity sector. The signs contributed by the masks cancel in
the product around a cycle.

The three transpositions give product expectation $-r^2$ and both triangles
give $r^2$. These POVMs are valid when $r\ge 0$ and $r^4+r^2\le1$.
Rational parameters approaching the upper endpoint yield errors approaching
$(3-\sqrt{5})/4$. A Bell phase change or a single directed label swap
affects different route subsets, as checked in the
[fixture tests](../tests/protocols/test_cycle_quantum.py).

## Data and contraction

Construct `ExactQuantumWiringStrategy(arena, keep_sizes, send_sizes, preparations,
responses, budget=...)` from the following data.

- The sizes are tuples of local port dimensions in origin order.
- `preparations[i]` is the exact rational-complex density on
  $K_i\otimes S_i$. Dimensions can differ among origins and between ports.
- `responses[i,j][x][a]` is effect $a$ of the POVM for question $x$ on
  $K_i\otimes S_j$. Use a mapping from reachable receiver-sender pairs
  to tuples of POVMs. A single POVM is a tuple of effects. All density
  matrices and effects are `RationalMatrix` objects. Every state must have
  trace one and every POVM must be complete and positive.

The contraction never constructs the global density. For fixed local
questions and answers, form a rectangular matrix for $j\to i$,

$$
L_{ij}[(a,b),(s,t)]=
\sum_{u,v}\rho_i[(u,s),(v,t)]\,
E_{ij}[(v,b),(u,a)] .
$$

Here $a,b$ index the incoming port, $s,t$ index the outgoing port, and
$u,v$ index the kept port. They are matrix indices in this formula.
The swapped bra and ket indices in the effect implement the Born trace.
Take the trace of the ordered product of matrices around each cycle in
the direction of delivery. Multiply these traces for disjoint cycles.
A self-return is the trace of one matrix. An
[independent dense calculation](../tests/protocols/test_quantum_wiring_oracle.py)
checks both route orientations, complex coherences, disjoint cycles,
nonuniform dimensions, late questions and self-returns.

The default `ExactBudget` applies its joint dimension and PSD size limits
to each source or measured port pair. It caps total stored input entries
and, separately, total cached transfer entries. The number of route, input
and output combinations must fit `max_events`. A cycle product starts
on a smallest sent dimension in that cycle, bounding intermediate matrix
sizes by the largest transfer on the cycle. `evaluation_work()` estimates
complex multiply-adds plus cycle trace summands. `evaluate(max_work=...)`
checks the estimate before constructing transfers. The default is 10,000,000
units. Exact rational bit growth, table validation and object overhead also
affect cost. The work limit is independent of a wall-clock deadline.

The returned `WiringTarget` is the same rational data type used by the
classical tests. Its probabilities alone carry no claim about their origin.
The ordinary tensor contraction never inserts the graded exchange signs of
the [fermionic reference](fermion-reference.md).

## A stronger strategy with a copied flag

Let the bias on a route be twice its probability of passing minus one.
One extra classical flag in Bob's prepared pair lets the three laboratories
balance all five biases. The flag travels on the same two ports as Bob's
mask bit. Every site still uses one fixed measurement per incoming sender.
No site receives the global route. The required kept and sent dimensions
are (2, 4, 2) in lab order, with only Alice's preparation entangled.

```python
from fractions import Fraction as F
from nonlocalgames.protocols.cycle_flagged import flagged_cycle_strategy, fixed_pair_bracket
from nonlocalgames.protocols.cycle_parity import cycle_parity_target
from nonlocalgames.protocols.cycle_upper import check_one_entangled_origin, one_entangled_ceiling
from nonlocalgames.protocols.parity_search import find_wiring_parity

plain = flagged_cycle_strategy().evaluate()
assert plain == cycle_parity_target(F(2, 15))
assert find_wiring_parity(plain).total_error == F(2, 3)

lo, hi = fixed_pair_bracket()
sharp = flagged_cycle_strategy(lo).evaluate()
assert sharp == cycle_parity_target((1-lo)/2)
assert one_entangled_ceiling() == F(737, 1000)
assert check_one_entangled_origin(sharp)["truth"] == "unknown"
```

The default gives success 13/15 on each route. The second achieves
**0.866994796175** on all five. The generator uses dyadic approximations
to propose rational contractions, then solves for the remaining coordinates
so that the biases agree exactly. The precision controls proposal generation.
An unsuccessful proposal gives no impossibility certificate.

### Which optimum?

The following bounds concern finite ordinary tensor strategies with
independent sources and **at most one entangled kept-sent pair**. The other
two pairs may be arbitrary separable states.

| Objective | Result |
|---|---|
| Average success over uniformly chosen routes | Exact optimum $(3+\sqrt{2})/5$ |
| Minimum success across the five routes | At least 0.866994796175 is attainable. Every strategy scores below 0.8685 on some route. |
| Minimum success when one specified conditional pair bias is constant | Exact optimum lies strictly between 0.866994796175 and 0.86699479618. |

For the last row label the potentially entangled origin A. Condition on a
product-state decomposition of the two other sources. The extra premise
is that the signed AC correlation is constant across the labels of source C.
The flagged strategy satisfies it. The [three-edge argument](../report/sections/cycles/one_source.tex)
gives the optimum in terms of a scalar root and shows why maximizing
the uniform average gives a different strategy.

The [general one-entangled-origin bound](../report/sections/cycles/ceiling.tex)
allows the AC correlation to vary. It reduces the two triangle scores to
a pair of trigonometric inequalities and exploits independence of the
two conditional pair biases. The integer checker verifies both inequalities
on the entire domain by positive coefficients on a rational subdivision.
It checks 148,240 coefficient pairs for each sign case. The analytic
conditioning argument is part of the proof. The [independent polynomial
tests](../tests/protocols/test_cycle_upper.py) verify the substitutions by
exact interpolation.

A target with all five signed biases at least 737/1000 would therefore
require more than one entangled origin **if** it is realizable under the
stated ordinary tensor resource. The bound alone cannot establish any
realization. External shared randomness, access to the complete route or
a different carrier algebra would change the model.
