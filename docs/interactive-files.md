# Replaying interactive experiments from JSON

An experiment specifies one trusted verifier and one supplied strategy.
Replay computes the exact score and, optionally, all unconditional transcript
probabilities. The [single-prover](protocol-events.md) and
[Alice-then-Bob](two-prover-events.md) schedules give the same matrix slots
different owners and local measurement rules. The file must name the schedule.

## Try the four controls

Choose a new directory. The exporter prints a JSON mapping from filenames to
experiment IDs and refuses to overwrite an existing directory.

```sh
python scripts/interactive_fixtures.py output/interactive
nonlocalgames interactive replay output/interactive/split-bell-retain.json
nonlocalgames interactive replay output/interactive/split-bell-dephase.json --transcripts
nonlocalgames interactive replay output/interactive/bit-relay.json
nonlocalgames interactive replay output/interactive/phase-bit-hint.json
```

| File | First and second moves | Question selection | Score | Leaves |
|---|---|---|---:|---:|
| `split-bell-retain.json` | Same prover retains a qubit | After answer | 1 | 16 |
| `split-bell-dephase.json` | Same prover dephases that qubit | After answer | 1/2 | 16 |
| `bit-relay.json` | Alice replies, Bob reads a forwarded bit | After answer | 1 | 16 |
| `phase-bit-hint.json` | Each prover receives a common phase bit and a qubit | Case only | 1 | 64 |

The two memory examples use the same verifier. To compare multiple strategies
against it, pass the same trusted `--expect-protocol-id ID` to each replay.
To require one specific verifier and strategy, use `--expect-id ID`. Both
guards can be given together. A mismatched ID, malformed file or failed check
exits with an error and no verdict.

## From a typed program

```python
import json
from fractions import Fraction
from nonlocalgames.protocols.interactive import TwoProverProgram
from nonlocalgames.protocols.interactive.examples import two_prover_bit_relay
from nonlocalgames.protocols.interactive.wire import program_to_dict, replay_document

protocol, strategy = two_prover_bit_relay()
fixed = TwoProverProgram.from_tables(protocol, strategy, bob_questions_by_case=(0, 1, 0, 1))
general = TwoProverProgram.from_tables(protocol, strategy)
document = program_to_dict(fixed)
checked = replay_document(json.loads(json.dumps(document)), expected_id=document["experiment_id"])
other = replay_document(program_to_dict(general))
assert checked.result == other.result
assert checked.result.acceptance_probability == Fraction(1, 2)
assert checked.strategy_id == other.strategy_id
assert checked.protocol_id != other.protocol_id
assert checked.program.lower() == (protocol, strategy)
```

Both declarations happen to deliver the same questions. The case-only
declaration forbids reading Alice's answer to choose Bob's question, even
for impossible answers and zero-prior cases. Permitting a continuation
indexed by the answer is a different contract. A case-only question can
still correlate with Alice's input. It does not imply independent quantum
preparations.

For saved files use the CLI or `nonlocalgames.core.json_file.read_json`
before `replay_document`. An ordinary JSON decoder may discard repeated
keys before the checker sees them.

## Data and identity

The `nonlocalgames.interactive_experiment.v1` document contains three tables
and four identifiers. All IDs are versioned SHA-256 digests of canonical
JSON. They describe the declared representation. Equality up to arbitrary
unitary changes of basis or equivalent Kraus decompositions is outside this
identity convention.

| Field | Bound data |
|---|---|
| `interface_id` | Schedule, named register dimensions, and question rule |
| `protocol_id` | Interface ID and complete verifier, including counterfactual continuations and terminal effects |
| `strategy_id` | Schedule, delivered register dimensions and the two local move tables |
| `experiment_id` | All three component IDs |

The strategy excludes the retained verifier dimension and the verifier's
question-selection rule. Indices in arrays remain ordered. Changing a local
register's spelling or exchanging the two deliveries within a single turn
does not change the canonical representation. Export first checks the typed
event program and performs exact replay. Import checks the bindings,
reconstructs the typed schedule and runs the same replay from raw inputs.

- `interface` declares `schedule`, `dimensions` and `question_rule`.
  For `two_round`, dimensions are `reference`, `first`, `second`.
  For `two_prover`, they are `reference`, `alice`, `bob`. The prepared
  density uses reference ⊗ late message ⊗ early message order.
- `verifier.cases` stores prior, early question, state and a continuation
  per first answer. The `after_answer` rule reads the continuation's question.
  Only the two-prover schedule supports `case_only`, which additionally
  requires `verifier.bob_questions_by_case` to agree with all continuations.
- `strategy` contains `first` and `final`, or `alice` and `bob`. A first
  move holds Kraus terms grouped by classical answer. An empty group is
  the zero map. Final moves are keyed by the first question, own first
  answer and second question on the one-prover schedule. Bob moves are
  keyed exclusively by the delivered Bob question. No input file can
  select a different dispatch rule or inject a callback.

Priors, Kraus weights and matrix entries use canonical rational strings.
Each matrix has square real and imaginary arrays. The checker enforces
coverage, physical dimensions, positivity, trace preservation, measurement
completeness and valid acceptance effects, including on unused branches.

## Limits and results

The default file limit is 8,000,000 bytes per input, adjustable with
`--max-file-bytes`. The same ceiling applies to the canonical experiment
document. Supply a separate `--limits FILE` to override selected
[replay budgets](interactive-replay.md). For example, this policy allows
up to two Kraus terms and sixteen transcript leaves.

```json
{"max_kraus_terms": 2, "exact": {"max_events": 16}}
```

All other limits retain their interactive defaults. The decoder bounds
dimensions, array counts and cumulative matrix slots. The replay planner
checks the dense work estimate before matrix contractions. These limits
do not bound elapsed time. The experiment cannot override them.

The result schema `nonlocalgames.interactive_result.v1` labels the guarantee
`exact_strategy_score`. The optional transcripts include the verifier's
private case and impossible outcomes. Sum `probability` to get one and
`accepted_mass` to get the score. A player's operations never receive
the analyst's full transcript. The result cannot replace the raw experiment
as a replay input. A perfect score by itself establishes neither optimal
performance under a different resource contract nor self-testing.
