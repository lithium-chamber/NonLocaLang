# Resource contracts and restricted analysis

A resource contract specifies which physical implementations are admissible.
A solver capability states what can be computed about that contract. These are
separate: declaring a restriction never authorizes an optimizer to drop it.

## Composable restrictions

`ResourceSpec` keeps the base `Resource` kind and adds the following fields.
Restrictions on states, dimensions, and measurements apply to
`Resource.QUANTUM_FINITE`; abstract closure and commuting tags do not acquire a
finite density-matrix interpretation.

| Field | Meaning |
|---|---|
| `local_dimensions` | One positive local dimension upper bound per party; `None` leaves it unspecified |
| `shared_randomness` | `ALLOWED` or `FORBIDDEN` external coordinated strategy-branch selection before inputs arrive |
| `state_constraint` | `ANY`, `PRODUCT` across all parties, or `PPT` across explicit cuts |
| `ppt_cuts` | Nonempty proper subsets of party indices; only used with `PPT` |
| `measurement_class` | Arbitrary `POVM` effects or `PROJECTIVE` measurements on the declared systems |
| `fixed_state` | A validated `FixedState` whose tensor factorization and matrix remain fixed |
| `network` | An independent-source `SourceNetwork`, or `None` for the ordinary Bell resource |

External randomness is distinct from correlations already encoded in a mixed
state. Forbidding an external branch variable does not require a pure state. When
shared randomness is allowed, every branch must individually satisfy the contract;
a fixed-state contract uses the same supplied state in every branch. External
branch labels are not counted against the quantum dimension bounds.

PPT cuts are canonicalized when the party count is known. Transposing a cut or its
complement imposes equivalent positivity constraints; redundant cuts are rejected.
PPT is not generally equivalent to separability. `PRODUCT` is a single tensor
product, not an arbitrary separable mixture. Projective measurements may have zero
projectors, so deterministic responses remain admissible in every positive dimension.
No projective dilation or extra ancilla is silently added to satisfy a restriction.

## Fixed-state search

```python
from nonlocalgames import AnalysisTask, Resource, ResourceSpec, SharedRandomness
from nonlocalgames.games import chsh
from nonlocalgames.quantum import FixedState, chsh_strategy

reference = chsh_strategy()
fixed = FixedState(reference.state, reference.dimensions)
task = AnalysisTask(chsh(), ResourceSpec(
    Resource.QUANTUM_FINITE,
    local_dimensions=(2, 2),
    shared_randomness=SharedRandomness.FORBIDDEN,
    fixed_state=fixed,
))
print(task.capabilities())
result = task.solve(method="seesaw", seed=7, restarts=2,
                    solver="SCS", solver_options={"eps": 1e-8})
assert result.guarantee == "numerical_witness"
print(result.value, task.evaluate(result.witness).diagnostics)
```

Here the search changes local POVMs only. Without a fixed state, the same method
also updates the state within the dimension bounds. The search supports any finite
number of parties and remains a heuristic, and shared randomness does not turn its output into a global optimum.
The search retains an actual validated branch; it does not construct a convex
decomposition of arbitrary behaviors.

