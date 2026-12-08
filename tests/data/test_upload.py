"""Unit tests for the UCI download and S3 upload helpers."""

from __future__ import annotations

import io
import zipfile
from http.client import IncompleteRead
from pathlib import Path
from typing import ClassVar
from urllib.error import URLError

import pytest

from phishing_detection.data import (
    ConfigurationError,
    DataConfig,
    DatasetArchiveError,
    DatasetDownloadError,
    DatasetValidationError,
    S3OperationError,
    load_data_config,
    sha256_bytes,
)
from phishing_detection.data import upload as upload_module
from phishing_detection.data.upload import (
    UCI_DATASET_URL,
    download_dataset,
    extract_csv_from_archive,
    main,
    upload_csv_payload,
    upload_dataset,
    validate_csv_payload,
)


class FakeS3Client:
    """Small in-memory S3 double for unit tests."""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}

    def put_object(self, **kwargs: object) -> dict[str, str]:
        self.objects[(str(kwargs["Bucket"]), str(kwargs["Key"]))] = bytes(
            kwargs["Body"]  # type: ignore[arg-type]
        )
        return {"ETag": "unit-test"}

    def get_object(self, **kwargs: object) -> dict[str, io.BytesIO]:
        key = (str(kwargs["Bucket"]), str(kwargs["Key"]))
        return {"Body": io.BytesIO(self.objects[key])}


def make_archive(
    csv_payload: bytes,
    filename: str = "PhiUSIIL_Phishing_URL_Dataset.csv",
) -> bytes:
    """Build a ZIP fixture containing the original CSV bytes."""
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zip_file:
        zip_file.writestr(filename, csv_payload)
    return archive.getvalue()


def test_extract_csv_preserves_original_bytes() -> None:
    csv_payload = b"URL,label\r\nhttps://example.test,1\r\n"

    assert extract_csv_from_archive(make_archive(csv_payload)) == csv_payload


def test_download_dataset_extracts_archive_without_opening_dataset_urls() -> None:
    csv_payload = b"URL,label\nhttps://example.test,1\n"
    requests: list[str] = []

    class Response:
        headers: ClassVar[dict[str, str]] = {"Content-Length": str(len(make_archive(csv_payload)))}

        def read(self, size: int = -1) -> bytes:
            del size
            if hasattr(self, "read_once"):
                return b""
            self.read_once = True
            return make_archive(csv_payload)

        def close(self) -> None:
            return None

    def opener(request: object, timeout: float) -> Response:
        requests.append(str(request.full_url))
        assert timeout == 12.0
        return Response()

    result = download_dataset(
        "https://uci.test/dataset.zip",
        timeout=12.0,
        opener=opener,
        clock=lambda: 0.0,
    )

    assert result == csv_payload
    assert requests == ["https://uci.test/dataset.zip"]


def test_uci_url_encodes_plus_characters() -> None:
    assert "%2B" in UCI_DATASET_URL


def test_download_retries_after_interrupted_response() -> None:
    archive = make_archive(b"URL,label\nhttps://example.test,1\n")
    attempts = 0
    progress: list[str] = []

    class Response:
        headers: ClassVar[dict[str, str]] = {"Content-Length": str(len(archive))}

        def __init__(self, interrupted: bool) -> None:
            self.interrupted = interrupted

        def read(self, size: int) -> bytes:
            del size
            if self.interrupted:
                raise IncompleteRead(b"partial", len(archive))
            if hasattr(self, "read_once"):
                return b""
            self.read_once = True
            return archive

        def close(self) -> None:
            return None

    def opener(request: object, timeout: float) -> Response:
        del request, timeout
        nonlocal attempts
        attempts += 1
        return Response(interrupted=attempts == 1)

    result = download_dataset(
        opener=opener,
        progress=progress.append,
        backoff_base=0,
        sleeper=lambda delay: None,
    )

    assert result == b"URL,label\nhttps://example.test,1\n"
    assert attempts == 2
    assert any("octets" in message and "%" in message for message in progress)


def test_download_fails_after_three_attempts() -> None:
    attempts = 0

    def opener(request: object, timeout: float) -> object:
        del request, timeout
        nonlocal attempts
        attempts += 1
        raise URLError("network unavailable")

    with pytest.raises(DatasetDownloadError, match="3 tentative"):
        download_dataset(opener=opener, backoff_base=0, sleeper=lambda delay: None)

    assert attempts == 3


def test_download_respects_global_timeout() -> None:
    now = 0.0
    timeouts: list[float] = []

    def clock() -> float:
        return now

    def opener(request: object, timeout: float) -> object:
        del request
        nonlocal now
        timeouts.append(timeout)
        now += 0.6
        raise TimeoutError("read timed out")

    def sleeper(delay: float) -> None:
        nonlocal now
        now += delay

    with pytest.raises(DatasetDownloadError, match="délai global"):
        download_dataset(
            opener=opener,
            timeout=1.0,
            backoff_base=0.1,
            clock=clock,
            sleeper=sleeper,
        )

    assert len(timeouts) == 2
    assert all(timeout <= 1.0 for timeout in timeouts)


def test_extract_csv_rejects_corrupted_archive() -> None:
    with pytest.raises(DatasetArchiveError):
        extract_csv_from_archive(b"not a zip archive")


def test_download_dataset_translates_network_errors() -> None:
    def opener(request: object, timeout: float) -> object:
        raise OSError("network unavailable")

    with pytest.raises(DatasetDownloadError):
        download_dataset(opener=opener)


