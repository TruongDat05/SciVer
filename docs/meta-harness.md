# SciVer Meta-Harness guide

## Scope

Meta-Harness is an additive, prompt-only optimization workflow for SciVer.
A candidate is data containing exactly four `string.Template` sources:
`direct`, `analytical`, `parallel`, and `sequential`. Candidates cannot change
the solver, claims, context, captions, evidence or image order, request shape,
labels, parser, metrics, or evaluation procedure.

The implemented lifecycle is:

```text
prepare paper split
  -> evaluate unchanged cot baseline on validation
  -> propose two prompt families
  -> validate and store immutable candidates
  -> evaluate on the same validation samples
  -> update history and Macro-F1/resource Pareto frontier
  -> stop, resume, or repeat
  -> select validation winner
  -> freeze winner as meta_cot
  -> explicitly confirm one gemma-4-26B-A4B-it final-test execution
  -> transfer the exact frozen prompt bytes to the other three models
```

Final-test outcomes never select or modify a prompt. This implementation does
not fine-tune models, export weights, or download models. Finalization evaluates
both the unchanged `cot` baseline and frozen `meta_cot` exactly once per model.

## Architecture

The implementation reuses production SciVer boundaries:

| Layer | Responsibility |
| --- | --- |
| `meta_harness/baseline.py` | Validate or atomically export `baseline_cot.json` from canonical `COT_PROMPT` text |
| `utils/dataset_adapters.py` | Load and validate released or normalized SciVer records |
| `meta_harness/split_manager.py` | Build and verify deterministic paper-disjoint splits |
| `meta_harness/proposer/codex_cli.py` | Invoke the local read-only proposer through an injectable subprocess boundary |
| `meta_harness/schemas.py` | Validate candidate shape, placeholders, hashes, and forbidden content |
| `meta_harness/candidate_store.py` | Create immutable candidate files and an atomic status registry |
| `meta_harness/evaluator.py` | Reuse request preparation, solver interface, parser, writer, and metrics |
| `meta_harness/orchestrator.py` | Run baseline/search, budgets, frontier, early stopping, locking, and resume |
| `meta_harness/finalize.py` | Select and freeze the winner, guard one-time final execution, and export manifests |
| `utils/prompt_registry.py` | Keep `cot` unchanged and register a verified frozen artifact as `meta_cot` |

`scripts/prepare_meta_harness_data.py`, `scripts/run_meta_harness.py`,
`scripts/finalize_meta_harness.py`, and
`scripts/run_meta_cot_transfer.py` are the command-line entry points. Importing
them does not create clients, launch subprocesses, or make requests.

## Installation and environment

Use the repository environment:

```bash
python -m pip install -r requirements.txt
python -m compileall -q .
pytest -q
```

Offline preparation, dry-run, freezing, artifact inspection, and tests need no
credentials. Create the ignored local environment file with:

```bash
cp .env.example .env
```

Fill `API_URL` with the compatible endpoint and `API_KEY` with its credential.
Live CLI commands load this file without overriding values already present in
the shell. Offline and dry-run commands do not load it. Do not place credential
values in JSON configuration, shell history, source files, candidate text, or
result metadata. `API_TIMEOUT_SECONDS` and `API_MAX_RETRIES` are optional and
retain their existing defaults when omitted.

The proposer subprocess receives a minimal environment with `API_URL` and
`API_KEY` removed. It uses the local Codex CLI authentication state, not solver
credentials, and explicitly selects `gpt-5.6-terra` with `medium` reasoning.

The example search configuration is
`configs/meta_harness/sciver_gemma_codex.example.json`. The remote
OpenAI-compatible search model is fixed to `gemma-4-26B-A4B-it`.
The Codex proposer is fixed to `gpt-5.6-terra` with `medium` reasoning.
`generation.temperature` and
`generation.max_tokens` must remain `null`, matching the existing request
interface. Changing the seed, split, model, evaluation procedure, or early
stopping configuration on resume is rejected.

