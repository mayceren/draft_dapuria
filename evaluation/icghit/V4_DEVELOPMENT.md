# CFAC v4 exploratory development protocol

The original v1 final result, v2/v3 development, expansion oracle and
expanded v3 benchmark remain unchanged. Expanded v3 run 47316175197
completed 240 records on 40 development scenarios with 66,394 recipes.
Its best deployable actual S@5 was 67.5% (frequency single/batch), while
VOI batch reached 62.5%, confirmed S@5 57.5%, fixed P@5 45.5%. The
corpus-valid oracle bound is S@5 90%, P@5 72.5%, before title diversity;
full disclosure with actual selection achieved 90% and 69.5%.

V4 retains the same corpus, frozen development scenarios, initial SBERT
query, missing-count-first WLC, exact simulated replies, final diversity
selection, and fixed denominators. No prior final split is evaluated.

Methods: no clarification, v3 frequency batch, v3 VOI batch, frequency
multi, prior-only multi, uniform CFAC multi, contextual CFAC multi,
and full disclosure (oracle). The four multi policies share a stop rule:
five distinct confirmed feasible recommendations, no repairable targets,
or at most 15 ingredient names queried. Batch width is four. V3 controls
stop at one confirmed recipe. Thus the comparison separates the changed
stop rule, prior, and expected-gain heuristic. Actual item counts and
turns are reported. Full disclosure's effort is not zero; newly supplied
names are reported separately.

V4 uses up to 128 nearest repairable recipes; equal missing sets are
grouped and within-group title duplicates removed. Already confirmed
top-five dishes are excluded from target groups. Across-group duplicate
titles may still inflate the surrogate, not the final metric. Targets
have at least one currently matched name and all missing canonical
names must be askable and unresolved. Candidate batches use frequency,
context priors, or bounded combinations of high-priority names and
nearby target checklists.

The context prior uses exact canonical recipe ingredient postings.
Start with the least frequent available ingredient's postings, intersect
other available names if at least 20 recipes remain, smooth conditional
frequency toward marginal frequency with pseudo-count 10 and clip to
[.05,.95]. This is a corpus co-occurrence heuristic, not a calibrated
estimate of household ownership. It does not inspect the source recipe
ID or hidden pantry. Recipe-conditioned pantry simulation may favor
such corpus priors and limits generalization.

For the CFAC multi variants, enumerate at most 16 binary answer vectors
under independent Bernoulli probabilities. Estimate additional
completions capped by the remaining five output slots. Add a partial
progress bonus of 0.1 times the sum of ingredient priorities (each
target contributes capped multiplicity times the product of priors
divided by missing-set size). Divide by 1+0.05 times batch length.
This is a bounded one-batch surrogate, not exact full-corpus VOI.
The common stopping condition does not require a separate gain
threshold; costs affect batch ranking only. This is deliberately
matched across multi-policy baselines.

Report actual and confirmed S@5 and P@5, conditional adaptive
precision with coverage, turns, queried names, state evaluations and
descriptive times. Conditional precision is guaranteed under the
simulator's matcher and truthful replies, not human-rated accuracy.
Strict P@5 cannot reach 75% on this corpus and these pantries under
the established valid-corpus bound. Do not change denominators or
remove cases to achieve a target. Final performance requires a new
independent holdout and frozen protocol, even if the development
target is met. No claim of human cookability, safety or generalization.

The expanded embedding matrix is built in memory, preserving the
original index and source file. Additional recipe text is not exported.
Source rights still require review before public distribution.
