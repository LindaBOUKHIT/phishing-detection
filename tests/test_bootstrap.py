"""TICKET-68 : le premier lancement ne refait rien si tout existe déjà."""

import hashlib
import io

import pytest

from phishing_detection import bootstrap
from phishing_detection.data import DatasetIntegrityError


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    done: list[str] = []
    monkeypatch.setattr(bootstrap, "load_config", lambda: {})
    monkeypatch.setattr(bootstrap, "load_data_config", lambda **_: None)
    monkeypatch.setattr(bootstrap, "get_s3_client", lambda _: None)
    monkeypatch.setattr(bootstrap, "upload_dataset", lambda **_: done.append("upload v0"))
    monkeypatch.setattr(bootstrap, "download_release", lambda: b"v1")
    monkeypatch.setattr(
        bootstrap, "upload_csv_payload", lambda payload, **_: done.append(f"upload {payload!r}")
    )
    monkeypatch.setattr(
        bootstrap,
        "register",
        lambda _, dataset_version: done.append(f"register {dataset_version}") or ("1", True),
    )
    return done


def test_first_launch_uploads_and_trains(monkeypatch: pytest.MonkeyPatch, calls: list[str]) -> None:
    monkeypatch.setattr(bootstrap, "dataset_exists", lambda *_: False)
    monkeypatch.setattr(bootstrap, "champion_exists", lambda _: False)

    bootstrap.main()

    assert calls == ["upload v0", "upload b'v1'", f"register {bootstrap.TRAINING_DATASET_VERSION}"]


def test_second_launch_does_nothing(monkeypatch: pytest.MonkeyPatch, calls: list[str]) -> None:
    monkeypatch.setattr(bootstrap, "dataset_exists", lambda *_: True)
    monkeypatch.setattr(bootstrap, "champion_exists", lambda _: True)

    bootstrap.main()

    assert calls == []


def _opener(payload: bytes):
    return lambda url, timeout: io.BytesIO(payload)


def test_download_release_checks_sha256() -> None:
    payload = b"partitions"
    expected = hashlib.sha256(payload).hexdigest()

    assert bootstrap.download_release(expected_sha256=expected, opener=_opener(payload)) == payload


def test_download_release_rejects_wrong_file() -> None:
    with pytest.raises(DatasetIntegrityError):
        bootstrap.download_release(expected_sha256="0" * 64, opener=_opener(b"autre fichier"))


def test_first_model_is_trained_on_the_enriched_dataset():
    """TICKET-94 : le premier champion (et le réentraînement auto) utilise v1, pas PhiUSIIL seul."""
    assert bootstrap.TRAINING_DATASET_VERSION == "v1"


def test_uci_download_gets_a_long_timeout(monkeypatch):
    """TICKET-81 : l'UCI peut être lent, l'init lui laisse 15 min et non 60 s."""
    seen = {}
    answers = iter([False, True])  # v0 absent, v1 présent
    monkeypatch.setattr(bootstrap, "load_config", lambda: {})
    monkeypatch.setattr(bootstrap, "load_data_config", lambda **_: None)
    monkeypatch.setattr(bootstrap, "get_s3_client", lambda _: None)
    monkeypatch.setattr(bootstrap, "dataset_exists", lambda *_: next(answers))
    monkeypatch.setattr(bootstrap, "upload_dataset", lambda **kwargs: seen.update(kwargs))
    monkeypatch.setattr(bootstrap, "champion_exists", lambda _: True)
    bootstrap.main()
    assert seen["timeout"] == bootstrap.UCI_DOWNLOAD_TIMEOUT >= 600
