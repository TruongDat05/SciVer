"""Provider-neutral loading for benchmark records used by the CLI.

The adapters deliberately do not infer or rename dataset fields.  Each input
record must already use the normalized fields consumed by the existing remote
inference adapter.  This keeps dataset loading separate from prompt creation
and prevents an unverified raw-schema mapping from silently changing evidence.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any


SUPPORTED_DATASETS = (
    "SciVer",
    "SciAtomicBench",
    "MuSciClaims",
    "SciClaimEval",
)


class DatasetAdapterError(ValueError):
    """Raised when local benchmark input cannot be loaded without guessing."""


@dataclass(frozen=True)
class AdaptedSample:
    """One stable sample identity and its normalized inference record."""

    sample_id: Any
    record: Mapping[str, Any]


class NormalizedJSONDatasetAdapter:
    """Load JSON records without changing their model-visible fields."""

    adapter_name = "normalized_json"

    def __init__(self, dataset_name: str) -> None:
        self.dataset_name = dataset_name

    def load(self, dataset_path: str | Path) -> list[AdaptedSample]:
        path = Path(dataset_path)
        if not path.exists():
            raise DatasetAdapterError("dataset path does not exist")
        if not path.is_file():
            raise DatasetAdapterError(
                "dataset path must be a JSON file containing a top-level list"
            )

        try:
            with path.open("r", encoding="utf-8") as input_file:
                records = json.load(input_file)
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise DatasetAdapterError("dataset path must contain valid JSON") from exc

        if not isinstance(records, list):
            raise DatasetAdapterError(
                "dataset JSON must be a top-level list; no raw-schema field "
                "mapping is inferred"
            )

        samples: list[AdaptedSample] = []
        for index, record in enumerate(records):
            if not isinstance(record, Mapping):
                raise DatasetAdapterError(
                    f"dataset record at index {index} must be an object"
                )
            sample_id = record.get("sample_id", index)
            try:
                json.dumps(sample_id, allow_nan=False)
            except (TypeError, ValueError) as exc:
                raise DatasetAdapterError(
                    f"sample_id at index {index} must be JSON serializable"
                ) from exc
            samples.append(AdaptedSample(sample_id=sample_id, record=record))
        return samples


_ADAPTERS = {
    name.casefold(): NormalizedJSONDatasetAdapter(name)
    for name in SUPPORTED_DATASETS
}


def get_dataset_adapter(dataset_name: str) -> NormalizedJSONDatasetAdapter:
    """Return the registered adapter for a supported benchmark name."""

    try:
        return _ADAPTERS[dataset_name.casefold()]
    except (AttributeError, KeyError) as exc:
        supported = ", ".join(SUPPORTED_DATASETS)
        raise DatasetAdapterError(
            f"Unknown dataset {dataset_name!r}. Supported datasets: {supported}."
        ) from exc


__all__ = [
    "AdaptedSample",
    "DatasetAdapterError",
    "NormalizedJSONDatasetAdapter",
    "SUPPORTED_DATASETS",
    "get_dataset_adapter",
]
