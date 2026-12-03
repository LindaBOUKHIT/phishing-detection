"""Download the official PhiUSIIL archive and upload its raw CSV to S3."""

from __future__ import annotations

import argparse
import io
import sys
import time
import zipfile
from collections.abc import Callable, Sequence
from http.client import IncompleteRead
from pathlib import Path
from urllib.error import ContentTooShortError, HTTPError, URLError
from urllib.request import Request, urlopen

from . import (
    DEFAULT_RAW_KEY,
    ConfigurationError,
    DataConfig,
    DataPipelineError,
    DatasetArchiveError,
    DatasetDownloadError,
    DatasetIntegrityError,
    DatasetValidationError,
    S3Client,
    S3OperationError,
    get_s3_client,
    load_config,
    parse_sha256,
    put_s3_object,
    read_s3_object,
    sha256_bytes,
)
from .loader import validate_dataset

UCI_DATASET_URL = (
    "https://archive.ics.uci.edu/static/public/967/"
    "phiusiil%2Bphishing%2Burl%2Bdataset.zip"
)
CSV_FILENAME = "PhiUSIIL_Phishing_URL_Dataset.csv"
DEFAULT_DOWNLOAD_TIMEOUT = 60.0
DEFAULT_DOWNLOAD_CHUNK_SIZE = 1024 * 1024
DEFAULT_DOWNLOAD_ATTEMPTS = 3
DEFAULT_DOWNLOAD_BACKOFF = 1.0
TEMPORARY_HTTP_STATUS_CODES = frozenset({408, 425, 429, 500, 502, 503, 504})
ProgressCallback = Callable[[str], None]


def extract_csv_from_archive(archive: bytes) -> bytes:
    """Extract the original CSV bytes from the UCI ZIP without rewriting them."""
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as zip_file:
            if zip_file.testzip() is not None:
                raise DatasetArchiveError("Archive UCI corrompue (CRC invalide)")
            csv_members = [
                member
                for member in zip_file.infolist()
                if member.filename.replace("\\", "/").rsplit("/", 1)[-1].casefold()
                == CSV_FILENAME.casefold()
            ]
            if len(csv_members) != 1:
                raise DatasetArchiveError(
                    f"Archive UCI: {len(csv_members)} fichier CSV PhiUSIIL trouvé(s)"
                )
            return zip_file.read(csv_members[0])
    except DatasetArchiveError:
        raise
    except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
        raise DatasetArchiveError("Archive UCI illisible ou corrompue") from exc


def _content_length(response: object) -> int | None:
    headers = getattr(response, "headers", None)
    if headers is None:
        return None
    value = headers.get("Content-Length")
    if value is None:
        return None
    try:
        length = int(value)
    except (TypeError, ValueError):
        return None
    return length if length >= 0 else None


def _download_once(
    source_url: str,
    timeout: float,
    opener: Callable[..., object],
    chunk_size: int,
    progress: ProgressCallback | None,
    clock: Callable[[], float],
) -> bytes:
    request = Request(source_url, headers={"User-Agent": "phishing-detection/0.1"})
    response: object | None = None
    started_at = clock()
    chunks = bytearray()
    try:
        response = opener(request, timeout=timeout)
        total_size = _content_length(response)
        while True:
            chunk = response.read(chunk_size)  # type: ignore[attr-defined]
            if not chunk:
                break
            chunks.extend(chunk)
            _report_download_progress(
                progress,
                len(chunks),
                total_size,
                started_at,
                clock,
            )
        if total_size is not None and len(chunks) != total_size:
            raise IncompleteRead(bytes(chunks), total_size)
        return bytes(chunks)
    finally:
        close = getattr(response, "close", None)
        if close is not None:
            close()


def _report_download_progress(
    progress: ProgressCallback | None,
    downloaded: int,
    total_size: int | None,
    started_at: float,
    clock: Callable[[], float],
) -> None:
    if progress is None:
        return
    elapsed = max(clock() - started_at, 1e-9)
    speed = downloaded / elapsed
    if total_size is None:
        progress(f"UCI : {downloaded} octets téléchargés à {speed:.0f} o/s")
        return
    percentage = downloaded / total_size * 100 if total_size else 100.0
    progress(
        f"UCI : {downloaded}/{total_size} octets ({percentage:.1f} %) à {speed:.0f} o/s"
    )


def _is_temporary_http_error(error: HTTPError) -> bool:
    return error.code in TEMPORARY_HTTP_STATUS_CODES


