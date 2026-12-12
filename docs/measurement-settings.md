# Which trusted measurement settings are indispensable?

A [trusted readout task](identifiability.md) can contain outcomes from several
calibrated measurements. A setting contributes its entire conditional table.
The question here is whether one sufficient subset of the supplied settings
is contained in **every** sufficient subset. Such a subset is called *least*
under inclusion.

## Example with six settings

```python
from nonlocalgames.identifiability import decide_least_settings, verify_least_settings
from nonlocalgames.protocols.interactive.type2_diagnostics import type2_readout_task

task = type2_readout_task(1, 0, calibrated=True)
sizes = (16,) * 6
result = decide_least_settings(task, sizes)
assert result.status == "least"
assert result.certificate.selected == (0, 4, 5)
assert verify_least_settings(task, sizes, result.certificate) == result
```

Block sizes partition the ordered effects into contiguous, complete POVMs.
Each size must be a positive integer. Each block must sum exactly to identity.
The grouped task ID binds the readout ID and all block sizes. Settings are
numbered from zero in supplied order. A recovery formula uses only the
selected blocks, concatenated in that order.
The [readout CLI](readout-files.md) can export and independently verify
the complete proof, including every required omission witness.

## Three outcomes

| Status | Mathematical conclusion | Independently checked evidence |
|---|---|---|
| `insufficient` | Even the full collection leaves the target ambiguous | Two states agreeing on every outcome and differing on the target |
| `least` | One sufficient subset is contained in every sufficient subset | A recovery on that subset and, for each selected setting, an ambiguity on **all** settings except that one |
| `no_least` | Some subsets suffice but there is no least one | Two sufficient subsets with an insufficient intersection |

A constant observable needs no measurements. Its least subset is empty.
By contrast, two copies of the same informative setting may each suffice
alone. If their intersection cannot recover the target, no least subset
exists. Even a unique minimum-cardinality subset need not be least.
For example, package X and Y qubit measurements as a single POVM that
reports a fair choice of basis along with the outcome. The combined setting
alone recovers the sum of X and Y expectations. So do the separate X and
Y settings together. A design with all three available has a unique
one-setting solution and no least solution.

### Why linearly many span tests suffice

Sufficiency is monotone under adding settings. Start with the full set,
checking that it suffices. For each setting $i$, try deleting it from the
current sufficient set $S$.

1. If $S$ without $i$ still suffices, drop $i$ and retain that recovery.
2. Otherwise restore every previously deleted setting while still omitting
   $i$. If the resulting set fails, its ambiguity witnesses that every
   sufficient set must include $i$.
3. If restoring those settings succeeds, the two sufficient sets are $S$
   and the full collection except $i$. Their intersection failed in step 1.
   Any least set would have to lie inside this insufficient intersection,
   which is impossible.

If the loop finishes, the remaining set suffices and each member is
indispensable. At most $1+2m$ span decisions are required for $m$ settings.
The bound counts decisions, each of which has its own matrix costs.
`max_updates` covers elimination across the entire search. `max_settings`
defaults to 32. The original exact budget applies to the complete input
before any settings are dropped. A failed budget check gives no verdict.

## The least Type 2 readout

In the [two-bit experiment](type2-diagnostics.md), fix a nonzero binary mask
and either target parity. The least subset of the six supplied settings is
**ZZ, parity-X and parity-Y**. One recovery uses only those three tables.
With $k$ the common parity pass probability and $C_j$ the signed free-bit
correlations on that sector, the target overlap is

$$
F=(k+C_Z+C_X-C_Y)/4.
$$

For necessity, write each four-level local register as a parity qubit
followed by a free qubit. The free bit orders the two words in each parity
sector numerically. This is an invertible binary linear coordinate change
for every nonzero two-bit mask. It permutes the computational basis and
also permutes the Walsh basis by the inverse transpose. Thus the original
local Z and H readouts measure Z on both bits and X on both bits,
respectively. The calibrated readouts measure Z on parity and X or Y on
the free bit.

Each row in the following table supplies a pair for the experiment that
omits the named **joint** setting. The operator $L$ acts on one laboratory
and $D$ on the two laboratories in Bob then Alice order.

| Omitted setting | $L$ in parity, free order | $D$ |
|---|---|---|
| ZZ | $I\otimes Z$ | $L\otimes L$ |
| parity-X | $Z\otimes X$ | $L\otimes L$ |
| parity-Y | $I\otimes Y$ | $-L\otimes L$ |

Use the two states $\rho_\pm=(I_{16}\pm D)/16$. Each $D$ is a traceless
Hermitian involution, so these are positive and normalized. In each
retained joint setting at least one local basis has zero diagonal for $L$.
Consequently all 80 remaining cells have probability $1/16$ in their
respective conditional tables for **both** states. On the target, both
parity bits are fixed to the same value and the free bits form a plus
Bell pair. Each $D$ has eigenvalue +1 on that target, so the target overlaps
are zero and $1/8$.

Even with exact probabilities, any single estimate from those five settings
must therefore have absolute error at least $1/16$ on one of the two states.
This lower bound applies to this omission experiment. The result concerns
the six calibrated choices and the unrestricted density domain. Other
measurement designs or additional state promises can change the conclusion.

The [Pauli test](../tests/protocols/interactive/test_type2_setting_oracle.py)
constructs these certificates independently of elimination. The
[protocol test](../tests/protocols/interactive/test_type2_settings.py)
replays the solver's own pairs through the two-prover experiment.