## Dataset preparation and split rules

Run preparation before search. This is the only pre-finalization step that
reads the complete selected SciVer corpus:

```bash
python scripts/prepare_meta_harness_data.py \
  --config configs/meta_harness/sciver_gemma_codex.example.json \
  --dataset-path /absolute/path/to/SciVer/testset.json \
  --split-manifest workspace/meta_harness/data/sciver_split.json \
  --validation-output workspace/meta_harness/data/sciver_validation.json
```

Add `--evidence-dir /absolute/path/to/evidence` only when the selected local
schema requires it.

Preparation loads records with the production adapter and groups claims by:

1. a verified `paper_id`, when present; otherwise
2. the full SHA-256 of the referenced local paper JSON bytes.

It never falls back to claim identity. Missing or unreadable paper data is an
error. The default deterministic group allocation uses seed `42` and target
ratios 20% search, 20% validation, and 60% final test. Whole-paper grouping can
make achieved sample ratios differ from the targets. The manifest verifies
that sample IDs and paper groups are pairwise disjoint.

The preparation command atomically creates:

- an immutable full split manifest; and
- a normalized file containing exactly validation records.

Search and search dry-run reject a dataset file containing any search or
final-test sample. Finalization without confirmation reads only the split
manifest and run artifacts. Final-test data is loaded only when both
`--confirm-final-test` and `--live-api` are present.

## Verified commands

The command shapes below are covered by offline parser, fake-subprocess, and
fake-solver tests. Live commands were intentionally not executed during
implementation.

### Offline dry-run

```bash
python scripts/run_meta_harness.py \
  --config configs/meta_harness/sciver_gemma_codex.example.json \
  --split-manifest workspace/meta_harness/data/sciver_split.json \
  --dataset-path workspace/meta_harness/data/sciver_validation.json \
  --run-id sciver-gemma-meta-dry-run \
  --dry-run \
  --max-iterations 2 \
  --max-candidates 4
```

Dry-run validates configuration, manifest hashes, and exact validation
membership; prints the planned upper bound; creates no run directory; and
calls no proposer, solver, network, or final-test path.

### Smoke search

```bash
python scripts/run_meta_harness.py \
  --config configs/meta_harness/sciver_gemma_codex.example.json \
  --split-manifest workspace/meta_harness/data/sciver_split.json \
  --dataset-path workspace/meta_harness/data/sciver_validation.json \
  --run-id sciver-gemma-meta-smoke-v1 \
  --max-iterations 2 \
  --max-candidates 4 \
  --max-solver-calls 100000 \
  --max-tokens 5000000 \
  --max-wall-time 1800 \
  --max-consecutive-failures 2 \
  --patience 2 \
  --min-delta 0.005 \
  --min-iterations 2 \
  --live-api
```

### Pilot search

```bash
python scripts/run_meta_harness.py \
  --config configs/meta_harness/sciver_gemma_codex.example.json \
  --split-manifest workspace/meta_harness/data/sciver_split.json \
  --dataset-path workspace/meta_harness/data/sciver_validation.json \
  --run-id sciver-gemma-meta-pilot-v1 \
  --max-iterations 5 \
  --max-candidates 10 \
  --max-solver-calls 100000 \
  --max-tokens 20000000 \
  --max-wall-time 7200 \
  --max-consecutive-failures 3 \
  --patience 3 \
  --min-delta 0.005 \
  --min-iterations 5 \
  --live-api
```

### Main search

Review smoke/pilot artifacts and set ceilings before starting the main run:

```bash
python scripts/run_meta_harness.py \
  --config configs/meta_harness/sciver_gemma_codex.example.json \
  --split-manifest workspace/meta_harness/data/sciver_split.json \
  --dataset-path workspace/meta_harness/data/sciver_validation.json \
  --run-id sciver-gemma-meta-main-v1 \
  --max-iterations 15 \
  --max-candidates 30 \
  --max-solver-calls 100000 \
  --max-tokens 100000000 \
  --max-wall-time 86400 \
  --max-consecutive-failures 3 \
  --patience 3 \
  --min-delta 0.005 \
  --min-iterations 5 \
  --live-api
```

