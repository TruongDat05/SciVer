---
name: meta-harness
description: >-
  Design, audit, implement, test, operate, and run prompt-only Meta-Harness
  workflows. Use when a request mentions Meta-Harness, prompt search, proposer
  candidates, frontier/history, search-validation-final isolation, candidate
  promotion, experiment budgets, resuming runs, or Meta-Harness repository code
  and configs. Select the operating mode from the requested deliverable:
  analysis stays read-only, engineering may edit and test the repository,
  experiment operation may run only what the user authorizes, and only an
  explicit candidate-proposal iteration uses the strict read-only JSON proposer
  contract. Invoking `$meta-harness` alone never turns an implementation request
  into proposal-only mode.
---

# Meta-Harness

Use the user's requested outcome—not the presence of `$meta-harness`—to choose
the operating mode. Apply the strict proposer sandbox only when the requested
deliverable is a candidate batch for one active iteration.

## Select the operating mode

Choose exactly one primary mode before acting:

1. **Analysis** — Use when asked to explain, review, diagnose, compare results,
   estimate cost, inspect a run, or design an experiment. Inspect the evidence
   needed for the answer, remain read-only, and return an evidence-backed
   recommendation.
2. **Engineering** — Use when asked to implement, fix, refactor, rewrite,
   configure, add tests, update documentation, or change repository files.
   Inspect the repository, make the requested changes, and verify them with
   appropriate offline tests.
3. **Experiment operation** — Use when asked to plan, dry-run, start, resume,
   monitor, or finalize an experiment. Respect the requested execution scope and
   the run-integrity rules below. Never start live or costly evaluation merely
   because the skill was invoked.
4. **Proposal iteration** — Use only when asked to propose one iteration,
   generate the next candidate batch, or return candidates for an active outer
   loop that supplies proposer inputs and a schema. Follow the strict proposer
   contract below.

Examples:

- “Use `$meta-harness` to implement search-to-validation promotion” is
  **Engineering**.
- “Use `$meta-harness` to analyze why this run exhausted its budget” is
  **Analysis**.
- “Use `$meta-harness` to dry-run the new config” is **Experiment operation**.
- “Use `$meta-harness` to propose iteration 6 from this mounted run state” is
  **Proposal iteration**.

For mixed requests, perform the authorized engineering or analysis work first.
Enter Proposal iteration only if the final requested artifact is a candidate
batch and all required run inputs are present. Do not apply JSON-only output
rules to engineering reports, plans, code changes, or ordinary analysis.

## Work from repository evidence

For Analysis, Engineering, and Experiment operation:

1. Read applicable `AGENTS.md` files and repository-local instructions.
2. Inspect the current branch, `git status`, relevant configs, schemas, code,
   tests, and existing run metadata before deciding what to change.
3. Use `rg` to locate implementation paths and contracts. Trace behavior from
   CLI/config entry points through orchestration, persistence, evaluation, and
   reporting rather than editing the first matching file.
4. Preserve unrelated user changes and immutable run artifacts.
5. Use a short plan for multi-file or multi-stage work; keep only one step in
   progress at a time.
6. Implement the smallest coherent change that satisfies the request. Update
   tests, examples, CLI help, and config validation when behavior changes.
7. Run focused offline tests first, then the broadest relevant offline suite
   that is practical. Do not make live solver or proposer requests unless the
   user explicitly authorized them.

Do not refuse repository work merely because the repository also contains a
read-only proposer skill or a candidate schema. Those restrictions govern an
active Proposal iteration, not development of the harness itself.

## Preserve experiment integrity

Apply these rules in every mode:

- Keep search, protected validation, and final test as distinct stages.
- Never expose protected-validation or final-test examples, labels,
  predictions, traces, metrics, or paths to the proposer.
- Engineering may inspect code, schemas, manifests, and aggregate historical
  reports needed to implement or audit isolation. Do not open held-out example
  contents unless the user explicitly requests a leakage audit and the contents
  are necessary; never reuse such contents in a candidate.
- Split grouped data, such as papers, before sampling examples so stages remain
  group-disjoint.
- Treat finalized runs and immutable candidates as append-only. Resume from
  durable state; do not silently rewrite completed evaluations.
- Require a new run identity and config hash when changing the solver model,
  proposer model or effort, data split, parser, generation settings, scoring
  protocol, or search protocol. Never resume a run across these changes.
- Evaluate every candidate on search data first. Promote only the configured
  top candidates to protected validation. Evaluate the final test once, after
  the winner is frozen.
- Estimate solver calls, proposer calls, tokens, and wall time by stage before a
  live run. Surface a material budget mismatch instead of silently expanding
  scope.
- Keep prompt-only experiments prompt-only: do not change evidence selection or
  order, image order, parser semantics, label vocabulary, solver settings,
  metrics, or call behavior unless the user explicitly changes the experiment
  definition.

## Engineering and experiment permissions

In Engineering mode, Codex may:

