# Joint verification of a quantum realization and a classical exclusion

The `wiring quantum` command tests a supplied [quantum strategy](quantum-wiring.md)
against a complete rational target. It can also verify a [classical parity
obstruction](wiring-parity.md) on that same target. No strategy generation,
optimization or parity search is needed during verification.

## Three proof bundles

From an installed checkout, choose a new directory for the exporter.

```sh
python scripts/quantum_wiring_fixtures.py output/quantum-wiring
for name in bell flagged sharp; do
    d="output/quantum-wiring/$name"
    nonlocalgames wiring quantum "$d/target.json" "$d/strategy.json" --parity "$d/parity.json"
done
```

Each example has five routes, one question per party and eight output
triples per route. All three produce zero mismatches on 40 cells. The
target files specify the symmetric cycle laws directly. The exporter also
checks that the actual Born tables reproduce those laws.

| Example | Quantum success on each route | Sum of classical parity errors on the target |
|---|---:|---:|
| `bell` | 4021/5000 | 979/1000 |
| `flagged` | 13/15 | 2/3 |
| `sharp` | 0.866994796175 | 5320208153/8000000000 |

Every last-column value is strictly below one. Any simultaneous assignment
of classical responses would fail at least one test. This excludes the
classical model, even if one adds a shared classical selector.

The exporter prints the two content IDs for each example. Supply
`--expect-strategy-id ID` to require a particular externally selected
strategy. A strategy is bound to an arena and may be evaluated against
different targets in that arena. Each parity proof is bound to a particular
target and resource model.

## Read the three conclusions separately

| Evidence | Quantum compatibility | Classical compatibility | Separation |
|---|---|---|---|
| Exact match and valid obstruction | proved | disproved | proved |
| Exact match only | proved | unknown | unknown |
| Mismatched strategy and valid obstruction | unknown | disproved | unknown |
| Mismatched strategy only | unknown | unknown | unknown |

A nonmatching strategy leaves open the possibility of another realization.
A parity obstruction can survive changes to the detailed probabilities
that defeat the proposed quantum match. Invalid evidence produces an
error without a summary. The result includes both the expected and actual
target IDs, the number of cells compared and the mismatch count.

The listed `non_diagonal_origins` are those with any nonzero off-diagonal
entry in their supplied product basis. A diagonal source is a mixture of
product basis states. Consequently the list bounds how many origins
could be entangled. A nondiagonal state may itself be separable. This
diagnostic does not decide separability or give a lower bound on the
entanglement required by the observations.

## Python and storage conventions

```python
from nonlocalgames.core.json_file import read_json
from nonlocalgames.protocols.serialization import target_from_dict
from nonlocalgames.protocols.quantum_wire import verify_quantum_wiring

root = "output/quantum-wiring/flagged/"
target = target_from_dict(read_json(root + "target.json"))
result = verify_quantum_wiring(target, read_json(root + "strategy.json"),
                               parity=read_json(root + "parity.json"))
assert result["separation"] == "proved"
assert result["non_diagonal_origins"] == [0]
```

Use `quantum_to_dict(strategy)` to export your own strategy and
`quantum_from_dict(arena, document)` to load it. The
`nonlocalgames.quantum_wiring_strategy.v1` schema binds the arena ID,
ordinary tensor resource, kept and sent port dimensions, independent
density matrices and exactly one response table per reachable
receiver-sender pair. The digest covers every field except the strategy
ID itself. Responses are ordered by receiver then sender. Within a
response, `measurements[x][a]` is the effect for local question x and
answer a. All entries use canonical real and imaginary rational strings.
The port order is kept then sent for a source, kept then incoming for a
measurement.

The checker bounds table sizes, input dimensions, transfer allocations
and contraction work before decoding the matrices. It checks the original
complex matrices for positivity, trace and POVM completeness. The CLI
accepts separate `ExactBudget` overrides via `--budget FILE`,
`--max-file-bytes` per input (default 8,000,000) and `--max-work` (default
10,000,000). The parity verifier also applies its own local view and proof
length ceilings. An exhausted budget cannot establish separation.