The numeric ceilings above are examples with explicit bounds, not cost
estimates. Dry-run reports the solver-call upper bound for the actual
validation size. Lower the ceilings after reviewing that output.

### Resume

Resume with the same configuration and no repeated completed work:

```bash
python scripts/run_meta_harness.py \
  --config configs/meta_harness/sciver_gemma_codex.example.json \
  --split-manifest workspace/meta_harness/data/sciver_split.json \
  --dataset-path workspace/meta_harness/data/sciver_validation.json \
  --resume sciver-gemma-meta-main-v1 \
  --live-api
```

A stopped run may be reopened only by explicitly approving each
non-decreasing resource extension. For example:

```bash
python scripts/run_meta_harness.py \
  --config configs/meta_harness/sciver_gemma_codex.example.json \
  --split-manifest workspace/meta_harness/data/sciver_split.json \
  --dataset-path workspace/meta_harness/data/sciver_validation.json \
  --resume sciver-gemma-meta-main-v1 \
  --max-iterations 15 \
  --max-candidates 30 \
  --safe-resume-change max_iterations \
  --safe-resume-change max_candidates \
  --live-api
```

Reducing a ceiling or changing an immutable setting is rejected.

### Freeze the winner

This command selects by validation Macro-F1, then accuracy, observed tokens,
and candidate ID, writes the immutable artifact, and does not open final-test
data:

```bash
python scripts/finalize_meta_harness.py \
  --run-id sciver-gemma-meta-main-v1 \
  --split-manifest workspace/meta_harness/data/sciver_split.json
```

### Verify `cot` and `meta_cot` independently offline

The original `cot` family needs no artifact:

```bash
python main.py \
  --provider remote \
  --dataset SciVer \
  --dataset-path workspace/meta_harness/data/sciver_validation.json \
  --model gemma-4-26B-A4B-it \
  --prompt cot \
  --method cot \
  --max-num 1 \
  --dry-run
```

A fresh process registers `meta_cot` only from the verified frozen artifact:

```bash
python main.py \
  --provider remote \
  --dataset SciVer \
  --dataset-path workspace/meta_harness/data/sciver_validation.json \
  --model gemma-4-26B-A4B-it \
  --prompt meta_cot \
  --meta-cot-artifact workspace/meta_harness/runs/sciver-gemma-meta-main-v1/finalization/frozen_winner.json \
  --method cot \
  --max-num 1 \
  --dry-run
```

`--method cot` is retained for backward-compatible output naming. The result
field `prompt_variant` distinguishes `cot` from `meta_cot`; the result fields
`method` and `reasoning_method` remain one of the four reasoning methods.

### One-time Gemma final test

Do not run this command until the winner and repository revision have been
reviewed:

```bash
python scripts/finalize_meta_harness.py \
  --run-id sciver-gemma-meta-main-v1 \
  --split-manifest workspace/meta_harness/data/sciver_split.json \
  --dataset-path /absolute/path/to/SciVer/testset.json \
  --confirm-final-test \
  --live-api
```

The unchanged `cot` and exact frozen `meta_cot` Gemma identities each execute
once. Atomic completion receipts make a retry return prior results instead of
dispatching again.

### Cross-model transfer

Transfer is enabled only after the Gemma search-model completion receipt exists:

```bash
python scripts/run_meta_cot_transfer.py \
  --run-id sciver-gemma-meta-main-v1 \
  --split-manifest workspace/meta_harness/data/sciver_split.json \
  --dataset-path /absolute/path/to/SciVer/testset.json \
  --confirm-final-test \
  --live-api
```

