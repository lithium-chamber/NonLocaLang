# Parity obstructions for a shared classical wiring strategy

Can one classical strategy match every branch of a hidden wiring experiment?
[Local marginal equality](wiring.md) is necessary. The parity test can
exclude families that satisfy every such equality. It works with arbitrary
binary-output rational wiring targets, including late classical questions.

## Five routes with one common error rate

Take the five nonidentity permutations of three laboratories. There is one
question per party and the answers are bits. A laboratory receiving its
own port answers zero. The moving cycle should have even XOR for either
three-cycle and odd XOR for any of the three transpositions. In each route
the wrong parity has probability $\delta$. Conditional on parity, all
strings on the moving sites are equiprobable.

Every branch separately has an independent-source realization. Copy a
private fair bit to both ports at each origin. Each moving receiver answers
the XOR of its own and its incoming bit. This gives a uniform even string
because each cycle string of even parity has exactly two preimages. One
designated moving site can change the parity and add the required random
error. On a single route this choice can be made in advance. Across routes
all moving receivers are marginally fair, and idle receivers are constant.

Now require the same response in each local view. Write $u_{ij}$ for
receiver $i$'s bit when the incoming origin is $j$. The five desired
equalities are

$$
\begin{aligned}
u_{AC}\oplus u_{BA}\oplus u_{CB}&=0, &
u_{AB}\oplus u_{BC}\oplus u_{CA}&=0,\\
u_{AB}\oplus u_{BA}&=1, &
u_{AC}\oplus u_{CA}&=1, &
u_{BC}\oplus u_{CB}&=1.
\end{aligned}
$$

The XOR of the equations is $0=1$. On any common assignment at least one
test fails. Taking expectations gives $5\delta\ge 1$. This argument also
works with unequal failure probabilities, whose sum must be at least one.
It uses raw unconditional error masses within each route.

```sh
mkdir -p output/wiring
nonlocalgames wiring example cycle-parity --error 1/10 > output/wiring/noisy.json
nonlocalgames wiring check output/wiring/noisy.json
nonlocalgames wiring parity output/wiring/noisy.json --proof > output/wiring/parity.json
nonlocalgames wiring parity output/wiring/noisy.json --verify output/wiring/parity.json
```

The marginal check returns `unknown`. The parity proof yields `disproved`
for the existence of one classical strategy, with total error $1/2$.
The same proof works at any $0\le\delta<1/5$ after binding it to the
new target. At equality the strict comparison is inconclusive.

## What happens at one fifth

The boundary separates **independent finite classical sources** from
their external convex hull. Run the two tests on exactly the same input.

```sh
nonlocalgames wiring example cycle-parity --error 1/5 > output/wiring/endpoint.json
nonlocalgames wiring parity output/wiring/endpoint.json
nonlocalgames wiring cycle-boundary output/wiring/endpoint.json
```

Parity search returns `unknown`. The separate saturation rule returns
`disproved` for independent classical compatibility. The
[five-route proof](../report/sections/19_cycle_parity.tex) uses two facts
that a general joint assignment can violate. Independence makes every
triple of supported local origins possible and gives each rectangular
event the product of its marginal masses.

If the five error probabilities each equal 1/5, exactly one test must fail
on every draw. At each site, atoms involved in a failed pair with one
neighbor cannot also be involved in a failure with the other. The
[component and rectangle argument](../report/sections/cycles/endpoint.tex)
then forces one triangle's failure probability to exceed 1/5. The task
checker verifies all five rates from the raw behavior and repeats the
final rational calculation over 366 boxes. An [integer cross-check](../tests/protocols/test_cycle_boundary_arithmetic.py)
clears denominators and checks every box. The graph argument remains a
mathematical premise of the checker. The minimum box estimate is conditional
on exact saturation and cannot be read as a noise threshold.

With an extra shared selector, the five components returned by
`nonlocalgames.protocols.cycle_mixture.cycle_parity_mixture()` realize the
entire target when mixed uniformly. Each component fails just one route.
[Exact enumeration](../tests/protocols/test_cycle_mixture.py) checks all 40
probabilities. Choosing components independently at each laboratory gives
different data. A single component already achieves average success 4/5
over uniform routes, so testing only that average would miss the separation.

## A quantitative gap for the worst route

Let $e_*$ be the smallest possible maximum failure probability across the
five tests, using finite independent classical sources with arbitrary real
probabilities. The [quantitative argument](../report/sections/cycles/radius.tex)
gives

$$
1/5+10^{-9}<e_*\le\sqrt{5}-2.
$$

The lower bound permits unequal error rates. At each site one can reduce
the support to at most four atoms without increasing any rate. A deletion
argument then removes triples with multiple failures at small cost and
restores the pointwise premise of the rectangle argument. The
[arithmetic checker](../src/nonlocalgames/protocols/cycle_robust.py)
checks the loss estimates and 2,244 retained boxes. The independent integer
test checks the same boxes after clearing denominators. The radius bounds
true probabilities and provides no finite-sample confidence level.

```sh
nonlocalgames wiring example cycle-parity --error 200000001/1000000000 > output/wiring/near.json
nonlocalgames wiring cycle-boundary output/wiring/near.json --robust
```

This target is still excluded. The robust rule returns `unknown` as soon
as one rate exceeds the certified threshold. The generic parity test
can still apply if other rates are small.