def test_upload_dataset_writes_csv_and_hash_sidecar(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    csv_payload = b"URL,label\nhttps://example.test,1\n"
    monkeypatch.setattr(upload_module, "download_dataset", lambda **kwargs: csv_payload)
    client = FakeS3Client()
    config = DataConfig(expected_row_count=None, expected_label_counts=None)

    digest = upload_dataset(s3_client=client, config=config)

    assert digest == sha256_bytes(csv_payload)
    assert client.objects[(config.bucket, config.raw_key)] == csv_payload
    assert client.objects[(config.bucket, f"{config.raw_key}.sha256")] == digest.encode("ascii")


def test_upload_dataset_reads_local_csv_and_reports_progress(tmp_path: Path) -> None:
    csv_payload = b"URL,label\nhttps://example.test,1\n"
    csv_path = tmp_path / "PhiUSIIL_Phishing_URL_Dataset.csv"
    csv_path.write_bytes(csv_payload)
    client = FakeS3Client()
    config = DataConfig(expected_row_count=1, expected_label_counts={1: 1})
    progress: list[str] = []

    digest = upload_dataset(
        s3_client=client,
        config=config,
        csv_path=csv_path,
        progress=progress.append,
    )

    assert digest == sha256_bytes(csv_payload)
    assert client.objects[(config.bucket, config.raw_key)] == csv_payload
    assert progress[0].startswith("Étape 1/5")
    assert progress[-1].startswith("Terminé")


def test_upload_csv_payload_restores_previous_pair_after_hash_failure() -> None:
    old_payload = b"URL,label\nhttps://old.example,1\n"
    new_payload = b"URL,label\nhttps://new.example,1\n"
    config = DataConfig(expected_row_count=1, expected_label_counts={1: 1})

    class FailingHashClient(FakeS3Client):
        def __init__(self) -> None:
            super().__init__()
            self.put_calls = 0

        def put_object(self, **kwargs: object) -> dict[str, str]:
            self.put_calls += 1
            if self.put_calls == 2:
                raise OSError("hash upload failed")
            return super().put_object(**kwargs)

    client = FailingHashClient()
    client.objects[(config.bucket, config.raw_key)] = old_payload
    client.objects[(config.bucket, f"{config.raw_key}.sha256")] = sha256_bytes(old_payload).encode(
        "ascii"
    )

    with pytest.raises(S3OperationError, match="version C1 précédente restaurée"):
        upload_csv_payload(new_payload, s3_client=client, config=config)

    assert client.objects[(config.bucket, config.raw_key)] == old_payload
    assert client.objects[(config.bucket, f"{config.raw_key}.sha256")] == sha256_bytes(
        old_payload
    ).encode("ascii")


def test_validate_csv_payload_rejects_wrong_row_count() -> None:
    config = DataConfig(expected_row_count=2, expected_label_counts={1: 1, 0: 1})

    with pytest.raises(DatasetValidationError, match="Nombre de lignes"):
        validate_csv_payload(b"URL,label\nhttps://example.test,1\n", config)


def test_validate_csv_payload_rejects_invalid_csv() -> None:
    config = DataConfig(expected_row_count=None, expected_label_counts=None)

    with pytest.raises(DatasetValidationError, match="CSV est illisible"):
        validate_csv_payload(b'URL,label\n"unterminated,1\n', config)


def test_main_accepts_csv_argument(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[Path | None] = []

    def fake_upload_dataset(**kwargs: object) -> str:
        calls.append(kwargs["csv_path"])  # type: ignore[arg-type]
        progress = kwargs["progress"]
        progress("progress")  # type: ignore[operator]
        return "a" * 64

    monkeypatch.setattr(upload_module, "upload_dataset", fake_upload_dataset)

    assert main(["--csv", "data/local.csv"]) == 0
    assert calls == [Path("data/local.csv")]
    assert "progress" in capsys.readouterr().out


def test_load_data_config_rejects_missing_config(tmp_path: Path) -> None:
    missing_path = tmp_path / "missing-config.yaml"

    with pytest.raises(ConfigurationError, match="introuvable"):
        load_data_config(missing_path)


def test_load_data_config_reads_c3_yaml(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        """
data:
  bucket: custom-test-bucket
  raw_key: raw/PhiUSIIL_Phishing_URL_Dataset.csv
  target: label
  test_size: 0.2
  random_state: 42
validation:
  required_columns: [URL, label]
  max_missing_ratio: 0.0
cleaning:
  drop_duplicates: true
model:
  name: logistic_regression
  params: {}
threshold:
  min_accuracy: 0.80
  min_f1: 0.75
mlflow:
  experiment: phishing-detection
  registered_model: phishing-url-classifier
  champion_alias: champion
inference:
  phishing_threshold: 0.5
monitoring:
  drift_threshold: 0.3
""".lstrip(),
        encoding="utf-8",
    )

    monkeypatch.setenv("CONFIG_PATH", str(tmp_path / "absent.yaml"))
    config = load_data_config(config_path)

    assert config.bucket == "custom-test-bucket"
    assert config.target == "label"
    assert config.required_columns == ("URL", "label")
    assert config.max_missing_ratio == 0.0

    monkeypatch.setenv("CONFIG_PATH", str(config_path))
    assert load_data_config() == config


def test_load_data_config_rejects_incomplete_yaml(tmp_path: Path) -> None:
    config_path = tmp_path / "incomplete.yaml"
    config_path.write_text("data: {}\n", encoding="utf-8")

    with pytest.raises(ConfigurationError, match="invalide"):
        load_data_config(config_path)
