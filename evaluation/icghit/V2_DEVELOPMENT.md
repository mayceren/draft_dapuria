# CFAC v2 exploratory development protocol

The frozen v1 evaluation remains unchanged (commit 4062dfc8113c2dc4a720205e83e01e0fd27ce93d).
Oracle diagnostic run 47289542241 found 52.5% original full-information
Success@5, 55% valid hybrid-pool ceiling, and 75% full-corpus ceiling
on the 40 original development pantries. The full-corpus fixed-denominator
Precision@5 ceiling was 28.5%; 10/40 had no feasible indexed recipe.
These are development bounds, not final-test or deployable results.

## Prototype

Corpus-wide search is anchored to at least one matched initial main
ingredient. This restriction may miss recipes that become relevant after
new main ingredients are confirmed. The query embedding is computed from
initial names only; normalized cosine is fixed over subsequent states.
Current coverage and harmonic efficiency are recomputed, using original
0.9/0.1 WLC as a secondary key after missing-ingredient count. Title
diversity and the original minimum overlap rule are retained. This is
a changed retrieval/selection policy, not merely a clarification ablation.

Questions are drawn from missing canonical names of indexed anchored
recipes, restricted to parser-recognized names; ambiguous generic onion
and soy sauce are excluded. Pruning uses nearest missing count and
frequency, capped at eight candidates per state. Exact-name negative
responses rule out that same question and prune recipes with a known
negative missing name from question generation. The fuzzy matcher may
allow alternate names; this pruning is heuristic, not exhaustive.
Simulated ground truth is used only for replies and evaluation.

## Development comparison

Original dev manifest (40 scenarios; hash in FROZEN.json) only. Do not
rerun the exposed v1 test split as held-out evidence for v2.
Six policies use the same v2 retrieval/selection and candidate pruning:
no clarification, frequency, frequency with confirmed-success stopping,
binary one-step CFAC, binary two-step CFAC, and reciprocal two-step CFAC.
Evaluate budgets 2 and 5, prior 0.5 and cost 0.05. This adds a simpler
stopping baseline to help distinguish selection from stopping.
Policy development is exploratory; do not claim gains until observed.

Fixed output metrics retain the original denominator of five, including
unfilled slots as failures. Adaptive output returns only confirmed
feasible recipes (up to five) or abstains. Its micro precision is
conditional on the recipes returned, and must be reported with coverage,
number returned, and no-output rate. Under truthful exact-name replies
and the same feasibility matcher, 100% conditional precision is expected
by construction, not evidence of real-world accuracy. Strict fixed P@5
and Success@5 remain the comparable v1 metrics. Actual feasibility is
not human-rated relevance or safe cookability. State evaluations and
wall time are descriptive; they are not equivalent to v1 retrieval calls.

If v2 proceeds beyond development, freeze design and parameters before
creating/running a fresh independent scenario manifest. Exclude prior
source rows, exact initial/actual pantry combinations, and document
remaining corpus overlap. The target of 75% is a desired performance
criterion, not a dataset selection criterion; do not discard difficult
cases or change metrics after seeing final results.
