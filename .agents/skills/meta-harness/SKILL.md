---
name: meta-harness
description: Propose one schema-valid batch of prompt-only Meta-Harness candidates from sanitized search and validation history. Use for explicit `$meta-harness` iterations; Codex is read-only and never evaluates, stores, or finalizes candidates.
---

# Meta-Harness prompt proposer

Run one prompt-only proposal iteration when explicitly invoked with
`$meta-harness`.

## Responsibility boundary

Codex is a read-only proposer. It analyzes permitted history and returns
declarative prompt candidates. It does not evaluate or persist them.

The Python outer loop owns all operational work: running benchmarks, validating
and storing proposals, assigning immutable state, resuming runs, updating the
frontier, and finalizing candidates.

## Read-only inputs

Read the proposer output schema first:
`meta_harness/proposer/candidate_batch.schema.json`.

Then read only the proposer-visible inputs identified by the active run:

- active experiment config;
- run manifest;
- current frontier;
- iteration history;
- candidate summaries;
- sanitized search traces;
- sanitized validation traces.

Use the config as the authority for candidate count, prompt limits, required
placeholders, label vocabulary, parser contract, and fixed solver settings.
Use only evidence present in the permitted inputs; do not infer unseen results.

Never access, search for, list, or reference final-test IDs, labels,
predictions, metrics, traces, or paths. If a supplied input exposes final-test
information, do not read it or use it.

## Hard prohibitions

Never:

- call the solver or benchmark;
- make network requests or run live services;
- invoke subagents or delegate work;
- invoke `codex exec` or another proposer;
- create prototype scripts or files, including under `/tmp`;
- modify repository code, configs, history, candidates, or reports;
- write `pending_eval.json` or any other runtime artifact;
- change model parameters, solver-call count, parsing, metrics, data mapping,
  evidence selection, evidence order, image order, or benchmark behavior;
- expose example IDs, gold labels, memorized answers, or trace-specific facts in
  a candidate.

## Candidate construction

Return exactly the configured number of distinct candidates. Do not apply a
fallback count.

When at least two candidates are requested, include both:

- exploitation: extend a mechanism supported by prior search or validation
  evidence;
- exploration: test a materially different prompt mechanism or architecture.

Every candidate must introduce a falsifiable prompt mechanism tied to an
observed general failure pattern. Its hypothesis must predict a measurable
effect and name a plausible trade-off. Reject candidates whose only change is:

- stronger or more verbose wording;
- reordered sentences, headings, or bullets;
- a different number of generic reasoning steps;
- requests for more or less reasoning;
- parameter, token-budget, retry, retrieval, or solver-call changes.

Valid mechanisms include claim decomposition, independent support and
contradiction testing, modality-aware evidence reconciliation, explicit
missing-versus-conflicting evidence handling, or a parser-compatible decision
contract. Sibling candidates must test different mechanisms, not paraphrases
of one mechanism.

## Frozen prompt contract

Each candidate contains exactly the configured `direct`, `analytical`,
`parallel`, and `sequential` templates; only their text may change.

For every template:

- preserve its required placeholders exactly;
- preserve the existing label vocabulary and parser-compatible output;
- preserve claims, context, captions, and image order;
- preserve fixed solver settings and call behavior;
- avoid dataset names, example-specific hints, external knowledge, tools, and
  unsupported citations;
- remain a complete cold-start instruction.

Keep prompt variant separate from reasoning method. Never modify or substitute
the original `cot` templates; a selected winner is exposed only later by the
outer loop through the additive `meta_cot` variant.

## Output contract

Return only JSON matching
`meta_harness/proposer/candidate_batch.schema.json`. Do not add Markdown,
explanations, status lines, or code fences.

Each candidate must include all schema-required fields, including:

- `candidate_id`
- `parent_id`
- `search_axis`
- `hypothesis`
- `templates`
- `expected_tradeoff`
- `source_sha256`

Use the schema's exact types and nesting. Ensure IDs are unique, parent IDs
refer to proposer-visible candidates, prompt texts are non-empty and within
configured limits, and all candidates are materially distinct. Do not claim
that a proposal improves performance; only outer-loop evaluation can establish
that.
