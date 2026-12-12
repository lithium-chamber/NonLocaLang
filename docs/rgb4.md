# RGB4: exact static triangle benchmark

Can three parties, each with one fixed measurement and no communication, produce
a specified joint distribution using only independent classical pair sources?
At the RGB4 point below, an exact quantum construction matches all 64
probabilities. It violates a necessary classical condition **on the exact
fair-token coarse law**. Dephasing the sources gives an explicit classical model
with the **same** coarse law. The question is about the full distribution, not
the optimum of a linear game.

## Run the comparison

```python
from fractions import Fraction
from nonlocalgames.networks import (
    RGB4_NETWORK, RationalBehavior, rgb4_behavior, rgb4_dephased_strategy,
    rgb4_token_counting_margin,
)

quantum = rgb4_behavior()
classical = rgb4_dephased_strategy()
dephased = RationalBehavior(classical.scenario, classical.probabilities())

assert rgb4_token_counting_margin(RGB4_NETWORK, quantum) == Fraction(115125, 38614472)
assert rgb4_token_counting_margin(RGB4_NETWORK, dephased) == Fraction(-316875, 38614472)
```

`rgb4_behavior()` returns an ordinary `RationalBehavior`, so it also works with
`behavior_to_dict` and `behavior_from_dict`. There is one input per party
(the sole setting, not a choice). The integer outcome indices `0,1,2,3` mean
`0,1_0,1_1,2`, respectively.

## How the table is constructed

The three independent sources α=BC, β=CA, γ=AB each prepare
`(|01⟩+|10⟩)/√2` in the listed endpoint order. The local factor orders are
A: βγ, B: γα, C: αβ. In particular B's **measurement** uses γ before α even
though the framework indexes B's incident **sources** as α then γ.

At each party the zero- and two-token kets are `|00⟩` and `|11⟩`. The
one-token kets are `(12|01⟩+5|10⟩)/13` and `(5|01⟩−12|10⟩)/13`.
The evaluator sums the eight product-source amplitudes for each outcome triple
and squares that sum. The result at this single rational point has 20 nonzero
entries and 44 zeros; the least common denominator is `8 × 13⁶ = 38,614,472`.
The tests independently evaluate
[Eq. (11) of Sekatski, Boreiri and Brunner](https://arxiv.org/pdf/2209.09921v2#page=3)
by sectors, including all cyclic permutations and the zeros. For the dephased
control the two all-one paths add as probabilities, not amplitudes: a fair bit
on each edge selects the endpoint that gets its token, and each party samples
the squared measurement overlap for its two incident bits. This is an exact
`ClassicalNetworkStrategy`, not a fit.

## Why the sign matters, and when it does not

Merge `1_0` and `1_1` to count one token. The comparison checks the entire
coarse distribution: `(1,1,1)` has mass 1/4, the six permutations of `(0,1,2)`
have mass 1/8 each, and every other triple has zero mass. An exact table that
does not pass this check is outside the scope of the comparison and raises
`ValueError`, even if the discrepancy is tiny.

The external mathematical dependency is [Renou and Beigi's token-counting
rigidity theorem, Thm. 1](https://arxiv.org/pdf/2202.00905v2#page=4). On an
independent-source classical triangle with this coarse law, the coarse counts
must come from three independent, fair token directions. Each of the two
oriented cycles in which everyone gets one token has mass 1/8. Consider the
cycle in which every party sees local bits `10`. Flipping the opposite edge
changes the other two counts to `(2,0)` for A (cyclically for B and C), without
changing the distribution of the two source variables at the party in question.
The two orientation events have equal mass. Thus the probability mass in this
cycle where A refines to `1_0` equals `P(1_0,2,0)`. The same reasoning applies
to B and C. Within the cycle, either all three refine to `1_1`, or at least one
refines to `1_0`. The union bound therefore gives

```text
1/8 ≤ P(1_1,1_1,1_1) + P(1_0,2,0) + P(0,1_0,2) + P(2,0,1_0).
```

The function returns **left minus right**. Positive excludes this classical
triangle model, assuming the cited rigidity theorem, independent sources and
no extra common randomness or communication. Nonpositive alone proves nothing
about compatibility; the dephased table is classical because it has a witness.
This is not an unconditional Bell inequality, a noise-robust or finite-sample
test, a self-test, or a bound on entanglement or private randomness.

## Check and replay a classical exclusion

Use the quantum table as the target and the **classical** model as the
hypothesis under test. The ordered source graph is part of the resource
contract. The check requires no numerical solver.

```python
from pathlib import Path
from nonlocalgames import NetworkCompatibilityTask, ResourceSpec
from nonlocalgames.core.compatibility_serialization import dump_compatibility
from nonlocalgames.networks import RGB4_NETWORK, rgb4_behavior, verify_rgb4_certificate

resource = ResourceSpec("local", network=RGB4_NETWORK, shared_randomness="forbidden")
task = NetworkCompatibilityTask(rgb4_behavior(), resource)
assert "rgb4_token_counting" in task.capabilities()
assert task.check(method="triangle_finner").status == "not_ruled_out"
result = task.check(method="rgb4_token_counting")
assert result.status == "incompatible"
assert verify_rgb4_certificate(task, result.certificate.to_dict()) == result
Path("output").mkdir(exist_ok=True)
dump_compatibility(task, "output/rgb4-task.json")
```

Generate a witness report and verify it against the task in a separate process.

```sh
nonlocalgames network --file output/rgb4-task.json --method rgb4_token_counting \
    --witness > output/rgb4-result.json
nonlocalgames network --file output/rgb4-task.json --method rgb4_token_counting \
    --verify-witness output/rgb4-result.json
```

The certificate has schema `nonlocalgames.rgb4_token_counting.v1`. It binds
the canonical task ID and four exact probabilities in the inequality's
fixed order. The zero-based fine outcomes are `222`, `130`, `013` and
`301`. Changing even an unscored probability, the declared source order
or the endpoint order changes the task ID. Reordering sources can leave the
mathematical test applicable while requiring a fresh certificate.

Replay checks the classical hypothesis, the full coarse distribution and
the four event records. It recomputes the margin and requires a strict
violation. The saved status, margin and environment cannot supply evidence.
The report reader accepts at most 8,000,000 bytes. The Python checker also
accepts a typed certificate and checks it under the same rules. The scalar
limit applies to the supplied probabilities. Their derived sum can have a
larger denominator, so replay reconstructs the sum from the four cells.

The guarantee `exact_conditional_necessary_condition` uses the cited rigidity
theorem as an external premise. On this table it excludes the independent
classical triangle. For the source-dephased table it returns
`not_ruled_out` and no exclusion certificate. The same applies at equality.
A different coarse law or a quantum resource query makes this method
inapplicable. Neither case establishes membership in the requested model.
