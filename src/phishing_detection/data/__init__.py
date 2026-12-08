"""Shared configuration and S3 helpers for the PhiUSIIL dataset."""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import yaml

from phishing_detection.config import load_config

DEFAULT_BUCKET = "phishing-data"
DEFAULT_RAW_KEY = "raw/PhiUSIIL_Phishing_URL_Dataset.csv"
DEFAULT_HASH_KEY = f"{DEFAULT_RAW_KEY}.sha256"
DEFAULT_TARGET_COLUMN = "label"
DEFAULT_REQUIRED_COLUMNS = ("URL", "label")
DEFAULT_S3_ENDPOINT = "http://localhost:9000"
DEFAULT_S3_REGION = "us-east-1"

EXPECTED_ROW_COUNT = 235_795
EXPECTED_LABEL_COUNTS = {1: 134_850, 0: 100_945}

_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class S3Client(Protocol):
    """Minimal boto3-compatible client interface used by this package."""

    def get_object(self, **kwargs: Any) -> Mapping[str, Any]:
        """Retrieve an object from S3."""

    def put_object(self, **kwargs: Any) -> Mapping[str, Any]:
        """Store an object in S3."""


class DataPipelineError(RuntimeError):
    """Base class for dataset pipeline failures."""


class ConfigurationError(DataPipelineError):
    """Raised when local configuration or a required dependency is missing."""


class S3OperationError(DataPipelineError):
    """Raised when an S3 operation cannot be completed."""


class DatasetIntegrityError(ValueError):
    """Raised when the CSV does not match its stored SHA-256."""


class DatasetValidationError(ValueError):
    """Raised when the CSV schema or PhiUSIIL invariants are invalid."""


class DatasetDownloadError(DataPipelineError):
    """Raised when the official UCI archive cannot be downloaded."""


class DatasetArchiveError(DataPipelineError):
    """Raised when the UCI archive has no usable PhiUSIIL CSV."""


@dataclass(frozen=True, slots=True)
class DataConfig:
    """Resolved data settings from the shared C3 configuration."""

    bucket: str = DEFAULT_BUCKET
    raw_key: str = DEFAULT_RAW_KEY
    target: str = DEFAULT_TARGET_COLUMN
    required_columns: tuple[str, ...] = DEFAULT_REQUIRED_COLUMNS
    max_missing_ratio: float = 0.0
    expected_row_count: int | None = EXPECTED_ROW_COUNT
    expected_label_counts: Mapping[int, int] | None = field(
        default_factory=lambda: dict(EXPECTED_LABEL_COUNTS)
    )
    endpoint_url: str | None = None
    region_name: str | None = None
    column_types: Mapping[str, str] | None = None
    allowed_labels: tuple[int, ...] | list[int] = (0, 1)
    dataset_version: str = "v0"
    compression: str | None = None
    expected_split_counts: Mapping[str, int] | None = None
    expected_source_counts: Mapping[str, int] | None = None

    @classmethod
    def from_mapping(cls, raw_config: Mapping[str, Any], dataset_version: str = "v0") -> DataConfig:
        """Build settings from the C3 YAML mapping."""
        data = _mapping_value(raw_config, "data")
        validation = _mapping_value(raw_config, "validation")
        s3 = _mapping_value(raw_config, "s3") or _mapping_value(raw_config, "storage")

        if dataset_version not in {"v0", "v1"}:
            raise ConfigurationError(f"Version de dataset inconnue: {dataset_version}")
        if dataset_version == "v1":
            profile = _mapping_value(_mapping_value(raw_config, "datasets"), "v1")
            if not profile:
                raise ConfigurationError("Profil datasets.v1 absent")
            data = {**data, **_mapping_value(profile, "data")}
            validation = {**validation, **_mapping_value(profile, "validation")}
            if (
                data.get("raw_key") != "processed/v1.1/partitions.csv.gz"
                or data.get("compression") != "gzip"
            ):
                raise ConfigurationError("Le profil v1 exige sa clé processed/v1.1 et gzip")

        required_columns = validation.get("required_columns", DEFAULT_REQUIRED_COLUMNS)
        if not isinstance(required_columns, (list, tuple)) or any(
            not isinstance(column, str) or not column.strip() for column in required_columns
        ):
            raise ConfigurationError("validation.required_columns doit être une liste de colonnes")
        required_columns = tuple(required_columns)
        target = data.get("target", DEFAULT_TARGET_COLUMN)
        if not isinstance(target, str) or not target.strip():
            raise ConfigurationError("data.target doit être une chaîne non vide")

        expected_counts = validation.get("expected_label_counts", EXPECTED_LABEL_COUNTS)
        if expected_counts is not None:
            expected_counts = {int(label): int(count) for label, count in expected_counts.items()}

        expected_rows = validation.get("expected_row_count", EXPECTED_ROW_COUNT)
        if expected_rows is not None:
            expected_rows = int(expected_rows)

        max_missing_ratio = validation.get("max_missing_ratio", 0.0)
        if (
            isinstance(max_missing_ratio, bool)
            or not isinstance(max_missing_ratio, (int, float))
            or not 0.0 <= max_missing_ratio <= 1.0
        ):
            raise ConfigurationError("validation.max_missing_ratio doit être compris entre 0 et 1")

        return cls(
            bucket=str(data.get("bucket", DEFAULT_BUCKET)),
            raw_key=str(data.get("raw_key", DEFAULT_RAW_KEY)),
            target=target,
            required_columns=required_columns,
            max_missing_ratio=float(max_missing_ratio),
            column_types=validation.get("column_types"),
            allowed_labels=validation.get("allowed_labels", (0, 1)),
            dataset_version=dataset_version,
            compression=data.get("compression"),
            expected_split_counts=validation.get("expected_split_counts"),
            expected_source_counts=validation.get("expected_source_counts"),
            expected_row_count=expected_rows,
            expected_label_counts=expected_counts,
            endpoint_url=_optional_string(s3.get("endpoint_url")),
            region_name=_optional_string(s3.get("region"))
            or _optional_string(s3.get("region_name")),
        )


