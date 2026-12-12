# Portable readout tasks and proofs

Use `readout decide` to find a certificate and `readout verify` to check
an existing one. The verifier does not run span elimination or subset
search. It checks the trusted effects and target, then evaluates the
proposed operator identity or recomputes the probabilities of the supplied
state pair. A grouped proof can contain several of these checks.

## Reproduce the Type 2 experiment

Choose a new export directory. The exporter prints a map of filenames to task
IDs for mask 01 and parity zero.

```sh
python scripts/readout_fixtures.py output/readout
for name in basic calibrated settings; do
    task="output/readout/type2-$name.json"
    proof="output/readout/$name-proof.json"
    nonlocalgames readout decide "$task" --proof > "$proof"
    nonlocalgames readout verify "$task" "$proof"
done
```

| Task | Question | Expected verified status |
|---|---|---|
| `type2-basic.json` | Do the 64 Z/H observations determine the overlap? | `ambiguous`, with two distinct exact target values |
| `type2-calibrated.json` | Do all 96 observations determine it? | `identifiable` |
| `type2-settings.json` | Which of the six settings are indispensable? | `least`, with indices `[0,4,5]` |

The calibrated and grouped files contain exactly the same target and
ordered effects. Their questions and task IDs differ. See the
[least-setting proof](measurement-settings.md) for the analytic witnesses
and the scope of the three-setting result.

Without `--proof`, `decide` prints a summary like the one from `verify`.
To pin the task, supply `--expect-task-id ID` to either command. The
expected ID should come from an independently chosen task definition.
Malformed or inadmissible inputs, invalid proofs, mismatched bindings and
budget exhaustion return an error without a verdict.

## Python replay

For instance, after running the commands above, the following code
retrieves the actual recovery formula for the 48 selected cells.

```python
from nonlocalgames.core.json_file import read_json
from nonlocalgames.identifiability.wire import readout_from_dict, verify_readout_proof

task, sizes = readout_from_dict(read_json("output/readout/type2-settings.json"))
proof = read_json("output/readout/settings-proof.json")
result = verify_readout_proof(task, proof, sizes=sizes)
assert result.status == "least"
assert result.certificate.selected == (0, 4, 5)
formula = result.certificate.recovery
assert len(formula.coefficients) == 48
```

Use `readout_to_dict(task, sizes=sizes)` and `proof_to_dict(result)` from the
same module to export your own data. Keep the original task and the raw
proof. A summary cannot stand in for either one.

## Formats and budgets

- `nonlocalgames.readout_query.v1` includes a task ID, target matrix,
  ordered array of effects and `setting_sizes`. Null asks the
  [single-observable question](identifiability.md). An array asks for the
  least sufficient subset of complete POVMs. Even the empty array specifies
  a grouped question. Each matrix uses square real and imaginary arrays of
  canonical rational strings.
- `nonlocalgames.readout_proof.v1` binds a task ID and a certificate ID to
  one raw certificate. The certificate ID hashes the canonical JSON object
  containing `task_id` and `certificate`. These bindings permit different
  valid proofs for the same task. Recomputing a digest does not validate a
  false expression, omitted measurement or nonphysical witness.
- A `recovery` carries an offset and one coefficient per ordered effect.
  An `ambiguity` supplies two density matrices. For a grouped query that
  pair witnesses `insufficient`. A `least` certificate includes a recovery
  on its selected settings and an ordered list of single-setting omission
  pairs. A `no_least` certificate gives a recovery on the selected settings,
  a second on all settings except `omitted`, and an ambiguity on their
  intersection.
- The CLI takes a separate `--budget` JSON object of `ExactBudget` overrides.
  The query's aggregate matrix-entry cap counts target and effects together.
  The proof independently applies that cap to all supplied state matrices
  together. This can exceed the query cost even for a valid proof.
  `--max-settings` defaults to 32. The `--max-file-bytes` ceiling defaults
  to 8,000,000 per file and for encoded proof output. `--max-updates`
  applies only to the search in `decide`.

The readout model assumes a common unknown state and correctly calibrated
effects. The files contain no finite-sample noise model or extraction claim.