The command evaluates unchanged `cot` and the same frozen `meta_cot` bytes once
on `Qwen2.5-VL-7B-Instruct`, `gemma-4-31B-it`, and `gemma-3-27b-it`.
Transfer scores cannot update selection or trigger new proposals.

## Ranking, budgets, and early stopping

Only candidates with parse coverage `1.0` and zero unresolved API failures are
rankable. The deterministic Pareto frontier maximizes validation Macro-F1 and
minimizes solver calls, observed tokens, and latency. Exact objective ties use
ascending `candidate_id`. Final winner selection uses the same ordered
criteria over every rankable candidate, not only the latest iteration:
Macro-F1 descending, accuracy descending, observed tokens ascending, then
candidate ID ascending.

Available hard-stop settings are:

| CLI flag | Stored limit |
| --- | --- |
| `--max-iterations` | Completed/failed iteration ceiling |
| `--max-candidates` | Proposed candidate ceiling |
| `--max-solver-calls` | Semantic solver-call ceiling |
| `--max-tokens` | Observed response-usage token ceiling |
| `--max-wall-time` | Accumulated run wall time in seconds |
| `--max-consecutive-failures` | Consecutive isolated failure ceiling |

Token usage is recorded when the remote response supplies a valid usage
object. Because usage is known only after a response, token limits stop new
candidate evaluations at transition boundaries and may include the last
completed candidate. Keep solver-call and wall-time limits enabled as
independent safeguards.

Early stopping compares the global-best validation Macro-F1 before and after a
completed iteration:

- `--min-delta` is the minimum qualifying improvement;
- `--patience` is the number of consecutive non-improving completed
  iterations; and
- `--min-iterations` delays early stopping.

Failed or partially failed iterations do not increment the non-improvement
counter. One candidate failure is recorded and isolated; sibling candidates
continue unless a hard failure limit is reached.

## Output layout

```text
workspace/meta_harness/
├── data/
│   ├── sciver_split.json
│   └── sciver_validation.json
└── runs/<RUN_ID>/
    ├── .run.lock
    ├── run_state.json
    ├── candidate_registry.json
    ├── candidates/<CANDIDATE_ID>/candidate.json
    ├── proposer/iteration_####/attempt_#####.json
    ├── iterations/iteration_####/proposal.json
    ├── evaluations/<CANDIDATE_ID>/
    │   ├── validation.results.jsonl
    │   └── validation.metrics.json
    └── finalization/
        ├── frozen_winner.json
        ├── results_manifest.json
        └── executions/<MODEL>/
            ├── manifest.json
            ├── results.jsonl
            ├── metrics.json
            ├── results.csv
            ├── completion.json
            └── cot/
                ├── manifest.json
                ├── results.jsonl
                ├── metrics.json
                ├── results.csv
                └── completion.json
```

`run_state.json` includes the transition number, current iteration, immutable
configuration hash, consumed and configured budgets, candidate statuses,
scores, frontier, failures, early-stopping state, and sanitized proposer
metadata.

Candidate files contain ID, parent, search axis, hypothesis, the exact four
templates, expected trade-off, and prompt-source SHA-256. They are canonical,
create-once artifacts.

Evaluation JSONL records include:

- run, sample, dataset, model, prompt variant, candidate, and reasoning-method
  identity;
- local gold label, parsed prediction, parse and request status;
- sanitized raw response/error fields;
- latency, available usage, timestamp, and attempt count.

Metrics JSON contains prompt/candidate/config/split hashes, evaluator and
parser versions, sample IDs, Accuracy, per-class precision/recall/F1,
Macro-F1, coverage, confusion matrix, failure counts, and rankability.

The frozen winner contains the four templates, candidate and prompt hashes,
validation selection score, search solver configuration, split hashes, code
revision, and run ID. Completion receipts and manifests hash every JSON,
JSONL, and CSV result artifact.

## Safety and isolation

- Search accepts validation-only data and always requests split
  `validation`.
- The proposer receives parent prompts, aggregate validation scores, aggregate
  resource metrics, and sanitized failure counts only.
