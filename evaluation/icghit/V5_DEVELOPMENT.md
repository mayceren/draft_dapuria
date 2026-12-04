# CFAC v5 exploratory development protocol

V4 run 47326075022: Frequency Multi reached 70% actual and confirmed
S@5, 56.5% actual fixed P@5. CFAC Multi Uniform reached 67.5% actual S@5,
65% confirmed S@5, 54.5% actual P@5. Full disclosure reached 90% S@5 and
69.5% P@5. The valid-corpus fixed P@5 upper bound remains 72.5%.

V5 uses the same 66,394 recipe requirements, initial SBERT scoring,
minimum-overlap filter, title diversity, frozen 40 development
pantries and exact feasibility matcher. No previous final-test
scenarios are evaluated. All historical results remain untouched.

Thirteen methods: no clarification, frequency multi, CFAC multi
uniform, full disclosure (oracle), and three response-rate settings
(25%, 50%, 75%) for each of open-only, hybrid frequency, hybrid CFAC.
The hybrid asks one open inventory prompt when fewer than five
distinct confirmed feasible recipes exist, then uses the matching
v4 closed-question policy. Open-only stops after that prompt.
The closed-only controls use the same v4 multi-recipe stop criterion.

Simulation: for each scenario and each initially hidden actual
ingredient, a deterministic SHA-256 draw with seed 20261204 determines
whether the user volunteers the name at a given recall rate.
Separate deterministic ordering caps the reply at four names.
The three policies share the same response for each rate.
Before capping, the recall sets are nested across rates.
After capping, the names need not be nested. No unmentioned name is
treated as absent; no false positives are simulated. The policy
only receives the volunteered names. Hidden actual inventory is used
in the response simulator and outcome evaluation, never in selection.
This is a controlled sensitivity analysis, not a validated model of
human response behavior. Rate denotes per-name recall probability
before the cap, not a guaranteed fraction of inventory revealed.

Maximum effort budget is 15 units, charging one for every named
closed question, one for the open prompt (even if no reply), and one
for each volunteered name. Actual effort, named questions, volunteered
names, open prompts, and dialogue turns are reported separately.
This is a proposed burden proxy, not an empirical human effort scale.
Full disclosure bypasses this budget and reports hidden-name count.
All final recommendations use the original fixed top-five selection;
conditional adaptive precision is paired with coverage.

Report strict actual/confirmed S@5 and P@5, turn/effort cost,
and sensitivity across recall rates. A result above 75% only under
optimistic recall assumptions is not evidence of general user success.
No threshold, denominator, corpus row, or scenario is altered to
manufacture a target. Any selected method needs a frozen protocol
and fresh independent holdout before final claims, plus real-user
validation for claims about open-prompt behavior.