def download_dataset(
    source_url: str = UCI_DATASET_URL,
    timeout: float = DEFAULT_DOWNLOAD_TIMEOUT,
    opener: Callable[..., object] | None = None,
    progress: ProgressCallback | None = None,
    max_attempts: int = DEFAULT_DOWNLOAD_ATTEMPTS,
    backoff_base: float = DEFAULT_DOWNLOAD_BACKOFF,
    clock: Callable[[], float] | None = None,
    sleeper: Callable[[float], None] | None = None,
) -> bytes:
    """Download and extract UCI #967 with bounded retries and global timeout."""
    if timeout <= 0:
        raise ValueError("timeout doit être strictement positif")
    if not 1 <= max_attempts <= DEFAULT_DOWNLOAD_ATTEMPTS:
        raise ValueError(
            f"max_attempts doit être compris entre 1 et {DEFAULT_DOWNLOAD_ATTEMPTS}"
        )
    if backoff_base < 0:
        raise ValueError("backoff_base ne peut pas être négatif")

    open_url = opener or urlopen
    current_time = clock or time.monotonic
    wait = sleeper or time.sleep
    deadline = current_time() + timeout
    last_error: BaseException | None = None

    for attempt in range(1, max_attempts + 1):
        remaining = deadline - current_time()
        if remaining <= 0:
            break
        try:
            archive = _download_once(
                source_url,
                remaining,
                open_url,
                DEFAULT_DOWNLOAD_CHUNK_SIZE,
                progress,
                current_time,
            )
            return extract_csv_from_archive(archive)
        except HTTPError as exc:
            if not _is_temporary_http_error(exc):
                raise DatasetDownloadError(
                    f"Téléchargement UCI refusé par HTTP ({exc.code})"
                ) from exc
            last_error = exc
        except (
            ContentTooShortError,
            IncompleteRead,
            OSError,
            TimeoutError,
            URLError,
        ) as exc:
            last_error = exc

        remaining = deadline - current_time()
        if attempt >= max_attempts or remaining <= 0:
            break
        delay = min(backoff_base * 2 ** (attempt - 1), remaining)
        _report_progress(
            progress,
            f"UCI : tentative {attempt}/{max_attempts} échouée, "
            f"nouvelle tentative dans {delay:.1f} s",
        )
        wait(delay)

    if last_error is None:
        raise DatasetDownloadError(
            f"Téléchargement UCI impossible dans le délai global de {timeout:.1f} s"
        )
    raise DatasetDownloadError(
        f"Téléchargement UCI impossible après {max_attempts} tentative(s) "
        f"dans le délai global de {timeout:.1f} s"
    ) from last_error


def read_local_csv(csv_path: str | Path) -> bytes:
    """Read the local CSV as-is, preserving every original byte."""
    path = Path(csv_path)
    try:
        csv_payload = path.read_bytes()
    except OSError as exc:
        raise DatasetDownloadError(f"Lecture du CSV local impossible: {path}") from exc
    if not csv_payload:
        raise DatasetValidationError(f"Le CSV local est vide: {path}")
    return csv_payload


def validate_csv_payload(csv_payload: bytes, config: DataConfig) -> None:
    """Parse and validate a CSV payload before it is sent to S3."""
    try:
        import pandas as pd
    except ImportError as exc:
        raise ConfigurationError(
            "pandas est requis pour valider le CSV avant l'upload"
        ) from exc

    try:
        dataframe = pd.read_csv(io.BytesIO(csv_payload), low_memory=False)
    except (OSError, TypeError, UnicodeError, ValueError) as exc:
        raise DatasetValidationError("Le CSV est illisible") from exc
    validate_dataset(dataframe, config=config)


def _report_progress(progress: ProgressCallback | None, message: str) -> None:
    if progress is not None:
        progress(message)


def _is_missing_object(error: S3OperationError) -> bool:
    cause = error.__cause__
    if isinstance(cause, KeyError):
        return True
    response = getattr(cause, "response", {})
    error_code = str(response.get("Error", {}).get("Code", ""))
    return error_code in {"404", "NoSuchKey", "NotFound"}


def _snapshot_valid_pair(
    client: S3Client,
    bucket: str,
    raw_key: str,
    hash_key: str,
) -> tuple[bytes, bytes] | None:
    try:
        raw_payload = read_s3_object(client, bucket, raw_key)
        hash_payload = read_s3_object(client, bucket, hash_key)
    except S3OperationError as exc:
        if _is_missing_object(exc):
            return None
        raise

    try:
        expected_hash = parse_sha256(hash_payload)
    except DatasetIntegrityError:
        return None
    if sha256_bytes(raw_payload) != expected_hash:
        return None
    return raw_payload, hash_payload


def _put_and_verify(
    client: S3Client,
    bucket: str,
    key: str,
    payload: bytes,
    content_type: str,
) -> None:
    put_s3_object(client, bucket, key, payload, content_type)
    stored_payload = read_s3_object(client, bucket, key)
    if stored_payload != payload:
        raise S3OperationError(
            f"Vérification échouée après écriture de s3://{bucket}/{key}"
        )


def _restore_pair(
    client: S3Client,
    bucket: str,
    raw_key: str,
    hash_key: str,
    snapshot: tuple[bytes, bytes],
) -> None:
    raw_payload, hash_payload = snapshot
    _put_and_verify(client, bucket, raw_key, raw_payload, "text/csv")
    _put_and_verify(client, bucket, hash_key, hash_payload, "text/plain")


