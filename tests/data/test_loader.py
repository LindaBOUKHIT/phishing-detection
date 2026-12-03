"""Unit tests for S3-only loading and integrity validation."""

from __future__ import annotations

import io

import pytest

pd = pytest.importorskip("pandas")

from phishing_detection.data import (
    DataConfig,
    DatasetIntegrityError,
    DatasetValidationError,
    S3OperationError,
    sha256_bytes,
)
from phishing_detection.data.loader import (
    get_dataset_hash,
    load_dataset,
    validate_dataset,
)


class FakeS3Client:
    """Small in-memory S3 double for unit tests."""

    def __init__(self, objects: dict[tuple[str, str], bytes]) -> None:
        self.objects = objects

    def get_object(self, **kwargs: object) -> dict[str, io.BytesIO]:
        key = (str(kwargs["Bucket"]), str(kwargs["Key"]))
        return {"Body": io.BytesIO(self.objects[key])}


def make_config(row_count: int = 3) -> DataConfig:
    """Return a small explicit config for unit-sized fixtures."""
    return DataConfig(
        expected_row_count=row_count,
        expected_label_counts={1: 2, 0: 1},
    )


def make_client(config: DataConfig, csv_payload: bytes, digest: str) -> FakeS3Client:
    """Build an S3 double containing both C1 objects."""
    return FakeS3Client(
        {
            (config.bucket, config.raw_key): csv_payload,
            (config.bucket, f"{config.raw_key}.sha256"): digest.encode("ascii"),
        }
    )


def test_load_dataset_reads_only_s3_and_validates_hash() -> None:
    csv_payload = (
        b"URL,label\nhttps://legitimate.test,1\n"
        b"https://phishing.test,0\nhttps://another.test,1\n"
    )
    config = make_config()
    client = make_client(config, csv_payload, sha256_bytes(csv_payload))

    dataframe = load_dataset(s3_client=client, config=config)

    assert len(dataframe) == 3
    assert list(dataframe.columns) == ["URL", "label"]
    assert dataframe["label"].value_counts().to_dict() == {1: 2, 0: 1}
    assert get_dataset_hash(s3_client=client, config=config) == sha256_bytes(
        csv_payload
    )


def test_load_dataset_rejects_an_incorrect_hash() -> None:
    csv_payload = b"URL,label\nhttps://example.test,1\n"
    config = DataConfig(expected_row_count=1, expected_label_counts={1: 1})
    client = make_client(config, csv_payload, "0" * 64)

    with pytest.raises(DatasetIntegrityError):
        load_dataset(s3_client=client, config=config)


def test_load_dataset_rejects_a_malformed_hash() -> None:
    csv_payload = b"URL,label\nhttps://example.test,1\n"
    config = DataConfig(expected_row_count=1, expected_label_counts={1: 1})
    client = make_client(config, csv_payload, "not-a-sha256")

    with pytest.raises(DatasetIntegrityError, match="SHA-256 valide"):
        load_dataset(s3_client=client, config=config)


def test_load_dataset_reports_missing_s3_object() -> None:
    csv_payload = b"URL,label\nhttps://example.test,1\n"
    config = DataConfig(expected_row_count=1, expected_label_counts={1: 1})
    client = FakeS3Client({(config.bucket, config.raw_key): csv_payload})

    with pytest.raises(S3OperationError):
        load_dataset(s3_client=client, config=config)


def test_validate_dataset_rejects_wrong_row_count() -> None:
    dataframe = pd.DataFrame({"URL": ["https://example.test"], "label": [1]})

    with pytest.raises(DatasetValidationError, match="Nombre de lignes"):
        validate_dataset(
            dataframe,
            DataConfig(expected_row_count=2, expected_label_counts={1: 2}),
        )


def test_validate_dataset_rejects_missing_required_column() -> None:
    dataframe = pd.DataFrame({"url": ["https://example.test"], "label": [1]})

    with pytest.raises(DatasetValidationError, match="Colonnes obligatoires"):
        validate_dataset(
            dataframe,
            DataConfig(expected_row_count=None, expected_label_counts=None),
        )