`FixedState` copies its matrix into immutable storage and records local dimensions
and an absolute numerical tolerance. Matrix acceptance, fixed-state equality,
product checks, and PPT checks are numerical statements. In particular, passing a
product-state tolerance test does not prove that the stored matrix is exactly a
tensor product. Such a matrix does not justify an exact classical-value certificate.
For a symbolic product restriction without numerical state data, use the
[linear value rule](claims.md#linear-value-reductions) to replay threshold
and strict-gap claims from raw evidence.

## PPT state restrictions and conditional optimization

```python
from nonlocalgames import AnalysisTask, Resource, ResourceSpec, StateConstraint
from nonlocalgames.games import chsh

ppt_task = AnalysisTask(chsh(), ResourceSpec(
    Resource.QUANTUM_FINITE,
    local_dimensions=(2, 2),
    state_constraint=StateConstraint.PPT,
    ppt_cuts=((0,),),
))
result = ppt_task.solve(method="seesaw", seed=7, restarts=2,
                        solver="SCS", solver_options={"eps": 1e-8})
```

PPT-constrained state updates are SDPs. A returned matrix is checked against all
specified partial-transpose cones. Numerical repair mixes with the maximally mixed
state when necessary; the actual repaired score is recomputed and repair diagnostics
are retained. This does not certify a rigorous bound.

For fixed supplied measurements, `task.solve(method="state_sdp", measurements=...)`
optimizes only the state. Direct `optimize_state(game, measurements, ppt_cuts=...)`
supports any finite party count, subject to its allocation guard. Without PPT cuts,
this is a largest-eigenvalue problem; with cuts, it is an SDP. Its exact mathematical
optimum would upper-bound states for those same measurements. It is **not** an upper
bound on the value after optimizing measurements as well. Raw block objectives and
scores of repaired witnesses are therefore kept separate.

## Exact cases and rejected lowerings

For an ordinary classical resource, allowing or forbidding external shared
randomness changes the behavior set but not any optimal linear score. Both cases
use exact deterministic optimization, with the resource policy recorded in the result.
For a symbolic product-state resource without a supplied numerical state, the same
exact reduction applies: product Born probabilities are local, and deterministic
outputs can be implemented using identity and zero projectors.

### When PPT implies the local linear value

For a finite quantum contract without a supplied numerical state, the
optimizer and the [claim engine](claims.md#linear-value-reductions) use
the same [contract check](../src/nonlocalgames/core/value_reductions.py).
An ordinary shared state counts as a single source on all parties.
For an independent-source network the check considers each source
separately. A party's dimension cap bounds the dimension of every
individual port it receives, since their product is the party dimension.

Remove endpoints whose dimension cap is one. A source with zero or one
remaining endpoint needs no PPT assumption. For every other source, require
all of the following.

1. Exactly two endpoints remain.
2. Their declared caps fit in $2\times 2$ or $2\times 3$ in either order.
3. Some requested PPT cut puts those endpoints on opposite sides.

To see why this suffices, partially transpose the global state across the
declared cut. Tracing out all other source factors leaves the corresponding
partially transposed source state positive. Tracing out a transposed factor
preserves its trace. The [Horodecki separability criterion](https://arxiv.org/abs/quant-ph/9605038)
then implies that this source is separable. Different sources may use
different cuts. Tensoring these decompositions and grouping ports by party
gives a mixture of product states across parties, even when each party
performs a joint POVM on all its ports. Every resulting behavior is local.
Conversely, one-dimensional sources and deterministic local effects attain
the local optimum, including under a projective-only restriction.

```python
from fractions import Fraction
from nonlocalgames import AnalysisTask, ResourceSpec
from nonlocalgames.games import chsh

task = AnalysisTask(chsh(), ResourceSpec(
    "quantum_finite", (3, 2), state_constraint="ppt", ppt_cuts=((0,),)))
assert {"local", "seesaw", "state_sdp"} <= set(task.capabilities())
result = task.solve()
assert result.value == Fraction(3, 4)
assert result.diagnostics["value_rule"] == "ppt_small_pair_linear_value.v1"
assert task.evaluate(result.witness).value == result.value
```

For a three-party chain with caps $(3,2,3)$, transposing the middle party
separates both incident pairs. For a triangle the same cut leaves the
opposite edge uncovered. With caps $(1,2,2)$ and a single shared state,
transposing only the first party leaves room for a Bell pair between the
other two. The method also declines a source with three nontrivial endpoints,
an uncapped shared pair or a pair outside the small dimensions.
[PPT entangled examples](https://arxiv.org/abs/quant-ph/9703004) exist
in $2\times4$ and $3\times3$. A failed sufficient test leaves the
optimum open.

When `local` is available, `solve()` defaults to exact deterministic
optimization. The diagnostic `value_rule` names the deduction. The
explicit numerical methods remain available under their own capability
checks. A network witness retains its independent source factors.
Neither linear-value equality nor a numerical check of a fixed state
decides distribution compatibility.

### Explicit backend selection

`task.capabilities()` lists available methods. Quantum methods are explicitly
selected. In particular, a restricted task cannot use the unrestricted NPA or XOR
backend as though it solved the restricted optimum. NPA would remain a possible
outer bound after an explicitly documented relaxation, but silently forgetting the
restriction is not part of this dispatch API. Projective-only measurement searches
are not implemented by the POVM see-saw.

## Persisting resource queries

`resource_to_dict` and `resource_from_dict` in
`nonlocalgames.core.resource_serialization` roundtrip resource contracts.
`task_to_dict`, `task_from_dict`, `dump_task`, and `load_task` include both the
verifier and its resource query. Resource schema
`nonlocalgames.resource.v2` includes the network graph; the reader also accepts
legacy v1 resources without a graph. Task and verifier schemas are versioned
separately. Fixed quantum states use explicit `complex_float64` numeric
encoding, including their dimensions and validation tolerance; this encoding
preserves numerical input data, not an exact algebraic state certificate.

## Independent-source networks

`SourceNetwork` records independent sources and their recipient parties.
Classical witnesses use exact rational source distributions and responses;
quantum witnesses keep explicit source density matrices and local POVMs.
Source independence is enforced structurally, and global shared randomness is
excluded. A network contract uses `Resource.LOCAL` or `Resource.QUANTUM_FINITE`
and explicitly sets `shared_randomness=SharedRandomness.FORBIDDEN`. A fixed global
state cannot substitute for source factors. Quantum dimension bounds and
product/PPT/projective restrictions apply to the supplied global party state and
local measurements after the source tensor factors have been assembled. Local
POVM dimensions equal the product of incident factor dimensions; a unary source
can represent an explicit local ancilla, with no implicit projective dilation. See
[network witnesses and compatibility](networks.md) for construction,
serialization, nonlinear checks, and the exact no-input bilocal fragment.

## Further backends

The current extension provides explicit source witnesses, bilocal and triangle
inequalities, source-disjoint marginal tests, and exact no-input chain reconstruction.
General source-network optimization, inflation adapters, dimension-aware outer
relaxations, and separability and entanglement-depth restrictions remain future
capabilities. A separate [two-round replay](interactive-replay.md) checks a supplied
strategy with a trusted quantum question and a sequential instrument; it is not
an `AnalysisTask` backend or a general optimizer for those interfaces.

Relevant primary sources are
[dimension-constrained relaxations](https://arxiv.org/abs/1412.0924),
[the PPT criterion](https://arxiv.org/abs/quant-ph/9604005),
[its low-dimensional converse](https://arxiv.org/abs/quant-ph/9605038), and
[bilocal correlations](https://arxiv.org/abs/1112.4502).

## Serialized tasks from the command line

Write a task with `dump_task(task, "output/task.json")` after creating the output
directory. This preserves the verifier and all resource restrictions, including a
numerical fixed state or source graph. Inspect supported methods before solving:

```sh
python -m nonlocalgames task --file output/task.json --capabilities
python -m nonlocalgames task --file output/task.json --method seesaw \
  --solver SCS --seed 7 --restarts 2 --max-iterations 15 --witness
```

The second command applies only when the declared resource supports see-saw.
Tasks satisfying a local-value rule can use `--method local`; unsupported methods
are rejected. Quantum tasks need explicit method selection. `state_sdp` is listed
as API-only because it additionally needs supplied measurement operators.

Output records the resource snapshot, solver settings, package versions, evidence
status, and optional witness. Ordinary quantum witnesses use
`quantum.serialization.strategy_to_dict/from_dict`; network witnesses retain their
source factors through the network schemas. Re-import a witness and call the
original task's `evaluate` method to check it against the original restrictions.
Serialization preserves numerical data and tolerances; it adds no proof guarantee.

Numerical resource loading rejects Boolean or string matrix entries and checks
budgets before allocating or eigendecomposing matrices. `resource_from_dict` and
`task_from_dict` accept `max_joint_dimension` and `max_matrix_entries`; `load_task`
also limits JSON bytes with `max_file_bytes`. Quantum-network decoding checks the
product source dimension and aggregate source/global/POVM entry count through
`max_total_dimension` and `max_matrix_entries`. Limits are configurable and failure
never silently truncates a state, drops a source, or changes a resource contract.


For `measurement_class="projective"`, see-saw supports one or two outputs per
party. It uses spectral projectors of the local payoff difference, allowing zero
and full-rank projectors without adding an ancilla. Larger projective outcome
alphabets are rejected rather than converted to unrestricted POVMs. Ordinary POVM
search still supports arbitrary finite outcome alphabets. The `max_joint_dimension`,
`max_update_terms`, and `max_measurement_entries` guards bound dense state size,
event terms per sweep, and stored measurement/effective-matrix entries respectively.
They do not promise a particular runtime or convergence rate.
