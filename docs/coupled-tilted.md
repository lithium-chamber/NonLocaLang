# Two exact coupled tilted Bell games

Use these fixtures to check whether an implementation resolves a small Bell
advantage at a fixed problem size. Both have four questions and two outcomes per party,
nine positive-probability question pairs, and the same witness dimensions.
The quantum advantages differ by a factor of about 101.4. All scores below
are **normalized acceptance probabilities**. The finite witnesses attain
the exact quantum values, as certified by the separate upper proofs below.

| Rational slope | Exact local value | Attained finite quantum score | Exact nonsignalling value | Attained advantage over local |
|---|---:|---:|---:|---:|
| 98/99 | 24599/29598 | 24601/29598 | 24797/29598 | 1/14799 |
| 999/1000 | 5001995/6003994 | 5001999/6003994 | 5005995/6003994 | 2/3001997 |

## Replay without solving an LP or SDP

From a checkout with the normal package dependencies installed, give the exporter
a **new** output directory. It writes the verifier, raw evidence, and two strict
gap definitions for each case. The verifier and claim CLI use the existing
schemas and default budgets; a saved receipt is not an input proof.
These standalone bundles are not run directories for
[`weighted-chsh search`](weighted-chsh.md#searching-across-archived-grids).
The [evidence catalog](catalog.md) can search both formats together.

```sh
python scripts/coupled_tilted_fixtures.py output/coupled-tilted
for c in output/coupled-tilted/98-99 output/coupled-tilted/999-1000; do
    python -m nonlocalgames claim "$c/game.json" "$c/gap.json" "$c/evidence.json"
    python -m nonlocalgames claim "$c/game.json" "$c/microgap.json" "$c/evidence.json"
done
```

Both positive-gap claims return `proved`. For a strict gap greater than
1/1,000,000 the first returns `proved` and the second `unknown`, not
`disproved`. The second realization beats local by about 0.000000666, but
the default evidence array supplies only the looser nonsignalling upper
bound for quantum play. An absolute tolerance of 0.000001 would hide that
realization's entire advantage. No default tolerance is changed.

For direct use, import `coupled_tilted_game`, `coupled_tilted_strategy`, or
`coupled_tilted_evidence` from `nonlocalgames.certificates.coupled_tilted`.
They take an exact slope (e.g. `"999/1000"`), restricted to the two rows above.
The last function returns `(game, artifacts)` for `verify_evidence_bundle` or
`assess_gap`; the quantum proof is a finite tensor-product lower certificate.

## From signed correlations to a promised game

The raw expression is [Wang, *The cost of direction in quantum Bell certification*,
Eq. 2 (v3)](https://arxiv.org/html/2609.10162v3), with bridge coefficient
`g = (2−α)/2`. It sums

* `α A₀ + A₀(B₀+B₁) + A₁(B₀−B₁)`,
* `α B₂ + A₂(B₂+B₃) + A₃(B₂−B₃)`, and
* `g A₀B₂`.

The rational chord `q=4+t(α−2)` through `q²=8+2α²` gives
`α=2−8(1−t)/(2−t²)`. The bridge and both tilt marginals are scored on
question (0,2), drawn with probability `4α/W`, where `W=16+4α`.
Equal positive signs win, equal negative signs lose, and unlike signs earn
`(α−g)/(2α)`. Each of the eight CHSH edges has prior `2/W` and rewards its
signed parity. Output 0 denotes +1. For a nonsignalling strategy with raw
score G, the compiled game therefore scores `(G+8+2α−g)/W`.

## What gets checked

* **Local.** The ordinary enumeration checker rechecks the claimed optimum and
  a deterministic maximizing response. The tests separately evaluate the raw
  expression on all 256 deterministic assignments.
* **Quantum.** Each party holds a main and an auxiliary qubit. Write `c=q/4`;
  choose a traceless rational Pauli combination S with `S²=(1−c²)I`. The
  auxiliary density `σ=(I⊗I+S⊗S/(1−c²))/4` correlates the two signs of S.
  In the main |00⟩, |11⟩ sector use diagonal blocks `(1±2α/q)σ/2` and
  off-diagonal block `(S⊗I)σ/(2c)`. The local observables use S instead
  of an irrational coefficient of X or Y; Bob's last observable is −Y.
  Checking the resulting rational state and all POVMs needs joint dimension 16,
  realified PSD size 32, and no rules beyond the ordinary exact witness checker.
  The tests compare all 64 Born cells (including all 28 cells of prior zero)
  with an independent correlator formula.
* **Nonsignalling.** The primal has uniform marginals, perfect signed parity
  on both CHSH blocks, and equal signs on the bridge. Unused rows stay uniform.
  The dual uses a signed path from A₀ to −A₀ in the first block and one from
  B₂ to −B₂ in the second. Each adjacent pair of signs u,v has nonnegative
  slack `1−uv−α(u−v)/2`; the differences telescope by nonsignalling. With
  bridge slack `g(1−ab)` this bounds the raw score by `8+g`. The code
  expresses these multipliers in the existing LP row order; the checker
  verifies all primal equalities, dual inequalities, and matching objectives
  exactly. No floating-point solve or rational reconstruction is involved.

## Close the quantum intervals with separate upper proofs

Generate the additional proof for each game in a new directory. Supply both
raw arrays to the catalog under the same claim definition.

```sh
python scripts/coupled_tilted_fixtures.py output/tilted-sos --export-upper
d=output/tilted-sos/999-1000
nonlocalgames catalog --pool \
    --bundle "$d/game.json" "$d/microgap.json" "$d/evidence.json" \
    --bundle "$d/game.json" "$d/microgap.json" "$d/upper.json"
```

Each independent replay is inconclusive for this threshold. The second
supplies the missing commuting upper bound but lacks a local lower witness.
Joint replay proves equality of the finite, closure and commuting values at
$5001999/6003994$. The exact advantage $2/3001997$ is smaller than one
millionth, so the joint verdict is **disproved**. The larger advantage in
the first game exceeds this threshold. Both strict zero-gap claims stay
proved. The nonsignalling intervals remain unchanged.

For the Python API append `coupled_tilted_upper(slope)` to the default tuple
of artifacts and pass that tuple to `assess_gap`. The upper artifact uses
the [rational binary SOS checker](binary-sos.md). The checker receives the
full verifier and square factors. It does not know either slope or the
closed-form bound.

### Five squares

Write $P_0,P_1$ for the tilted party's reflections and $Q_0,Q_1$ for the
other side's. Put $R=Q_0+Q_1$, $S=Q_0-Q_1$ and

$$
T=\alpha P_0+P_0R+P_1S,\qquad C=\alpha P_1-P_0S-P_1R.
$$

Using $RS+SR=0$ and $R^2+S^2=4I$ gives $T^2+C^2=(8+2\alpha^2)I=q^2 I$.
Hence the [Bamps–Pironio identity, Eqs. 22 and 25](https://arxiv.org/pdf/1504.06960#page=5)
can be written as

$$
qI-T=\frac{(qI-T)^2+C^2}{2q}.
$$

Use these two squares with Alice tilted on questions 0 and 1, then with
Bob tilted on 2 and 3. The fifth square is $g(A_0-B_2)^2/2$, the bridge
deficit. Together they bound the raw expression by $2q+g$ as in
[Wang, Eq. 2](https://arxiv.org/html/2609.10162v3). Dividing all five weights
by $W$ and accounting for the constant in the compiled game yields
$U=(2q+8+2\alpha)/W$. Both slopes make every coefficient rational.
Verification expands 126 ordered products and checks every residual exactly.
This does not solve a conditioned hierarchy or establish a minimum dimension.
