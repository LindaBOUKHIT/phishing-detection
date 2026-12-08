"""Load and validate versioned datasets exclusively from S3."""

from __future__ import annotations

import io
from collections.abc import Mapping
from typing import TYPE_CHECKING

from . import (
    DEFAULT_RAW_KEY,
    DataConfig,
    DatasetIntegrityError,
    DatasetValidationError,
    S3Client,
    get_s3_client,
    load_data_config,
    parse_sha256,
    read_s3_object,
    sha256_bytes,
)
from .validation import DataValidator

if TYPE_CHECKING:
    import pandas as pd


def get_dataset_hash(
    s3_client: S3Client | None = None,
    config: DataConfig | None = None,
) -> str:
    """Return the validated dataset SHA-256 sidecar for MLflow metadata."""
    resolved_config = config or load_data_config()
    client = s3_client or get_s3_client(resolved_config)
    raw_key = resolved_config.raw_key or DEFAULT_RAW_KEY
    hash_key = f"{raw_key}.sha256"
    return parse_sha256(read_s3_object(client, resolved_config.bucket, hash_key))


def verify_dataset_hash(csv_payload: bytes, expected_hash: str) -> None:
    """Raise when CSV bytes do not match the expected SHA-256 digest."""
    actual_hash = sha256_bytes(csv_payload)
    normalized_expected = expected_hash.strip().lower()
    if actual_hash != normalized_expected:
        raise DatasetIntegrityError(
            "Le SHA-256 du CSV téléchargé depuis S3 ne correspond pas à son empreinte"
        )


def validate_dataset(
    dataframe: pd.DataFrame,
    config: DataConfig | None = None,
    *,
    expected_row_count: int | None = None,
    expected_label_counts: Mapping[int, int] | None = None,
) -> None:
    """Validate schema, missing values, row count, and PhiUSIIL label counts."""
    resolved_config = config or load_data_config()
    DataValidator(resolved_config).validate(dataframe)

    row_count = (
        resolved_config.expected_row_count if expected_row_count is None else expected_row_count
    )
    if row_count is not None and len(dataframe) != row_count:
        raise DatasetValidationError(
            f"Nombre de lignes invalide: {len(dataframe)} au lieu de {row_count}"
        )

    labels = dataframe[resolved_config.target]

    label_counts = (
        resolved_config.expected_label_counts
        if expected_label_counts is None
        else expected_label_counts
    )
    if label_counts is not None:
        actual_counts = {int(label): int(count) for label, count in labels.value_counts().items()}
        expected_counts = {int(label): int(count) for label, count in label_counts.items()}
        if actual_counts != expected_counts:
            raise DatasetValidationError(
                f"Répartition des labels invalide: {actual_counts} au lieu de {expected_counts}"
            )


def load_dataset(
    s3_client: S3Client | None = None,
    config: DataConfig | None = None,
) -> pd.DataFrame:
    """Read, verify, parse, and validate the configured dataset from S3 only."""
    resolved_config = config or load_data_config()
    client = s3_client or get_s3_client(resolved_config)
    raw_key = resolved_config.raw_key or DEFAULT_RAW_KEY
    csv_payload = read_s3_object(client, resolved_config.bucket, raw_key)
    expected_hash = get_dataset_hash(s3_client=client, config=resolved_config)
    verify_dataset_hash(csv_payload, expected_hash)

    return parse_csv_payload(csv_payload, resolved_config)


def parse_csv_payload(csv_payload: bytes, config: DataConfig) -> pd.DataFrame:
    """Parse the configured encoding and validate before returning any rows."""
    try:
        import pandas as pd

        dataframe = pd.read_csv(
            io.BytesIO(csv_payload), low_memory=False, compression=config.compression
        )
    except (ImportError, OSError, EOFError, TypeError, UnicodeError, ValueError) as exc:
        raise DatasetValidationError("Le CSV est illisible") from exc
    validate_dataset(dataframe, config=config)
    return dataframe


__all__ = [
    "get_dataset_hash",
    "load_dataset",
    "parse_csv_payload",
    "validate_dataset",
    "verify_dataset_hash",
]
