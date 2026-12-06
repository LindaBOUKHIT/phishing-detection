"""Tests des features URL version 0 du contrat C2."""

from __future__ import annotations

import socket
import urllib.request

import pytest

from phishing_detection.features import FEATURE_NAMES, compute_features


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (
            "https://www.google.com",
            {"url_length": 22, "num_dots": 2, "is_https": 1},
        ),
        (
            "http://example.com",
            {"url_length": 18, "num_dots": 1, "is_https": 0},
        ),
        (
            "example.com",
            {"url_length": 11, "num_dots": 1, "is_https": 0},
        ),
        ("", {"url_length": 0, "num_dots": 0, "is_https": 0}),
        (
            "not a valid URL ..?",
            {"url_length": 19, "num_dots": 2, "is_https": 0},
        ),
    ],
)
def test_compute_features_returns_expected_values(
    url: str,
    expected: dict[str, int],
) -> None:
    assert compute_features(url) == expected


def test_compute_features_preserves_feature_order_and_types() -> None:
    features = compute_features("https://www.google.com")

    assert list(features) == FEATURE_NAMES
    assert FEATURE_NAMES == ["url_length", "num_dots", "is_https"]
    assert all(type(value) is int for value in features.values())


def test_compute_features_does_not_normalize_or_access_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_network_access(*args: object, **kwargs: object) -> None:
        raise AssertionError("network access is forbidden")

    monkeypatch.setattr(socket, "socket", fail_network_access)
    monkeypatch.setattr(socket, "create_connection", fail_network_access)
    monkeypatch.setattr(socket, "getaddrinfo", fail_network_access)
    monkeypatch.setattr(urllib.request, "urlopen", fail_network_access)

    url = "HTTPS://example.com/path"

    features = compute_features(url)

    assert features["url_length"] == len(url)
    assert features["num_dots"] == 1
    assert features["is_https"] == 0
