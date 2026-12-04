# CFAC v3: exploratory batch clarification development

Motivation: v2 development run 47291922779 completed 480 records. Its best
CFAC actual S@5 was 55%, confirmed S@5 45%, and fixed P@5 15.5%.
Frequency at five questions achieved 57.5% actual S@5 and 18% fixed P@5.
The v1 oracle diagnostic on the same 40 development scenarios established
a full-corpus upper bound of 75% actual S@5 and 28.5% fixed P@5 under
the original ingredient matcher. No candidate selection or clarification
can exceed this fixed-denominator precision bound on those pantries
without changing the corpus, task, or feasibility assumptions.

## v3 design
Search all 5,000 indexed recipes, not just initial-main-anchored recipes;
retain minimum overlap and title diversity at output. Use one initial
semantic encoding and current ingredient efficiency for scoring.
Questions target recipes with at least one currently matched ingredient;
the all-positive hypothetical answer must meet the original relevance
threshold. Missing canonical names must be askable and unknown.
Exact negative answers suppress those question names and deprioritize
fallback recipes requiring them, not dietary exclusions.

Compare:
- no clarification;
- single-name frequency;
- frequency checklist;
- recipe-oriented checklist;
- counterfactual batch policy, selecting among up to 32 nearest missing
  sets and unions of the first 12 candidate batches;
- full inventory disclosure, a separately labeled oracle reference.

The frequency variants count occurrences across distinct missing-name
sets. All active question policies stop when any confirmed feasible
relevant recipe exists or the item budget is exhausted. Batch width is
at most four; equal item budgets are 5, 10, 15. The counterfactual policy
enumerates every possible positive/negative answer vector for a batch,
with independent availability prior 0.5, and scores the probability
of completing any target set divided by (1 + 0.05 * batch length).
Use a secondary progress heuristic for partial target sets.
This is approximate one-batch VOI, not the original sequential two-step
policy; no claim of theoretical novelty or calibrated probability.

Full disclosure bypasses questioning to supply actual inventory, including
names outside the askable vocabulary. It is not a practical equal-budget
policy. Its number of newly supplied names is recorded separately; zero
asked items must not be interpreted as zero user effort.

## Metrics and safeguards
Run 40 existing development scenarios only, never reuse exposed v1 test
as held-out evaluation. Report fixed S@5/P@5, confirmed S@5, adaptive
precision and coverage, both conversation turns and number of queried
ingredient names. Conditional precision is guaranteed under the simulated
truthful oracle and same matcher; no real-world accuracy claim.
Report unresolved cases among oracle-feasible and oracle-infeasible
pantries. An unresolved pantry is not proof of infeasibility. Do not
count abstentions as correct negatives merely to reach a target.

No difficult scenarios removed, no test results used to tune thresholds.
If no v3 policy meets the desired performance, preserve the finding.
Any corpus expansion must use real, licensed recipe sources, deduplicate
and validate ingredient data, and recompute corpus ceilings on fresh
pantries. Any revised task, e.g. relevance or near-feasibility, requires
independent ground truth and explicit reporting alongside strict metrics;
it must not be relabeled as strict recipe feasibility. Freeze a new
protocol and use a new independent holdout before making final claims.
