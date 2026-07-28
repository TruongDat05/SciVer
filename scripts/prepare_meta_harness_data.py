#!/usr/bin/env python3
"""Build an immutable paper split and validation-only search input offline."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import tempfile
import sys
from typing import Any, Sequence


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from meta_harness.config import load_meta_harness_config
from meta_harness.schemas import canonical_json
from meta_harness.split_manager import (
    build_split_manifest,
    save_split_manifest,
)
from utils.dataset_adapters import get_dataset_adapter


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Prepare a paper-disjoint Meta-Harness split and validation-only "
            "search data without any remote calls."
        ),
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--dataset-path", type=Path, required=True)
    parser.add_argument("--evidence-dir", type=Path)
    parser.add_argument("--split-manifest", type=Path, required=True)
    parser.add_argument("--validation-output", type=Path, required=True)
    return parser


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    return build_argument_parser().parse_args(argv)


def cli(argv: Sequence[str] | None = None) -> int:
    arguments = parse_args(argv)
    try:
        config = load_meta_harness_config(arguments.config)
        samples = get_dataset_adapter("SciVer").load(
            arguments.dataset_path,
            evidence_dir=arguments.evidence_dir,
        )
        records = [
            {
                **dict(sample.record),
                "sample_id": sample.sample_id,
            }
            for sample in samples
        ]
        manifest = build_split_manifest(records, config)
        save_split_manifest(arguments.split_manifest, manifest)

        validation_ids = {
            _identity(sample_id)
            for sample_id in manifest["splits"]["validation"]["sample_ids"]
        }
        validation_records = [
            record
            for record in records
            if _identity(record["sample_id"]) in validation_ids
        ]
        if {
            _identity(record["sample_id"])
            for record in validation_records
        } != validation_ids:
            raise ValueError(
                "failed to materialize every validation sample"
            )
        _atomic_create_or_verify_json(
            arguments.validation_output,
            validation_records,
        )
        print(
            json.dumps(
                {
                    "split_manifest": str(arguments.split_manifest),
                    "validation_output": str(arguments.validation_output),
                    "split_sha256": manifest["split_sha256"],
                    "dataset_sha256": manifest["dataset_sha256"],
                    "total_samples": manifest["total_samples"],
                    "validation_samples": len(validation_records),
                    "paper_counts": {
                        name: split["paper_count"]
                        for name, split in manifest["splits"].items()
                    },
                },
                sort_keys=True,
                indent=2,
            )
        )
        return 0
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


def _atomic_create_or_verify_json(path: Path, value: Any) -> None:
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
    if path.is_file():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError(
                "validation output must be readable valid JSON"
            ) from exc
        if canonical_json(existing) != canonical_json(value):
            raise ValueError(
                "refusing to replace different validation-only data"
            )
        return

    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as output:
            output.write(encoded)
            output.flush()
            os.fsync(output.fileno())
        os.chmod(temporary, 0o600)
        try:
            os.link(temporary, path)
        except FileExistsError:
            _atomic_create_or_verify_json(path, value)
    finally:
        temporary.unlink(missing_ok=True)


def _identity(value: Any) -> str:
    return canonical_json(value)


if __name__ == "__main__":
    raise SystemExit(cli())
