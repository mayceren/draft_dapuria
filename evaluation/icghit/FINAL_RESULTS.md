# Held-out final evaluation (2026-12-04)

Status: final run completed; analysis only. No policy retuning after test.
Source: [Actions run 47277514404](https://github.com/mayceren/draft_dapuria/actions/runs/47277514404),
aggregate artifact [15815597261](https://github.com/mayceren/draft_dapuria/actions/runs/47277514404/artifacts/15815597261).
Artifact ZIP SHA-256: 81e8a5ac2a720c088f7b9be1494e3fc319607f2562b3c06b68be8e85a4e8600d.
Evaluation commit: 4062dfc8113c2dc4a720205e83e01e0fd27ce93d.
Test manifest SHA-256: ffd37dde2a6f9c2be4c6fe2a57fd9122f6bcc44b09a8561b0a1784e10aefb8e8.
Verified 1,200 distinct scenario-method records (200 scenarios, six policies).
The downloaded development and final artifacts have identical pre-run index
file hashes and dependency lists. The core versions are NumPy 2.4.6,
ChromaDB 1.5.9, sentence-transformers 5.7.0. Model revision is not pinned.

## Overall results

Success and precision columns are percentages. Calls and turns are means.
Time is descriptive wall-clock seconds; minimum missing is a mean over
nonempty output. All methods returned a nonempty list for all 200 scenarios.

| Policy | Actual S@5 | Confirmed S@5 | Actual P@5 | Turns | Calls | Seconds | Min missing |
|---|---:|---:|---:|---:|---:|---:|---:|
| No clarification | 47.0 | 16.5 | 10.0 | 0 | 1.000 | 2.419 | 0.700 |
| Original frequency, one question | 45.5 | 17.0 | 9.8 | 0.995 | 1.400 | 3.229 | 0.690 |
| Random, multi-turn | 45.0 | 17.0 | 9.6 | 1.940 | 1.430 | 3.303 | 0.735 |
| Frequency, multi-turn | 45.0 | 17.0 | 9.7 | 1.940 | 1.665 | 3.823 | 0.690 |
| CFAC one-step | 48.0 | 19.0 | 10.5 | 0.120 | 5.625 | 13.781 | 0.685 |
| CFAC two-step (preselected primary) | 48.0 | 19.0 | 10.5 | 0.200 | 17.770 | 45.001 | 0.685 |

## Primary contrast: CFAC two-step minus multi-turn frequency

Actual S@5: +3 percentage points (96 vs 90 successes); discordant pairs
7 wins and 1 loss, exact two-sided McNemar p=0.0703125. The paired percentile
bootstrap 95% CI is [+0.5,+6.0] percentage points. With only eight discordant
pairs, the percentile interval and discrete exact test need not agree; report
both and do not claim significance at 0.05 using the exact test. No prespecified
noninferiority margin exists; do not claim equivalence or noninferiority.

Confirmed S@5: +2 pp (38 vs 34); exact p=0.125 (4 wins, 0 losses), percentile
bootstrap CI [+0.5,+4.0] pp. Actual P@5: +0.8 pp; bootstrap CI approximately
[+0.10,+1.70] pp.

Questions: 0.20 vs 1.94, difference -1.74 (95% paired bootstrap CI
[-1.81,-1.665]), relative reduction 89.69%. Calls: 17.77 vs 1.665,
difference +16.105 (CI [14.865,17.43025]); about 10.67 times as many calls.
Mean wall time 45.00 vs 3.82 s, not a controlled hardware benchmark.

## Exploratory ablation and masking strata

One-step achieved identical per-scenario binary success outcomes to two-step
(0 discordant pairs, exact p=1); both had 96 actual and 38 confirmed
successes. One-step reduced turns by 93.81% versus frequency. Compared with
two-step, one-step had 0.08 fewer turns and 12.145 fewer backend calls on
average. The same ordered recipe-ID lists occurred in 198/200 scenarios.
One-step is a promising simpler policy in these data, not a newly selected
primary method or evidence of general equivalence.

| Target hidden proportion | Actual mean hidden | Frequency actual S@5 | CFAC1 actual S@5 | CFAC2 actual S@5 | Frequency turns | CFAC2 turns |
|---|---:|---:|---:|---:|---:|---:|
| 0% | 0.00% | 52% | 52% | 52% | 1.88 | 0.24 |
| 25% | 26.11% | 48% | 50% | 50% | 1.92 | 0.20 |
| 50% | 52.74% | 46% | 48% | 48% | 2.00 | 0.14 |
| 75% | 75.95% | 34% | 42% | 42% | 1.96 | 0.22 |

Each stratum contains 50 scenarios. These are descriptive exploratory
results, not separate confirmatory tests. Actual S@5 for no clarification
was 47%; CFAC2 improved on it by only 1 pp (exact p=0.5).

## Draft interpretation for the manuscript

The prespecified two-step policy achieved an actual feasible Success@5 of
48.0%, compared with 45.0% for multi-turn frequency-based clarification.
The difference was not statistically significant under the exact McNemar
test (p=0.0703). The policy reduced mean clarification turns from 1.94 to
0.20, an 89.7% reduction, at the cost of increasing mean backend calls from
1.665 to 17.77. Confirmed feasible Success@5 increased descriptively from
17.0% to 19.0%. In an exploratory ablation, one-step lookahead achieved the
same measured success and precision with fewer questions and backend calls,
suggesting that deeper lookahead did not provide additional measurable
benefit under the evaluated interaction budget and question set. These
results support a trade-off between interaction burden and computational
cost, rather than a claim of statistically established feasibility gains.

## Limitations and reporting safeguards

- Simulated recipe-conditioned pantries, not real household observations;
  hidden proportions refer to ingredient names, not amounts. Source recipe
  rows and exact pantry combinations are split-disjoint, not unseen corpus
  recipes. Actual feasibility is defined using the existing fuzzy ingredient
  matcher, not proof that a dish can physically or safely be cooked.
- The fixed ten-staple question set and truthful exact-name binary replies
  limit generalization. No LLM dialogue comprehension or user satisfaction
  was assessed. Both the original one-question baseline and multi-turn
  frequency are policy simulations rather than complete UI reproductions.
- Baselines do not have CFAC's utility-based stopping rule. Reduced turns
  reflect the combined question-selection and stopping policy; this design
  does not isolate the contribution of adaptive stopping versus lookahead.
  A shared-stop baseline would be a separate future experiment, not a
  post-hoc change to the frozen evaluation.
- No-clarification was already competitive. Confirmation can change retrieval
  and ranking in ways that hurt actual feasibility; more questions do not
  necessarily improve recommendations.
- No claim of overall superiority, human satisfaction, statistically
  significant primary gain, or noninferiority. Do not choose a new primary
  contrast from held-out results. Other comparisons and strata are exploratory.
- Preserve artifact ZIPs locally because Actions artifacts may expire.
- The thesis/APJITM retrieval implementation is shared infrastructure;
  this study evaluates a separate clarification-policy question and new
  simulated outcomes. Related manuscripts and AI assistance should be
  disclosed in accordance with the venue's policy.
