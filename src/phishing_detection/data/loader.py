"""Load and validate the PhiUSIIL CSV exclusively from S3."""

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
    load_config,
    parse_sha256,
    read_s3_object,
    sha256_bytes,
)

if TYPE_CHECKING:
    import pandas as pd


def get_dataset_hash(
    s3_client: S3Client | None = None,
    config: DataConfig | None = None,
) -> str:
    """Return the validated dataset SHA-256 sidecar for MLflow metadata."""
    resolved_config = config or load_config()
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
    resolved_config = config or DataConfig()
    missing_columns = [
        column
        for column in resolved_config.required_columns
        if column not in dataframe.columns
    ]
    if missing_columns:
        raise DatasetValidationError(
            f"Colonnes obligatoires absentes: {missing_columns}"
        )

    required_frame = dataframe[list(resolved_config.required_columns)]
    if not required_frame.empty:
        missing_ratio = float(required_frame.isna().mean().max())
        if missing_ratio > resolved_config.max_missing_ratio:
            raise DatasetValidationError(
                f"Taux de valeurs manquantes {missing_ratio:.6f} supérieur à "
                f"{resolved_config.max_missing_ratio:.6f}"
            )

    row_count = (
        resolved_config.expected_row_count
        if expected_row_count is None
        else expected_row_count
    )
    if row_count is not None and len(dataframe) != row_count:
        raise DatasetValidationError(
            f"Nombre de lignes invalide: {len(dataframe)} au lieu de {row_count}"
        )

    labels = dataframe[resolved_config.target]
    if labels.isna().any():
        raise DatasetValidationError("La colonne label contient des valeurs manquantes")
    try:
        observed_labels = set(labels.unique().tolist())
    except (AttributeError, TypeError) as exc:
        raise DatasetValidationError("La colonne label est illisible") from exc
    if not observed_labels.issubset({0, 1}):
        raise DatasetValidationError(
            f"Valeurs de label inattendues: {sorted(observed_labels, key=str)}"
        )

    label_counts = (
        resolved_config.expected_label_counts
        if expected_label_counts is None
        else expected_label_counts
    )
    if label_counts is not None:
        actual_counts = {
            int(label): int(count) for label, count in labels.value_counts().items()
        }
        expected_counts = {
            int(label): int(count) for label, count in label_counts.items()
        }
        if actual_counts != expected_counts:
            raise DatasetValidationError(
                f"Répartition des labels invalide: {actual_counts} au lieu de "
                f"{expected_counts}"
            )


def load_dataset(
    s3_client: S3Client | None = None,
    config: DataConfig | None = None,
) -> pd.DataFrame:
    """Read, authenticate, parse, and validate PhiUSIIL from S3 only."""
    resolved_config = config or load_config()
    client = s3_client or get_s3_client(resolved_config)
    raw_key = resolved_config.raw_key or DEFAULT_RAW_KEY
    csv_payload = read_s3_object(client, resolved_config.bucket, raw_key)
    expected_hash = get_dataset_hash(s3_client=client, config=resolved_config)
    verify_dataset_hash(csv_payload, expected_hash)

    try:
        import pandas as pd
    except ImportError as exc:
        raise DatasetValidationError(
            "pandas est requis pour charger le DataFrame; installez les "
            "dépendances du projet"
        ) from exc
    try:
        dataframe = pd.read_csv(io.BytesIO(csv_payload), low_memory=False)
    except Exception as exc:
        raise DatasetValidationError("Le CSV PhiUSIIL est illisible") from exc
    validate_dataset(dataframe, config=resolved_config)
    return dataframe


__all__ = [
    "get_dataset_hash",
    "load_dataset",
    "validate_dataset",
    "verify_dataset_hash",
]