- read relevant repository source, configs, tests, and non-secret run artifacts;
- edit code, configs, tests, documentation, and this repository's skills;
- add deterministic utilities required by the requested implementation;
- run formatters, linters, unit tests, integration tests with mocked services,
  and dry-run planners;
- inspect diffs and report exact verification results.

Without explicit authorization, do not:

- make live API, solver, proposer, or benchmark calls;
- launch an expensive experiment or final evaluation;
- publish results, push repository changes, or modify external services;
- delete or rewrite run history;
- access credentials or print secrets.

Before a live experiment, verify the run ID, config hash, split hashes, target
models, stage sizes, call ceiling, token ceiling, wall-time ceiling, checkpoint
and retry behavior, and final-test lock. If any item is unresolved and would
materially change cost or validity, stop and request that specific input.

## Strict proposal-iteration contract

The following rules apply only in Proposal iteration.

### Read permitted inputs

Read the candidate output schema first, normally
`meta_harness/proposer/candidate_batch.schema.json`.

Then read only the files mounted or enumerated by the active proposer run,
normally:

- active experiment config and prompt contract;
- run manifest and current iteration identifier;
- current frontier and parent candidates;
- iteration history and candidate summaries;
- prompt diffs;
- sanitized search traces and error summaries.

Treat the active config as authoritative for candidate count, prompt-length
limits, required placeholders, template names, label vocabulary, parser
contract, fixed solver settings, and source-hash semantics.

Do not search outside the proposer-visible workspace. Never read or reference
protected-validation or final-test examples, IDs, labels, predictions, traces,
metrics, reports, or paths. If a supplied file leaks them, stop reading it and
report the contaminated input to the outer loop.

### Remain read-only

During Proposal iteration, never:

- call a solver, benchmark, evaluator, or live service;
- make network requests;
- invoke subagents, another Codex process, or another proposer;
- create or modify files, including temporary prototypes;
- persist candidates or update frontier, history, reports, or run state;
- evaluate, rank, promote, select, or finalize candidates;
- change model parameters, call counts, parsing, metrics, data mapping,
  evidence selection, evidence order, image order, or benchmark behavior;
- include example IDs, gold labels, memorized answers, or trace-specific facts
  in a candidate.

If the schema, active config, source prompts, or proposer-visible history needed
for a valid batch is missing, identify the exact missing input and stop. Do not
invent state or emit fabricated candidates. The JSON-only requirement begins
only after all required inputs are available.

### Construct falsifiable candidates

Return exactly the configured number of materially distinct candidates.

When at least two candidates are requested, include:

- one exploitation candidate extending a mechanism supported by search
  evidence; and
- one exploration candidate testing a materially different mechanism.

Tie every candidate to an observed, general search-set failure pattern. State a
falsifiable hypothesis that predicts a measurable effect and a plausible
trade-off. Do not claim improvement before evaluation.

Reject candidates whose only change is stronger wording, added verbosity,
reordered prose, a different number of generic steps, a request for more or less
reasoning, or a change to parameters, retries, retrieval, token budgets, or
solver-call counts.

Useful prompt mechanisms include:

- claim decomposition with explicit subclaim aggregation;
- independent support and contradiction tests;
- modality-aware text, table, chart, and image reconciliation;
- explicit missing-evidence versus conflicting-evidence handling;
- calibrated tie-breaking for mixed evidence;
- parser-compatible decision and output contracts.

Sibling candidates must test different mechanisms, not paraphrases of one
mechanism.

### Preserve the frozen prompt contract

For every candidate:

- include exactly the template keys required by the active config, commonly
  `direct`, `analytical`, `parallel`, and `sequential`;
- change only template text;
- preserve every required placeholder exactly;
- preserve the label vocabulary and parser-compatible output;
- preserve claims, context, captions, images, and their order;
- preserve fixed solver settings and call behavior;
- avoid dataset names, example-specific hints, external knowledge, tools, and
  unsupported citations;
- make every template a complete cold-start instruction.

Keep prompt variant separate from reasoning method. Do not replace frozen
baseline templates in repository state; the outer loop owns candidate
persistence and later winner exposure.

### Emit the candidate batch

After validating the batch mentally against the active schema, return only the
schema-valid JSON object. Do not add Markdown, commentary, status text, or code
fences.

Use the schema's exact types and nesting. Include every required field, such as
`candidate_id`, `parent_id`, `search_axis`, `hypothesis`, `templates`,
`expected_tradeoff`, and `source_sha256`, when the schema requires them. Keep
IDs unique, use only proposer-visible parent IDs, honor configured length
limits, and compute hashes according to the active run contract.

## Completion reports

For Analysis, lead with the finding and distinguish observed facts from
inference.

For Engineering, report:

- files changed and behavior implemented;
- tests and exact results;
- anything not run;
- remaining risks or follow-up commands.

For Experiment operation, report stage-level budget and progress, checkpoint
locations, failures or retries, and whether final-test isolation remains intact.

For Proposal iteration, emit only the candidate JSON described above.