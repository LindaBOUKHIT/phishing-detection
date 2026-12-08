"""TICKET-68 : le premier lancement ne refait rien si tout existe déjà."""

import pytest

from phishing_detection import bootstrap


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    done: list[str] = []
    monkeypatch.setattr(bootstrap, "load_config", lambda: {})
    monkeypatch.setattr(bootstrap, "load_data_config", lambda: None)
    monkeypatch.setattr(bootstrap, "get_s3_client", lambda _: None)
    monkeypatch.setattr(bootstrap, "upload_dataset", lambda **_: done.append("upload"))
    monkeypatch.setattr(bootstrap, "register", lambda _: done.append("register") or ("1", True))
    return done


def test_first_launch_uploads_and_trains(monkeypatch: pytest.MonkeyPatch, calls: list[str]) -> None:
    monkeypatch.setattr(bootstrap, "dataset_exists", lambda *_: False)
    monkeypatch.setattr(bootstrap, "champion_exists", lambda _: False)

    bootstrap.main()

    assert calls == ["upload", "register"]


def test_second_launch_does_nothing(monkeypatch: pytest.MonkeyPatch, calls: list[str]) -> None:
    monkeypatch.setattr(bootstrap, "dataset_exists", lambda *_: True)
    monkeypatch.setattr(bootstrap, "champion_exists", lambda _: True)

    bootstrap.main()

    assert calls == []
