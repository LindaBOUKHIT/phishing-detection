"""Tests unitaires de toutes les features du contrat C2 v2."""

from __future__ import annotations

import math
import socket
import urllib.request

import pytest
import tldextract

from phishing_detection import features as module
from phishing_detection.features import FEATURE_NAMES, compute_features

EXPECTED_NAMES = [
    "url_length",
    "num_dots",
    "num_subdomains",
    "tld_length",
    "tld_is_com",
    "tld_is_two_letters",
    "query_length",
    "num_hyphens",
    "num_digits",
    "special_char_ratio",
    "url_entropy",
    "num_suspicious_words",
]


@pytest.mark.parametrize(
    ("url", "length", "dots"),
    [
        ("https://www.google.com", 22, 2),
        ("http://example.com", 18, 1),
        ("example.com", 11, 1),
        ("", 0, 0),
        ("not a valid URL ..?", 19, 2),
        ("HTTPS://example.com", 19, 1),
        (" https://example.com", 20, 1),
    ],
)
def test_v0_values_preserved(url: str, length: int, dots: int) -> None:
    result = compute_features(url)
    assert (result["url_length"], result["num_dots"]) == (length, dots)


def test_is_https_removed_in_v2() -> None:
    assert "is_https" not in FEATURE_NAMES
    assert "is_https" not in compute_features("https://example.com")


@pytest.mark.parametrize("url", ["", "https://example.com/a?x=1", "https://[bad", "a b"])
def test_order_and_types(url: str) -> None:
    result = compute_features(url)
    assert FEATURE_NAMES == EXPECTED_NAMES
    assert list(result) == EXPECTED_NAMES
    for name, value in result.items():
        expected_type = float if name in {"special_char_ratio", "url_entropy"} else int
        assert type(value) is expected_type
        assert math.isfinite(value)
        assert value >= 0


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://www.google.com", (1, 3, 1, 0)),
        ("a.b.example.co.uk", (2, 2, 0, 1)),
        ("//A.B.EXAMPLE.COM.", (2, 3, 1, 0)),
        ("https://a.b.github.io", (1, 2, 0, 1)),
        ("https://a.b.example.invalid", (2, 7, 0, 0)),
        ("https://école.fr", (0, 2, 0, 1)),
        ("https://www.xn--cole-9oa.fr", (1, 2, 0, 1)),
        ("https://example.com:bad/", (0, 3, 1, 0)),
        ("http://192.0.2.1:8080", (0, 0, 0, 0)),
        ("http://[2001:db8::1]:8080", (0, 0, 0, 0)),
        ("localhost", (0, 0, 0, 0)),
        ("com", (0, 0, 0, 0)),
        ("https://-bad.com", (0, 0, 0, 0)),
        ("https://bad_.com", (0, 0, 0, 0)),
        ("https://bad host.com", (0, 0, 0, 0)),
        ("https://a..com", (0, 0, 0, 0)),
        ("https://[bad", (0, 0, 0, 0)),
        ("", (0, 0, 0, 0)),
    ],
)
def test_host_features(url: str, expected: tuple[int, int, int, int]) -> None:
    result = compute_features(url)
    names = ("num_subdomains", "tld_length", "tld_is_com", "tld_is_two_letters")
    assert tuple(result[name] for name in names) == expected


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://example.com/a?x=1&b=2#frag", 7),
        ("example.com/?x=%2F", 5),
        ("//example.com/?q=a b", 5),
        ("https://bad host.com/?x=1", 3),
        ("https://example.com:bad/?x=1", 3),
        ("https://[bad?x=1", 0),
        ("https://example.com/#?x=1", 0),
        ("https://example.com/?", 0),
        ("", 0),
    ],
)
def test_query_length(url: str, expected: int) -> None:
    assert compute_features(url)["query_length"] == expected


def test_lexical_counts_unicode_and_spaces() -> None:
    raw = "a-٢². éⅣ"
    result = compute_features(raw)
    assert result["url_length"] == 8
    assert result["num_dots"] == 1
    assert result["num_hyphens"] == 1
    assert result["num_digits"] == 2
    assert result["special_char_ratio"] == pytest.approx(3 / 8)
    assert result["url_entropy"] == pytest.approx(3.0)


@pytest.mark.parametrize(("url", "expected"), [("", 0.0), ("aaaa", 0.0), ("aabb", 1.0)])
def test_entropy(url: str, expected: float) -> None:
    assert compute_features(url)["url_entropy"] == pytest.approx(expected)


def test_suspicious_words_casefold_distinct_no_decoding() -> None:
    raw = "https://example.com/LOGIN/login/Verify/secure/%70ayment?x=banking"
    assert compute_features(raw)["num_suspicious_words"] == 4
    assert compute_features("https://example.com/")["num_suspicious_words"] == 0
    assert compute_features("ſupport")["num_suspicious_words"] == 1


def test_empty_url_all_zero() -> None:
    assert all(value == 0 for value in compute_features("").values())


def test_very_long_url() -> None:
    raw = "https://example.com/" + "a" * 100_000 + "?x=2"
    result = compute_features(raw)
    assert result["url_length"] == len(raw)
    assert result["query_length"] == 3
    assert result["num_digits"] == 1
    assert all(math.isfinite(value) for value in result.values())


def test_single_parse(monkeypatch: pytest.MonkeyPatch) -> None:
    original = module.urlsplit
    calls = 0

    def counted(url: str):
        nonlocal calls
        calls += 1
        return original(url)

    monkeypatch.setattr(module, "urlsplit", counted)
    compute_features("https://a.b.example.com/?x=1")
    assert calls == 1


def test_no_network_even_on_first_psl_use(monkeypatch: pytest.MonkeyPatch) -> None:
    fresh_psl = tldextract.TLDExtract(
        suffix_list_urls=(),
        cache_dir=None,
        fallback_to_snapshot=True,
        include_psl_private_domains=True,
    )
    monkeypatch.setattr(module, "_PSL", fresh_psl)

    def fail_network_access(*args: object, **kwargs: object) -> None:
        raise AssertionError("network access is forbidden")

    monkeypatch.setattr(socket, "socket", fail_network_access)
    monkeypatch.setattr(socket, "create_connection", fail_network_access)
    monkeypatch.setattr(socket, "getaddrinfo", fail_network_access)
    monkeypatch.setattr(urllib.request, "urlopen", fail_network_access)
    result = compute_features("HTTPS://a.b.example.co.uk/path?x=1")
    assert result["num_subdomains"] == 2


def test_deterministic_and_independent_results() -> None:
    url = "https://a.example.com/login?a=1"
    first = compute_features(url)
    second = compute_features(url)
    assert first == second
    first["url_length"] = -1
    assert compute_features(url) == second