- Final-test IDs, records, labels, predictions, traces, and paths are never in
  proposer input.
- Gold-only fields are removed before request preparation.
- Image bytes are serialized only in the transient solver request; raw base64
  is never written to candidates, state, diagnostics, results, or manifests.
- `API_KEY`, `API_URL`, authorization values, endpoint strings, and long
  base64-like text are redacted from persisted failures.
- The local proposer uses an argument list with `shell=False`, an isolated
  temporary working directory, read-only sandboxing, a schema, timeout, and
  output-size limit.
- Every live solver path requires `--live-api`; final-test and transfer paths
  additionally require `--confirm-final-test`.
- Tests remove credentials, force model-library offline modes, and deny HTTP
  and socket connections suite-wide.
- No Meta-Harness path loads model weights.

## Reproducibility checklist

Before a main search:

- Confirm the branch and review a clean, intentional diff.
- Run `python -m compileall -q .`, `pytest -q`, and `git diff --check`.
- Preserve the baseline prompt fingerprint and pass baseline-equivalence
  tests.
- Record the configuration file, split hash, dataset hash, validation input
  hash, and run ID.
- Confirm validation input contains no search or final-test records.
- Review dry-run workload and choose fixed ceilings.
- Confirm local proposer authentication without exposing solver credentials.
- Keep `temperature` and `max_tokens` null.

Before finalization:

- Confirm the run is stopped and has a rankable validation candidate.
- Review candidate hashes, frontier, failure records, and budget ledger.
- Ensure the repository HEAD identifies the reviewed code. The frozen
  revision records HEAD, not uncommitted working-tree content.
- Freeze without `--confirm-final-test` first and archive
  `frozen_winner.json`.
- Verify `cot` and `meta_cot` dry-runs independently.
- Only then authorize the one-time Gemma final test.

Before transfer:

- Verify the Gemma search-model `completion.json` and all artifact hashes.
- Confirm every model manifest has the same prompt and split hashes.
- Do not edit the frozen artifact or prompt text.
- Treat transfer metrics as evaluation output, never search feedback.

## Troubleshooting

`dataset-path must contain exactly the fixed validation split`

: Run `prepare_meta_harness_data.py` and pass its
  `--validation-output`, not the full corpus, to search.

`run state already exists`

: Use `--resume RUN_ID`; do not reuse `--run-id`.

`resume configuration changed immutable fields`

: Restore the original configuration and split. A changed seed, model, sample
  membership, early-stopping policy, or evaluation procedure requires a new
  run ID.

`resource limits changed without explicit safe marking`

: Add one `--safe-resume-change` per increased limit. Decreases are rejected.

`another process is already writing this run`

: Let the active writer finish. Do not remove the lock while a process may
  still own it; the lock file itself is harmless after process exit.

`run has no rankable validation candidate`

: Inspect coverage and failure counts. Do not lower eligibility or use
  final-test results to repair selection.

`--prompt meta_cot requires --meta-cot-artifact`

: Pass the frozen winner from the intended run. A fresh process never guesses
  or silently selects a winner.

`the original-model final test must complete before transfer`

: Complete and verify the guarded Gemma execution first.

`completion artifact hash mismatch`

: Stop. Preserve the files for audit and do not rerun or overwrite the
  one-time result.

## Current limitations

- V1 search is SciVer-only and evaluates every valid candidate on the fixed
  validation split; it does not implement a separate search-screening stage.
- Candidate count is fixed at two per iteration.
- Generation controls remain omitted because the existing request interface
  does not send them.
- Token accounting depends on response usage metadata and is enforced between
  durable candidate transitions.
- Cost budgets and proposer-call budgets are not implemented.
- The frozen `meta_cot` family is registered from an explicit artifact path;
  it is not copied into source control automatically.
- Finalization evaluates only the frozen winner, not a new `cot` baseline.
- Final-test and transfer commands are live-only and were not executed during
  implementation or tests.
