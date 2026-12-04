# ICGHIT CFAC research

Status: implementation and four-scenario backend smoke pilot completed; development comparison running; held-out final results not yet available.

Baseline: draft_dapuria/dapuria commit `09a664aa7115d22b2ce75cfcb8f4e998c1ce8239`.

Develop and test CFAC on this branch only. Freeze the backend and compare clarification policies using independent simulated pantry scenarios; separate development from final testing. Report actual versus confirmed feasibility, question counts and computational overhead. Do not reuse APJITM results. Record assumptions, seeds, configuration and input hashes. The finite-horizon value-of-information policy adapts established decision theory; global novelty is not established. AI-assisted code requires author review and verification before publication.

## Local execution (from repository root)

Use the existing Dapuria environment with the original 5,000-recipe Chroma
index and embedding model. No Ollama server is required for this study:
answers are simulated binary responses, not natural-language conversations.

    python -m pip install -e .
    python -m pip install pytest
    python -m pytest tests/test_cfac.py tests/test_cfac_experiment.py -q
    python evaluation/icghit/build_manifest.py evaluation/icghit/manifests
    python evaluation/icghit/run.py evaluation/icghit/manifests/dev.jsonl evaluation/icghit/results/dev.jsonl --budget 2 --cost 0.05 --prior 0.5
    python evaluation/icghit/analyze.py evaluation/icghit/manifests/dev.jsonl evaluation/icghit/results/dev.jsonl evaluation/icghit/results/dev_summary.json

The generator refuses to overwrite an existing output directory. Its default
seed is 20261204, yielding a target of 40 development and 200 test scenarios
(10 and 50 per target masking level 0%, 25%, 50%, 75%). Keep the generated
manifest and metadata; report actual masking fractions. Source rows, exact
actual pantries and exact initial ingredient sets are disjoint across splits.
The corpus is shared with earlier work; overlapping semantic queries are
possible. Simulated pantries are conditioned on corpus recipes: half the
slots retain every listed requirement and half remove one non-anchor
requirement before adding random common staples. This is not household data
or a test of generalization to unseen recipes. Omission by name is not
necessarily absence under fuzzy matching. Generic ambiguous onion/soy sauce
names are excluded; dialogue-level type clarification is outside scope.

## Evaluation and decisions to freeze before final testing

- All methods share the original retrieval, WLC (0.9/0.1), final selection,
  top five outputs and eligibility of ten common staples. The simulator
  uses exact normalized-name answers, with the documented sugar alias
  canonicalization; recipe coverage uses Dapuria ingredient matching.
  A negative answer limits future questions but does not mean a dietary
  prohibition. Questions are not unrestricted inventory acquisition.
- Original Dapuria is its single-question frequency policy, not a UI
  reproduction. The remaining-turn budget is two by default; the one-
  and two-step policies can stop early. Re-querying uses original
  backend behavior and a deterministic ordering of newly confirmed names.
- Primary contrast: CFAC two-step versus multi-turn frequency on actual
  feasible Success@5. Question count and confirmed feasibility are
  complementary outcomes; actual feasibility is not a guaranteed improvement.
  The analysis reports paired percentile-bootstrap intervals and exact
  McNemar tests; secondary contrasts are exploratory.
- The prior 0.5 and per-question cost 0.05 are provisional assumptions.
  Use development results only to choose/freeze settings and document
  choices before running the test split. Never tune on final outcomes.
- No-result is a failure for Success@5 and Precision@5. Minimum missing
  is conditional on nonempty output; report no-result rate separately.
- Quantity, substitutions beyond the backend matcher, equipment, dietary
  safety, cooking skill, and human satisfaction are not assessed.

After pilot validation and parameter freeze, substitute test.jsonl and unique
test output paths in the run/analyze commands. The runner verifies backend
configuration and records corpus/manifest SHA-256, Git commit and dependency
versions. Keep the index and environment fixed; record an index checksum or
snapshot and ensure the worktree is clean separately. Do not rebuild an
existing thesis index merely for this study. Execution time is measured
within each simulation and may be affected by caching/warm-up.

GitHub Actions research checks run synthetic tests and generate manifests
only. They do not run SBERT retrieval or report empirical performance.

## Frozen final evaluation

Development comparison: Actions run 47262943203, 40 development scenarios,
binary and reciprocal utilities, budget 2, prior 0.5, cost 0.05. The exact
selection rule is recorded in DEVELOPMENT.md. After both complete summaries
are available, use:

    python evaluation/icghit/freeze.py binary_summary.json reciprocal_summary.json evaluation/icghit/FROZEN.json

Review the generated decision and commit FROZEN.json on the research branch
only. That push triggers icghit-final.yml. Do not create the file before the
two complete development summaries are validated. The workflow uses ten
interleaved shards of 20 final scenarios (120 records per shard) and
aggregates only after all ten jobs succeed. The full test manifest hash
is retained in every result. Merge checks the number/identity of all
records, frozen settings, manifest, index file hashes and installed
dependency lists, then analyze.py checks that all 1,200 paired results
exist before generating summary.json.

The core package versions (numpy, ChromaDB, sentence-transformers) are pinned
from development. Other dependencies are recorded; transitive dependency,
model revision and runner differences remain reproducibility limitations.
Wall-clock times from parallel runners are descriptive; backend-call counts
are a more direct measure of lookahead overhead. The workflow is untested
end-to-end until the frozen decision is committed. No held-out results
should be viewed or used to tune parameters before that decision.
