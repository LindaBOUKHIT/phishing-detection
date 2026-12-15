"""Opt-in integration test against the local Silo/MinIO-compatible S3 server."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from urllib.parse import urlparse

import pytest

from phishing_detection.data.loader import load_dataset
from phishing_detection.data.upload import (
    download_dataset,
    read_local_csv,
    upload_csv_payload,
    upload_dataset,
)


def _configured_endpoint() -> str:
    endpoint = os.environ.get("S3_ENDPOINT_URL")
    if endpoint:
        return endpoint
    env_path = Path(".env")
    if env_path.is_file():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            name, separator, value = line.partition("=")
            if separator and name.strip() == "S3_ENDPOINT_URL":
                return value.strip().strip("'\"")
    return "http://localhost:9000"


def _require_local_s3(flag_name: str) -> None:
    if os.environ.get(flag_name) != "1":
        pytest.skip(f"Test S3 désactivé; définir {flag_name}=1 pour le lancer")
    endpoint = urlparse(_configured_endpoint())
    if endpoint.hostname not in {"localhost", "127.0.0.1", "::1"}:
        pytest.skip(f"Endpoint S3 non local refusé: {endpoint.hostname}")
    if endpoint.port != 9000:
        pytest.skip(f"Port S3 non local refusé: {endpoint.port}")
    pytest.importorskip("boto3")


def test_phiusiil_round_trip_against_local_s3() -> None:
    """Upload the local PhiUSIIL CSV and validate the S3 round trip."""
    _require_local_s3("RUN_S3_INTEGRATION")
    csv_path = Path("data/PhiUSIIL_Phishing_URL_Dataset.csv")
    if not csv_path.is_file():
        pytest.skip(f"CSV local absent: {csv_path}")

    digest = upload_dataset(csv_path=csv_path)
    dataframe = load_dataset()

    assert len(digest) == 64
    assert len(dataframe) == 235_795
    assert dataframe["label"].value_counts().to_dict() == {1: 134_850, 0: 100_945}
    assert {"URL", "label"}.issubset(dataframe.columns)


def test_phiusiil_uci_round_trip_and_hash_comparison() -> None:
    """Download UCI with a bounded timeout, compare hashes, and round-trip S3."""
    _require_local_s3("RUN_UCI_INTEGRATION")
    csv_path = Path("data/PhiUSIIL_Phishing_URL_Dataset.csv")
    if not csv_path.is_file():
        pytest.skip(f"CSV local absent: {csv_path}")

    local_payload = read_local_csv(csv_path)
    local_hash = hashlib.sha256(local_payload).hexdigest()
    try:
        uci_payload = download_dataset(timeout=1800.0)
        uci_hash = hashlib.sha256(uci_payload).hexdigest()
        comparison = "identiques" if uci_hash == local_hash else "différents"
        print(f"Comparaison hash UCI/Mendeley: {comparison}")

        upload_csv_payload(uci_payload)
        dataframe = load_dataset()
        assert len(dataframe) == 235_795
        assert dataframe["label"].value_counts().to_dict() == {
            1: 134_850,
            0: 100_945,
        }
    finally:
        upload_dataset(csv_path=csv_path)
