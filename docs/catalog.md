# Searching across finite-game evidence

The catalog replays a set of archives and standalone claim files, groups
observations by exact mathematical question, and keeps every original
assessment. It accepts the following inputs in any combination.

| CLI option, repeatable | Python keyword | What is checked |
|---|---|---|
| `--bundle GAME DEFINITION EVIDENCE` | `bundles=[(game, definition, evidence)]` | A [value or strict-gap claim](claims.md) bound to a finite verifier and an array of raw evidence envelopes |
| `--weighted DIRECTORY` | `weighted=[directory]` | A stable [weighted CHSH run](weighted-chsh.md), its manifest, prefix, screen records and member evidence |
| `--xor3 FILE` | `xor3=[file]` | A complete [uniform XOR3 corpus](xor3.md), including all 512 relabellings and their target proofs |

## Compare thresholds on one verifier

Generate the [coupled tilted fixtures](coupled-tilted.md) in a new directory.
The two claims below share all three proof artifacts. Each has its own identity.

```sh
python scripts/coupled_tilted_fixtures.py output/tilted
case_dir=output/tilted/999-1000
nonlocalgames catalog \
    --bundle "$case_dir/game.json" "$case_dir/gap.json" "$case_dir/evidence.json" \
    --bundle "$case_dir/game.json" "$case_dir/microgap.json" "$case_dir/evidence.json" \
    --status unknown --include-inputs
```

The full summary counts two questions. Only the claim with threshold
`1/1000000` matches the filter. The supplied quantum point proves a positive
advantage of at least `2/3001997`. The supplied upper bound leaves the larger
threshold open. Filtering by verifier alone would select both questions.

For a larger comparison, generate the default fine grid, a coarse grid and a
complete corpus as in their respective guides. This command checks 554 members
from three sources. It shows just the summary and coverage.

```sh
nonlocalgames catalog --weighted output/chsh-grid --weighted output/chsh-coarse \
    --xor3 output/xor3/corpus.json --max-members 554 --limit 0
```

The grids overlap on 21 questions. Together with the 512 labelled XOR3
questions this gives 533 distinct claims, with 497 proved and 36 disproved.
The three XOR3 representatives are counted separately in the orbit histogram.
Each transported member cites its representative mask, orbit ID and the source
artifact IDs in the same order as its target artifact IDs.

## Join and optional joint verification

An exact claim ID binds the verifier, ordered resource contracts, relation and
threshold. Names play no role. Different sampling laws, even unused payoff
rows, dimension caps or thresholds can change the question. A bundle source ID
hashes its claim ID and sorted set of artifact IDs. Reordering or repeating
an artifact cannot create a second source. Each replay preserves the original
order and multiplicity. Weighted sources use run IDs and XOR3 sources hash
the complete canonical corpus. A repeated source ID is an error.

Independent replay is the default. A proof resolves a question with an
inconclusive observation elsewhere. An opposing disproof, conflicting
assessment or inconsistent completed intervals quarantine the question.
`unknown` requires a completed inconclusive replay. `unverified` means there
was no completed replay and no conflict. Inspect each member's assessment
for failures. A weighted generation failure has no assessment and retains its
execution status in the weighted observation. Missing grid suffixes appear
only in run coverage. The [weighted search](weighted-chsh.md#searching-across-archived-grids)
offers additional grid-specific filters and an observation-only mode.

Use `--pool` or `pool=True` to test whether two or more completed members of
the same question supply complementary evidence. For example, one bundle
might certify the local optimum and another a higher finite quantum score.
Each alone can leave the gap unknown. The joint check deduplicates verified
proof inputs by artifact ID and submits their raw envelopes to the ordinary
claim checker. Numerical hints, saved receipts and entire failed members
are excluded. A pooled attempt is a separate assessment and adds no source.
If this attempt exceeds the caller's budget, independent verdicts remain
available. Conflicts take precedence over all supporting verdicts.

## Retrieve and replay a result

```python
from pathlib import Path
from nonlocalgames.claims import assess_gap
from nonlocalgames.discovery.catalog import load_catalog

root = Path("output/tilted/999-1000")
catalog = load_catalog(bundles=[(root / "game.json", root / "gap.json", root / "evidence.json")])
question, = catalog.search(status="proved")
member, = catalog.resolve(question.claim_id).members
assert assess_gap(member.game, member.claim, member.artifacts,
                  budget=member.budget) == member.assessment
```

The JSON report includes the checker source digest and available Git revision.
The weighted run ID identifies the producer manifest. A bundle or XOR3 archive
does not assert a producer revision. To reproduce a displayed assessment with
`--include-inputs`, select the question's `game` and `definition`, then look
up each entry of the member's `artifact_ids` in that question's `artifacts`
object, in order. These three JSON documents are the inputs for
`nonlocalgames claim`. Use the member's recorded budget. For a joint replay,
use `pooled.artifact_ids` and the top-level budget. For XOR3 this checks the
labelled target directly. Replaying the original archive also checks how
the proof was transported. Keep the archives for provenance.

All filters intersect. `--source-id` selects questions observed in a source
and retains every origin, including evidence from other sources. Exact
`--verifier-id`, `--claim-id` and `--status` filters, then `--offset` and
`--limit`, apply after replay. An empty result makes no scientific claim.

The catalog retains raw evidence in memory. `--max-members` bounds the total
recorded input count before member replay. `--budget` accepts a JSON object
of [verification limits](claims.md#budgets-and-trust-boundary). Each weighted
member also respects the manifest's ceilings. Malformed files, broken archive
bindings and incomplete XOR3 replay abort the import. These count and size
limits give no wall-clock guarantee. Run this on stable, completed snapshots.