def load_data_config(
    config_path: str | Path | None = None, *, dataset_version: str = "v0"
) -> DataConfig:
    """Adapt the shared C3 configuration to the ingestion settings."""
    try:
        return DataConfig.from_mapping(load_config(config_path), dataset_version)
    except FileNotFoundError as exc:
        raise ConfigurationError("Fichier de configuration C3 introuvable") from exc
    except (OSError, ValueError, TypeError, yaml.YAMLError) as exc:
        raise ConfigurationError("Configuration C3 invalide ou illisible") from exc


def sha256_bytes(payload: bytes) -> str:
    """Return the lowercase SHA-256 digest of an immutable byte payload."""
    return hashlib.sha256(payload).hexdigest()


def get_s3_client(config: DataConfig) -> S3Client:
    """Create a boto3 S3 client using environment-provided credentials."""
    _load_dotenv_values()
    try:
        import boto3
    except ImportError as exc:
        raise ConfigurationError(
            "boto3 est requis pour accéder à S3; installez les dépendances du projet"
        ) from exc

    endpoint_url = config.endpoint_url or os.environ.get("S3_ENDPOINT_URL") or DEFAULT_S3_ENDPOINT
    region_name = config.region_name or os.environ.get("AWS_DEFAULT_REGION") or DEFAULT_S3_REGION
    try:
        return boto3.client("s3", endpoint_url=endpoint_url, region_name=region_name)
    except Exception as exc:
        raise S3OperationError("Impossible de créer le client S3") from exc


def read_s3_object(client: S3Client, bucket: str, key: str) -> bytes:
    """Read an S3 object and translate SDK failures into a stable exception."""
    try:
        response = client.get_object(Bucket=bucket, Key=key)
        body = response["Body"]
        if isinstance(body, bytes):
            return body
        payload = body.read()
        return bytes(payload)
    except Exception as exc:
        raise S3OperationError(f"Impossible de lire s3://{bucket}/{key}") from exc
    finally:
        try:
            body.close()
        except (NameError, AttributeError):
            pass


def put_s3_object(
    client: S3Client,
    bucket: str,
    key: str,
    payload: bytes,
    content_type: str,
) -> None:
    """Write bytes to S3 without exposing credentials or payload contents."""
    try:
        client.put_object(
            Bucket=bucket,
            Key=key,
            Body=payload,
            ContentType=content_type,
        )
    except Exception as exc:
        raise S3OperationError(f"Impossible d'écrire s3://{bucket}/{key}") from exc


def parse_sha256(payload: bytes) -> str:
    """Validate and normalize the plain-text SHA-256 sidecar format."""
    try:
        digest = payload.decode("ascii").strip().lower()
    except UnicodeDecodeError as exc:
        raise DatasetIntegrityError("L'empreinte S3 n'est pas du texte ASCII") from exc
    if not _SHA256_PATTERN.fullmatch(digest):
        raise DatasetIntegrityError("L'empreinte S3 n'est pas un SHA-256 valide")
    return digest


def _mapping_value(mapping: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    value = mapping.get(key, {})
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ConfigurationError(f"{key} doit être un mapping YAML")
    return value


def _optional_string(value: Any) -> str | None:
    return str(value) if value is not None else None


def _load_dotenv_values() -> None:
    """Load simple KEY=VALUE entries from local .env without logging secrets."""
    env_path = Path(os.environ.get("PHISHING_ENV_FILE", ".env"))
    if not env_path.is_file():
        return
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        name, value = stripped.split("=", 1)
        name = name.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) or name in os.environ:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        os.environ[name] = value


__all__ = [
    "DEFAULT_BUCKET",
    "DEFAULT_HASH_KEY",
    "DEFAULT_RAW_KEY",
    "EXPECTED_LABEL_COUNTS",
    "EXPECTED_ROW_COUNT",
    "ConfigurationError",
    "DataConfig",
    "DataPipelineError",
    "DatasetArchiveError",
    "DatasetDownloadError",
    "DatasetIntegrityError",
    "DatasetValidationError",
    "S3Client",
    "S3OperationError",
    "download_dataset",
    "extract_csv_from_archive",
    "get_dataset_hash",
    "get_s3_client",
    "load_data_config",
    "load_dataset",
    "parse_sha256",
    "put_s3_object",
    "read_s3_object",
    "sha256_bytes",
    "upload_dataset",
    "upload_phiusiil_dataset",
    "validate_dataset",
    "verify_dataset_hash",
]


def __getattr__(name: str) -> Any:
    """Lazily expose the upload and loader entry points."""
    upload_names = {
        "download_dataset",
        "extract_csv_from_archive",
        "upload_dataset",
        "upload_phiusiil_dataset",
    }
    if name in upload_names:
        from . import upload

        return getattr(upload, name)
    loader_names = {
        "get_dataset_hash",
        "load_dataset",
        "validate_dataset",
        "verify_dataset_hash",
    }
    if name in loader_names:
        from . import loader

        return getattr(loader, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
