"""Budget-efficient search, protected-validation promotion, and durable resume."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
from typing import Any

from meta_harness.config import MetaHarnessConfig
from meta_harness.evaluator import EVALUATOR_VERSION, evaluate_candidate
from meta_harness.experience_store import SearchExperienceStore
from meta_harness.hard_search import verify_hard_search_manifest
from meta_harness.orchestrator import (
    BASELINE_CANDIDATE_ID,
    FinalizedRunError,
    FrontierEntry,
    OrchestratorError,
    ResumeConfigurationError,
    _RunCandidateStore,
    _metadata_copy,
    _proposal_parts,
    _safe_error,
    _score_from_report,
    frontier_rank_key,
    run_lock,
)
from meta_harness.schemas import CandidateBatch, canonical_json
from meta_harness.split_manager import verify_split_manifest
from utils.answer_parser import PARSER_VERSION


STAGED_RUN_STATE_SCHEMA_VERSION = 2
STAGED_ORCHESTRATOR_VERSION = "meta_harness_orchestrator_v2"
STAGED_EVALUATION_PROCEDURE = "search_smoke_promote_validation_v1"
_STATE_FILE = "run_state.json"


class StageRetryRequired(OrchestratorError):
    """Raised after checkpointing unresolved API failures for targeted resume."""


class StagedMetaHarnessOrchestrator:
    """Run prompt search without evaluating every candidate on validation."""

    def __init__(
        self,
        *,
        repository_root: str | Path,
        run_id: str,
        config: MetaHarnessConfig,
        split_manifest: Mapping[str, Any],
        hard_search_manifest: Mapping[str, Any],
        search_samples: Sequence[Any],
        validation_samples: Sequence[Any],
        solver: Any,
        proposer: Any,
        evaluator: Any = evaluate_candidate,
        clock=time.monotonic,
    ) -> None:
        verify_split_manifest(split_manifest)
        verify_hard_search_manifest(
            hard_search_manifest,
            split_manifest=split_manifest,
        )
        if split_manifest["config_sha256"] != config.sha256():
            raise ValueError(
                "split manifest configuration does not match this run; "
                "create a new split and run ID"
            )
        if not config.search_protocol_explicit:
            raise ValueError(
                "staged runs require an explicit search_protocol in config"
            )
        if config.generation_request_options():
            raise ValueError(
                "staged prompt search preserves omitted generation settings"
            )
        self.repository_root = Path(repository_root)
        self.run_id = run_id
        self.config = config
        self.protocol = config.search_protocol
        self.split_manifest = split_manifest
        self.hard_search_manifest = hard_search_manifest
        self.search_ids = tuple(
            item["sample_id"] for item in hard_search_manifest["items"]
        )
        self.validation_ids = tuple(
            split_manifest["splits"]["validation"]["sample_ids"]
        )
        self.search_samples = tuple(search_samples)
        self.validation_samples = tuple(validation_samples)
        _validate_samples(self.search_samples, self.search_ids, "search")
        _validate_samples(
            self.validation_samples,
            self.validation_ids,
            "protected validation",
        )
        self.solver = solver
        self.proposer = proposer
        self.evaluator = evaluator
        self.clock = clock
        self.candidate_store = _RunCandidateStore(
            self.repository_root,
            self.run_id,
        )
        self.run_directory = self.candidate_store.run_directory
        self.state_path = self.run_directory / _STATE_FILE
        self.lock_path = self.run_directory / ".run.lock"
        self.experience_store = SearchExperienceStore(
            self.repository_root,
            self.run_id,
            self.candidate_store,
        )
        self._state: dict[str, Any] = {}

    def planned_workload(self) -> dict[str, Any]:
        iterations = self.protocol.target_iterations
        candidates = iterations * self.protocol.candidates_per_iteration
        smoke_calls = candidates * self.protocol.smoke_examples
        search_calls = (
            len(self.search_ids)
            + candidates
            * (len(self.search_ids) - self.protocol.smoke_examples)
        )
        validation_calls = (
            self.protocol.promotion_top_k * len(self.validation_ids)
        )
        final_calls = len(
            self.split_manifest["splits"]["final_test"]["sample_ids"]
        )
        per_call = self.protocol.estimated_tokens_per_solver_call
        stages = {
            "search": {
                "baseline_calls": len(self.search_ids),
                "smoke_calls": smoke_calls,
                "full_search_remaining_calls": search_calls
                - len(self.search_ids),
                "solver_calls": smoke_calls + search_calls,
                "estimated_tokens": (smoke_calls + search_calls) * per_call,
            },
            "protected_validation": {
                "promoted_candidates": self.protocol.promotion_top_k,
                "solver_calls": validation_calls,
                "estimated_tokens": validation_calls * per_call,
            },
            "final_test": {
                "frozen_winners": 1,
                "solver_calls": final_calls,
                "estimated_tokens": final_calls * per_call,
                "included_in_search_execution": False,
            },
        }
        return {
            "run_id": self.run_id,
            "orchestrator_version": STAGED_ORCHESTRATOR_VERSION,
            "evaluation_procedure": STAGED_EVALUATION_PROCEDURE,
            "model": self.config.model,
            "proposer_model": self.config.proposer_model,
            "proposer_reasoning_effort": (
                self.config.proposer_reasoning_effort
            ),
            "config_sha256": self.config.sha256(),
            "split_sha256": self.split_manifest["split_sha256"],
            "hard_search_sha256": self.hard_search_manifest[
                "hard_search_sha256"
            ],
            "planned_iterations": iterations,
            "planned_candidates": candidates,
            "planned_proposer_calls": iterations,
            "search_sample_count": len(self.search_ids),
            "validation_sample_count": len(self.validation_ids),
            "stages": stages,
            "total_solver_calls_before_final": (
                stages["search"]["solver_calls"] + validation_calls
            ),
            "total_estimated_tokens_before_final": (
                stages["search"]["estimated_tokens"]
                + stages["protected_validation"]["estimated_tokens"]
            ),
        }

    def run(self, *, resume: bool = False) -> dict[str, Any]:
        with run_lock(self.lock_path):
            if (self.run_directory / "finalization" / "frozen_winner.json").exists():
                raise FinalizedRunError(
                    "finalized runs are immutable; use a new run ID"
                )
            if resume:
                self._state = _load_state(self.state_path)
                self._validate_resume()
            else:
                if self.state_path.exists():
                    raise OrchestratorError(
                        "run state already exists; pass --resume or use a new run ID"
                    )
                self._state = self._initial_state()
                self._persist("initialized")
            if self._state["status"] == "completed":
                return _copy(self._state)
            try:
                self._ensure_baseline()
                self._search()
                if self._state["status"] == "search_complete":
                    self._promote()
            except StageRetryRequired:
                self._state["status"] = "retry_required"
                self._persist("targeted_retry_required")
            return _copy(self._state)

    def _search(self) -> None:
        while self._state["next_iteration"] <= self.protocol.target_iterations:
            iteration = self._state["next_iteration"]
            iteration_key = str(iteration)
            iteration_state = self._state["iterations"].get(iteration_key)
            if iteration_state is None:
                iteration_state = {
                    "iteration": iteration,
                    "status": "proposing",
                    "candidate_ids": [],
                    "proposer_metadata": None,
                }
                self._state["iterations"][iteration_key] = iteration_state
                self._persist("iteration_started")
            if not iteration_state["candidate_ids"]:
                self._propose(iteration_state)
            for candidate_id in iteration_state["candidate_ids"]:
                candidate = self._state["candidates"][candidate_id]
                if candidate["stages"]["search"]["status"] == "completed":
                    continue
                self._evaluate_search_candidate(candidate_id)
            iteration_state["status"] = "completed"
            self._state["next_iteration"] = iteration + 1
            self._persist("iteration_completed")
            if self._performance_stop_allowed():
                self._state["search_stop_reason"] = "performance_patience"
                break
        self._state["status"] = "search_complete"
        self._state["search_stop_reason"] = (
            self._state["search_stop_reason"] or "target_iterations"
        )
        self._persist("search_completed")

    def _ensure_baseline(self) -> None:
        if BASELINE_CANDIDATE_ID not in self._state["candidates"]:
            baseline = self.candidate_store.load(BASELINE_CANDIDATE_ID)
            self._state["candidates"][BASELINE_CANDIDATE_ID] = _candidate_state(
                baseline.candidate_id,
                baseline.sha256(),
                baseline.source_sha256,
                parent_id=BASELINE_CANDIDATE_ID,
                iteration=0,
                role="baseline",
            )
            self._persist("baseline_registered")
        baseline_state = self._state["candidates"][BASELINE_CANDIDATE_ID]
        if baseline_state["stages"]["search"]["status"] != "completed":
            self._evaluate_stage(
                BASELINE_CANDIDATE_ID,
                stage="search",
                split_name="search",
                sample_ids=self.search_ids,
                samples=self.search_samples,
            )
            if not baseline_state["search_score"]["eligible"]:
                raise OrchestratorError(
                    "baseline search evaluation is incomplete or unrankable"
                )
            self.experience_store.persist_candidate(
                candidate_id=BASELINE_CANDIDATE_ID,
                samples=self.search_samples,
                results_path=self._paths(
                    BASELINE_CANDIDATE_ID, "search"
                )[0],
                parent_id=BASELINE_CANDIDATE_ID,
            )

    def _propose(self, iteration_state: dict[str, Any]) -> None:
        iteration = iteration_state["iteration"]
        checkpoint = self._proposal_path(iteration)
        if checkpoint.exists():
            payload = json.loads(checkpoint.read_text(encoding="utf-8"))
            batch = CandidateBatch.from_mapping(
                payload["batch"],
                candidate_count=self.protocol.candidates_per_iteration,
                existing_parent_ids=self._state["candidates"],
            )
            metadata = payload["metadata"]
        else:
            result = self.proposer.propose(
                self.candidate_store,
                iteration=iteration,
                parent_candidate_ids=self._parents(),
                validation_scores=self._search_scores_for_parents(),
                aggregate_metrics=self._aggregate_search_metrics(),
                failure_summaries={},
                search_feedback=None,
            )
            batch, metadata = _proposal_parts(result)
            if (
                batch.iteration != iteration
                or len(batch.candidates)
                != self.protocol.candidates_per_iteration
            ):
                raise OrchestratorError(
                    "proposer batch violates the immutable search protocol"
                )
            _atomic_create_json(
                checkpoint,
                {"batch": batch.as_dict(), "metadata": _metadata_copy(metadata)},
            )
        candidate_ids = []
        for candidate in batch.candidates:
            stored = self.candidate_store.create(candidate, status="validated")
            self._state["candidates"].setdefault(
                stored.candidate_id,
                _candidate_state(
                    stored.candidate_id,
                    stored.sha256(),
                    stored.source_sha256,
                    parent_id=stored.parent_id,
                    iteration=iteration,
                    role="candidate",
                ),
            )
            candidate_ids.append(stored.candidate_id)
        iteration_state["candidate_ids"] = candidate_ids
        iteration_state["proposer_metadata"] = _metadata_copy(metadata)
        iteration_state["status"] = "proposed"
        self._persist("proposal_completed")

    def _evaluate_search_candidate(self, candidate_id: str) -> None:
        state = self._state["candidates"][candidate_id]
        smoke_ids = self.search_ids[: self.protocol.smoke_examples]
        if state["stages"]["smoke"]["status"] != "completed":
            self._evaluate_stage(
                candidate_id,
                stage="smoke",
                split_name="search",
                sample_ids=smoke_ids,
                samples=self.search_samples,
            )
        if not state["stages"]["smoke"]["score"]["eligible"]:
            state["status"] = "failed"
            state["stages"]["search"]["status"] = "skipped"
            self.experience_store.persist_candidate(
                candidate_id=candidate_id,
                samples=self.search_samples,
                results_path=self._paths(candidate_id, "search")[0],
                parent_id=state["parent_id"],
            )
            self._persist("smoke_rejected")
            return
        self._evaluate_stage(
            candidate_id,
            stage="search",
            split_name="search",
            sample_ids=self.search_ids,
            samples=self.search_samples,
        )
        state["status"] = "search_evaluated"
        self.experience_store.persist_candidate(
            candidate_id=candidate_id,
            samples=self.search_samples,
            results_path=self._paths(candidate_id, "search")[0],
            parent_id=state["parent_id"],
        )
        self._persist("search_candidate_completed")

    def _promote(self) -> None:
        eligible = [
            candidate
            for candidate in self._state["candidates"].values()
            if candidate["role"] == "candidate"
            and candidate.get("search_score", {}).get("eligible")
        ]
        eligible.sort(
            key=lambda candidate: frontier_rank_key(
                _entry(candidate["candidate_id"], candidate["search_score"])
            )
        )
        promoted = eligible[: self.protocol.promotion_top_k]
        if len(promoted) < self.protocol.promotion_top_k:
            raise OrchestratorError(
                "fewer rankable search candidates than promotion_top_k"
            )
        self._state["promotion"] = {
            "top_k": self.protocol.promotion_top_k,
            "candidate_ids": [
                candidate["candidate_id"] for candidate in promoted
            ],
            "status": "evaluating",
        }
        self._state["status"] = "protected_validation"
        self._persist("promotion_selected")
        for candidate in promoted:
            candidate_id = candidate["candidate_id"]
            if candidate["stages"]["protected_validation"]["status"] == "completed":
                continue
            self._evaluate_stage(
                candidate_id,
                stage="protected_validation",
                split_name="validation",
                sample_ids=self.validation_ids,
                samples=self.validation_samples,
            )
            candidate["score"] = candidate["validation_score"]
            candidate["status"] = "evaluated"
            self.candidate_store.update_status(candidate_id, "evaluated")
            self._persist("protected_validation_candidate_completed")
        ranked = sorted(
            promoted,
            key=lambda candidate: (
                -candidate["validation_score"]["macro_f1"],
                -candidate["validation_score"]["accuracy"],
                candidate["validation_score"]["tokens"],
                candidate["candidate_id"],
            ),
        )
        self._state["best_candidate_id"] = ranked[0]["candidate_id"]
        self._state["frontier"] = [
            _entry(candidate["candidate_id"], candidate["validation_score"]).as_dict()
            for candidate in ranked
        ]
        self._state["promotion"]["status"] = "completed"
        self._state["status"] = "completed"
        self._persist("protected_validation_completed")

    def _evaluate_stage(
        self,
        candidate_id: str,
        *,
        stage: str,
        split_name: str,
        sample_ids: Sequence[Any],
        samples: Sequence[Any],
    ) -> None:
        candidate = self._state["candidates"][candidate_id]
        stage_state = candidate["stages"][stage]
        result_path, metrics_path = self._paths(candidate_id, stage)
        stage_state["result_path"] = str(result_path.relative_to(self.run_directory))
        stage_state["metrics_path"] = str(
            metrics_path.relative_to(self.run_directory)
        )
        retrying = stage_state["status"] == "retry_pending"
        if (
            metrics_path.exists()
            and not retrying
        ):
            report = json.loads(metrics_path.read_text(encoding="utf-8"))
        else:
            report = self.evaluator(
                run_id=self.run_id,
                candidate_id=candidate_id,
                candidate_store=self.candidate_store,
                split_manifest=self.split_manifest,
                split_name=split_name,
                sample_ids=tuple(sample_ids),
                samples=tuple(samples),
                solver=self.solver,
                output_path=result_path,
                metrics_path=metrics_path,
                config=self.config,
            )
            if retrying:
                _atomic_replace_json(metrics_path, report)
            elif not metrics_path.exists():
                _atomic_create_json(metrics_path, report)
        score = _score_from_report(
            report,
            result_path=result_path,
            candidate_id=candidate_id,
        )
        stage_state["score"] = score
        stage_state["status"] = (
            "retry_pending"
            if score["unresolved_api_failures"] > 0
            else "completed"
        )
        if stage == "search":
            candidate["search_score"] = score
        elif stage == "protected_validation":
            candidate["validation_score"] = score
        self._recompute_budgets()
        self._persist(f"{stage}_completed")
        if stage_state["status"] == "retry_pending":
            raise StageRetryRequired(
                f"{stage} has unresolved API failures; resume with explicit "
                "live access to retry only those samples"
            )

    def _paths(self, candidate_id: str, stage: str) -> tuple[Path, Path]:
        if stage in {"smoke", "search"}:
            directory = self.run_directory / "evaluations" / "search" / candidate_id
            result = directory / "search.results.jsonl"
            metrics = directory / f"{stage}.metrics.json"
        else:
            directory = (
                self.run_directory
                / "evaluations"
                / "protected_validation"
                / candidate_id
            )
            result = directory / "validation.results.jsonl"
            metrics = directory / "validation.metrics.json"
        return result, metrics

    def _parents(self) -> list[str]:
        evaluated = [
            candidate
            for candidate in self._state["candidates"].values()
            if candidate.get("search_score", {}).get("eligible")
        ]
        if not evaluated:
            return [BASELINE_CANDIDATE_ID]
        evaluated.sort(
            key=lambda candidate: frontier_rank_key(
                _entry(candidate["candidate_id"], candidate["search_score"])
            )
        )
        return [candidate["candidate_id"] for candidate in evaluated[:3]]

    def _search_scores_for_parents(self) -> dict[str, dict[str, Any]]:
        return {
            candidate_id: {
                key: score[key]
                for key in (
                    "macro_f1",
                    "accuracy",
                    "parse_coverage",
                    "request_coverage",
                    "unresolved_api_failures",
                )
            }
            for candidate_id in self._parents()
            if (score := self._state["candidates"][candidate_id].get("search_score"))
        }

    def _aggregate_search_metrics(self) -> dict[str, Any]:
        evaluated = [
            candidate
            for candidate in self._state["candidates"].values()
            if candidate.get("search_score")
        ]
        return {
            "completed_candidates": len(evaluated),
            "eligible_rate": (
                sum(candidate["search_score"]["eligible"] for candidate in evaluated)
                / len(evaluated)
                if evaluated
                else 0.0
            ),
            "solver_calls": self._state["budgets"]["search"]["solver_calls"],
            "tokens": self._state["budgets"]["search"]["tokens"],
        }

    def _performance_stop_allowed(self) -> bool:
        patience = self.protocol.early_stopping_patience
        completed = self._state["next_iteration"] - 1
        if patience is None or completed < self.protocol.min_iterations:
            return False
        history = []
        for index in range(1, completed + 1):
            candidates = self._state["iterations"].get(str(index), {}).get(
                "candidate_ids", []
            )
            values = [
                self._state["candidates"][candidate_id]["search_score"]["macro_f1"]
                for candidate_id in candidates
                if self._state["candidates"][candidate_id].get("search_score")
            ]
            history.append(max(values) if values else -1.0)
        best = -1.0
        non_improving = 0
        for value in history:
            if value > best:
                best = value
                non_improving = 0
            else:
                non_improving += 1
        return non_improving >= patience

    def _initial_state(self) -> dict[str, Any]:
        configuration = self._configuration()
        return {
            "schema_version": STAGED_RUN_STATE_SCHEMA_VERSION,
            "orchestrator_version": STAGED_ORCHESTRATOR_VERSION,
            "run_id": self.run_id,
            "status": "searching",
            "search_stop_reason": None,
            "next_iteration": 1,
            "configuration": configuration,
            "configuration_sha256": _sha256_json(configuration),
            "budgets": _empty_budgets(),
            "candidates": {},
            "scores": {},
            "frontier": [],
            "best_candidate_id": None,
            "iterations": {},
            "promotion": None,
            "transition": 0,
            "last_transition": None,
        }

    def _configuration(self) -> dict[str, Any]:
        return {
            "config": self.config.as_dict(),
            "config_sha256": self.config.sha256(),
            "split_sha256": self.split_manifest["split_sha256"],
            "dataset_sha256": self.split_manifest["dataset_sha256"],
            "hard_search_sha256": self.hard_search_manifest[
                "hard_search_sha256"
            ],
            "search_sample_count": len(self.search_ids),
            "search_sample_ids_sha256": _sha256_json(self.search_ids),
            "validation_sample_count": len(self.validation_ids),
            "validation_sample_ids_sha256": _sha256_json(self.validation_ids),
            "evaluation_procedure": STAGED_EVALUATION_PROCEDURE,
            "parser_contract": PARSER_VERSION,
            "evaluator_contract": EVALUATOR_VERSION,
        }

    def _validate_resume(self) -> None:
        if self._state.get("schema_version") != STAGED_RUN_STATE_SCHEMA_VERSION:
            raise ResumeConfigurationError(
                "legacy and staged runs cannot be resumed interchangeably"
            )
        if self._state.get("run_id") != self.run_id:
            raise ResumeConfigurationError("run_id does not match run state")
        current = self._configuration()
        if self._state.get("configuration") != current:
            raise ResumeConfigurationError(
                "solver model, split, generation, parser, proposer, or search "
                "protocol changed; create a new run ID"
            )
        if _sha256_json(current) != self._state.get("configuration_sha256"):
            raise ResumeConfigurationError("run configuration hash mismatch")

    def _recompute_budgets(self) -> None:
        budgets = _empty_budgets()
        for candidate in self._state["candidates"].values():
            search_stage = candidate["stages"]["search"]
            smoke_stage = candidate["stages"]["smoke"]
            source = (
                search_stage["score"]
                if search_stage["status"] == "completed"
                else smoke_stage["score"]
                if smoke_stage["status"] == "completed"
                else None
            )
            if source:
                _add_usage(budgets["search"], source)
            validation = candidate["stages"]["protected_validation"]
            if validation["status"] == "completed":
                _add_usage(budgets["protected_validation"], validation["score"])
        budgets["final_test"] = self._state.get("budgets", {}).get(
            "final_test", budgets["final_test"]
        )
        budgets["total"] = {
            field: sum(
                budgets[stage][field]
                for stage in ("search", "protected_validation", "final_test")
            )
            for field in ("solver_calls", "tokens", "latency_seconds")
        }
        self._state["budgets"] = budgets
        self._state["scores"] = {
            candidate_id: candidate["score"]
            for candidate_id, candidate in self._state["candidates"].items()
            if candidate.get("score") is not None
        }

    def _proposal_path(self, iteration: int) -> Path:
        return (
            self.run_directory
            / "iterations"
            / f"iteration_{iteration:04d}"
            / "proposal.json"
        )

    def _persist(self, transition: str) -> None:
        self._recompute_budgets()
        self._state["transition"] += 1
        self._state["last_transition"] = transition
        _atomic_replace_json(self.state_path, self._state)


def _candidate_state(
    candidate_id: str,
    candidate_sha256: str,
    prompt_sha256: str,
    *,
    parent_id: str,
    iteration: int,
    role: str,
) -> dict[str, Any]:
    return {
        "candidate_id": candidate_id,
        "candidate_sha256": candidate_sha256,
        "prompt_sha256": prompt_sha256,
        "parent_id": parent_id,
        "iteration": iteration,
        "role": role,
        "status": "validated",
        "search_score": None,
        "validation_score": None,
        "score": None,
        "stages": {
            name: {
                "status": "completed" if name == "static" else "pending",
                "score": None,
                "result_path": None,
                "metrics_path": None,
            }
            for name in (
                "static",
                "smoke",
                "search",
                "protected_validation",
            )
        },
    }


def _entry(candidate_id: str, score: Mapping[str, Any]) -> FrontierEntry:
    return FrontierEntry(
        candidate_id=candidate_id,
        macro_f1=score["macro_f1"],
        accuracy=score["accuracy"],
        solver_calls=score["solver_calls"],
        tokens=score["tokens"],
        latency_seconds=score["latency_seconds"],
    )


def _validate_samples(
    samples: Sequence[Any],
    expected_ids: Sequence[Any],
    label: str,
) -> None:
    actual = []
    for sample in samples:
        if hasattr(sample, "sample_id"):
            actual.append(_identity(sample.sample_id))
        elif isinstance(sample, Mapping):
            actual.append(_identity(sample.get("sample_id")))
        else:
            raise ValueError(f"{label} sample has no sample_id")
    expected = {_identity(value) for value in expected_ids}
    if len(actual) != len(set(actual)) or set(actual) != expected:
        raise ValueError(
            f"{label} samples must exactly match their immutable manifest"
        )


def _empty_budgets() -> dict[str, Any]:
    stages = {
        stage: {
            "solver_calls": 0,
            "tokens": 0,
            "latency_seconds": 0.0,
        }
        for stage in ("search", "protected_validation", "final_test")
    }
    return {
        **stages,
        "total": {
            "solver_calls": 0,
            "tokens": 0,
            "latency_seconds": 0.0,
        },
    }


def _add_usage(target: dict[str, Any], score: Mapping[str, Any]) -> None:
    target["solver_calls"] += score["solver_calls"]
    target["tokens"] += score["tokens"]
    target["latency_seconds"] += score["latency_seconds"]


def _load_state(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise OrchestratorError("run state must be readable valid JSON") from exc
    if not isinstance(value, dict):
        raise OrchestratorError("run state must contain a JSON object")
    return value


def _atomic_create_json(path: Path, value: Mapping[str, Any]) -> None:
    encoded = (canonical_json(value) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != encoded:
            raise OrchestratorError("immutable artifact already has different content")
        return
    descriptor, name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as output:
            output.write(encoded)
            output.flush()
            os.fsync(output.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            _atomic_create_json(path, value)
    finally:
        temporary.unlink(missing_ok=True)


def _atomic_replace_json(path: Path, value: Mapping[str, Any]) -> None:
    encoded = (
        json.dumps(
            value,
            sort_keys=True,
            ensure_ascii=False,
            allow_nan=False,
            indent=2,
        )
        + "\n"
    ).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as output:
            output.write(encoded)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _sha256_json(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _identity(value: Any) -> str:
    return canonical_json(value)


def _copy(value: Mapping[str, Any]) -> dict[str, Any]:
    return json.loads(canonical_json(value))


__all__ = [
    "STAGED_EVALUATION_PROCEDURE",
    "STAGED_ORCHESTRATOR_VERSION",
    "STAGED_RUN_STATE_SCHEMA_VERSION",
    "StageRetryRequired",
    "StagedMetaHarnessOrchestrator",
]