def upload_csv_payload(
    csv_payload: bytes,
    s3_client: S3Client | None = None,
    config: DataConfig | None = None,
    progress: ProgressCallback | None = None,
) -> str:
    """Validate, hash, and safely publish one CSV payload to the C1 keys."""
    resolved_config = config or load_config()
    _report_progress(progress, "Étape 2/5 : validation des lignes et des labels")
    validate_csv_payload(csv_payload, resolved_config)

    _report_progress(progress, "Étape 3/5 : calcul du SHA-256")
    digest = sha256_bytes(csv_payload)
    raw_key = resolved_config.raw_key or DEFAULT_RAW_KEY
    hash_key = f"{raw_key}.sha256"
    client = s3_client or get_s3_client(resolved_config)
    snapshot = _snapshot_valid_pair(
        client,
        resolved_config.bucket,
        raw_key,
        hash_key,
    )

    try:
        _report_progress(progress, f"Étape 4/5 : upload du CSV vers {raw_key}")
        _put_and_verify(
            client,
            resolved_config.bucket,
            raw_key,
            csv_payload,
            "text/csv",
        )
        _report_progress(progress, f"Étape 5/5 : upload du hash vers {hash_key}")
        _put_and_verify(
            client,
            resolved_config.bucket,
            hash_key,
            digest.encode("ascii"),
            "text/plain",
        )
    except S3OperationError as upload_error:
        if snapshot is None:
            raise S3OperationError(
                "Upload C1 incomplet; aucune version valide précédente à restaurer"
            ) from upload_error
        _report_progress(progress, "Récupération de la version C1 précédente")
        try:
            _restore_pair(
                client,
                resolved_config.bucket,
                raw_key,
                hash_key,
                snapshot,
            )
        except S3OperationError as restore_error:
            raise S3OperationError(
                "Upload C1 incomplet et récupération de la version précédente échouée"
            ) from restore_error
        raise S3OperationError(
            "Upload C1 incomplet; version C1 précédente restaurée"
        ) from upload_error

    _report_progress(progress, f"Terminé : SHA-256 {digest}")
    return digest


def upload_dataset(
    s3_client: S3Client | None = None,
    config: DataConfig | None = None,
    source_url: str = UCI_DATASET_URL,
    timeout: float = DEFAULT_DOWNLOAD_TIMEOUT,
    csv_path: str | Path | None = None,
    progress: ProgressCallback | None = None,
) -> str:
    """Validate and upload a local or UCI CSV and its SHA-256 sidecar."""
    resolved_config = config or load_config()
    if csv_path is None:
        _report_progress(progress, "Étape 1/5 : téléchargement du dataset depuis UCI")
        csv_payload = download_dataset(
            source_url=source_url,
            timeout=timeout,
            progress=progress,
        )
    else:
        _report_progress(
            progress,
            f"Étape 1/5 : lecture du CSV local {Path(csv_path)}",
        )
        csv_payload = read_local_csv(csv_path)
    return upload_csv_payload(
        csv_payload,
        s3_client=s3_client,
        config=resolved_config,
        progress=progress,
    )


def upload_phiusiil_dataset(
    s3_client: S3Client | None = None,
    config: DataConfig | None = None,
    timeout: float = DEFAULT_DOWNLOAD_TIMEOUT,
    progress: ProgressCallback | None = None,
) -> str:
    """Upload the official PhiUSIIL dataset using the UCI source URL."""
    return upload_dataset(
        s3_client=s3_client,
        config=config,
        source_url=UCI_DATASET_URL,
        timeout=timeout,
        progress=progress,
    )


def build_argument_parser() -> argparse.ArgumentParser:
    """Build the command-line parser for the dataset upload."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--csv",
        dest="csv_path",
        type=Path,
        help="utiliser ce CSV local au lieu du téléchargement UCI",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_DOWNLOAD_TIMEOUT,
        help="délai global maximal du téléchargement UCI en secondes",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the upload command and return a process exit code."""
    args = build_argument_parser().parse_args(argv)
    try:
        upload_dataset(
            csv_path=args.csv_path,
            timeout=args.timeout,
            progress=print,
        )
    except (DataPipelineError, DatasetValidationError) as exc:
        print(f"Erreur: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "CSV_FILENAME",
    "DEFAULT_DOWNLOAD_ATTEMPTS",
    "DEFAULT_DOWNLOAD_BACKOFF",
    "DEFAULT_DOWNLOAD_CHUNK_SIZE",
    "DEFAULT_DOWNLOAD_TIMEOUT",
    "UCI_DATASET_URL",
    "build_argument_parser",
    "download_dataset",
    "extract_csv_from_archive",
    "main",
    "read_local_csv",
    "upload_csv_payload",
    "upload_dataset",
    "upload_phiusiil_dataset",
    "validate_csv_payload",
]