For the constructive side, bias the clockwise mark to probability $p$
and condition Alice's correction coin on her mark. A rational
$(3-\sqrt{5})/2\le p\le1/2$ gives the full target $P_{p(1-p)}$.
The exact strategy can be exported and scored independently.

```sh
nonlocalgames wiring example cycle-parity --error 273/1156 > output/wiring/biased.json
nonlocalgames wiring example cycle-parity-biased-strategy --mark-probability 13/34 \
    > output/wiring/biased-strategy.json
nonlocalgames wiring check output/wiring/biased.json --strategy output/wiring/biased-strategy.json
```

The default $p=2/5$ gives $6/25$. Rational parameters decreasing toward the
irrational endpoint yield errors approaching $\sqrt{5}-2$ from above.
All generated probabilities must fit the configured scalar limits. The
optimal worst-route error and the full set of attainable symmetric laws
remain open in this analysis.

## A joint realization at one quarter

```sh
nonlocalgames wiring example cycle-parity --error 1/4 > output/wiring/quarter.json
nonlocalgames wiring example cycle-parity-quarter-strategy > output/wiring/quarter-strategy.json
nonlocalgames wiring check output/wiring/quarter.json --strategy output/wiring/quarter-strategy.json
```

Each laboratory copies two independent fair bits $(s_i,b_i)$ to its ports.
Mark the next laboratory in cyclic order A, B, C for $s_i=1$, and the
previous laboratory otherwise. Start with the neighbor differences
$b_i\oplus b_j$ on directed edges. Add the same correction in both
directions of AB when $s_A=s_B=0$. For each edge opposite the forward
cycle A→B→C→A, also flip its output unless both endpoints mark one another.

Each pair errs precisely when mutually marked, with probability $1/4$.
The forward cycle errs on mark patterns 000 and 001. Mixed patterns
contain exactly one mutual pair, so the reverse cycle changes the forward
parity only on 000 and 111. Its errors are 001 and 111. The independent
$b$ bits ensure uniformity within parity. The shared strategy uses only
the two available port values and the incoming sender. Replay checks
all 40 probabilities with all three source laws factored.

## What discovery and verification do

A [single split Bell pair with two independent classical sources](quantum-wiring.md)
produces all five conditional laws at error 979/5000, below the classical
parity threshold. The following test excludes classical compatibility
of that quantum target.

Given a finite classical strategy, sample all preparations before choosing
a route. For every local view, including receiver, sender and local question,
pre-sample a response using the two corresponding port values. A self-return
uses the same joint source. This defines a simultaneous random assignment
of one bit to each view. The prescribed branch distributions are its
marginals. The proof uses a consequence of this construction that also holds
if external shared randomness is allowed. It cannot use source independence
to distinguish models with the same global assignment. No analogous joint
assignment is assumed for incompatible quantum measurements.

For each route, full question tuple and nonempty receiver subset, the
search computes both parity error probabilities by an exact Walsh transform.
For example, with signs $(-1)^a$, a subset expectation $m$ gives error
$(1-m)/2$ for desired even parity. Each resulting equation is a bit vector
with a final coordinate for its right side.

1. Eliminate zero-cost equations over the binary field, retaining which
   original equations were XORed. An exact contradiction can end the search.
2. In the quotient by those equations, use the remaining vectors as edges
   that add by XOR, with their failure probabilities as lengths. Keep only
   the cheapest representative of each vector.
3. Find a shortest path from zero to the lone right-hand bit, pruning
   costs at least one. Positive-length repeated edges can be deleted in
   pairs. Every contradictory subset gives such a path after reduction,
   and lifting a path recovers a contradictory subset of original tests.
4. The independent verifier reads the named probability rows directly.
   It checks that each actual local view occurs an even number of times,
   the required parities XOR to one, and the exact total error is below one.
   Verification uses neither the transform nor the shortest-path search.

The search minimizes total error among these strict XOR contradictions.
It does not search all classical inequalities. With no strict obstruction
the result is `unknown`. Running `--proof` then fails visibly since there
is no proof to emit. A successful compatibility witness still goes through
the separate `wiring check --strategy` operation.

## API and cost

`analysis.parity.find_parity_obstruction` accepts a tuple of `ParityEquation`
records with variable indices, parity bit and exact error. Its output indices
describe an algebraic relation. A physical conclusion requires checking
that the errors and variable identifications describe the experiment.

```python
from fractions import Fraction as F
from nonlocalgames.protocols.cycle_parity import cycle_parity_target
from nonlocalgames.protocols.parity_search import find_wiring_parity
from nonlocalgames.protocols.wiring_parity import verify_wiring_parity

target = cycle_parity_target(F(1, 10))
found = find_wiring_parity(target)
checked = verify_wiring_parity(target, found.certificate.to_dict())
assert checked.truth == "disproved" and checked.total_error == F(1, 2)
```

A proof binds the resource and the full target ID, including the hidden
route convention. Only the selected tests are serialized. Errors and verdicts
are recalculated. A malformed or exhausted check produces no disproof.

The number of reachable XOR sums can be exponential in the number of views.
`ParityLimits` caps variables, equations, states, transitions, cells and
scalar bits. The cell limit covers the full input and separately the sum
of row lengths scanned in a proof. The state and transition budgets apply
only during search. The CLI accepts a JSON object of overrides through
`--limits`, with `--max-file-bytes` bounding each input file.
