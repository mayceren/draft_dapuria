# Development decision record (before final evaluation)

The four-scenario smoke run at commit 971931ed90cc930d3971527935294ace1d814f31
completed successfully (Actions run 47262135744). All six policies achieved
actual Success@5 0.50 and confirmed Success@5 0.25. Binary CFAC made zero
questions; two-step CFAC used 15.75 backend calls per scenario on average.
This is a diagnostic, not evidence of superiority.

A binary terminal utility may fail to reward progress when no recipe becomes
fully confirmed within the lookahead horizon. The development comparison
therefore evaluates an alternative graded utility:
F(s) = max over returned nonempty recipes of 1 / (1 + number of unconfirmed
required ingredient names), or 0 for no valid result. This is a heuristic
for proximity to confirmed feasibility, not a calibrated probability of
actual feasibility. The previous binary variant is retained. Both share
the same question eligibility, two-turn budget, prior 0.5 and question cost
0.05; the only variant is terminal utility. Actual feasibility metrics are
unchanged. Only development scenarios are evaluated in this comparison.

Before final testing, compare CFAC two-step variants on the same 40
development scenarios. Prefer higher actual Success@5, then lower mean
questions, then fewer backend calls; if still tied prefer binary for
simplicity. Record the selected variant and all observed tradeoffs. This
is an exploratory development decision, not evidence of statistical
superiority. Freeze the choice before final evaluation. If neither variant
improves feasibility versus frequency, still report the actual outcome,
including any loss in feasibility and computational overhead. Do not change
the primary final contrast (CFAC two-step vs multi-turn frequency on actual
Success@5) based on final results. The development set has already been
used for smoke testing; only final test is held out for evaluation.

The development workflow verifies the hashes of both manifests against the
first successful generation. It runs only dev.jsonl and uploads outputs
for each variant separately. Dependency ranges are unchanged from smoke;
compare resolved versions across runs before interpreting latency.
