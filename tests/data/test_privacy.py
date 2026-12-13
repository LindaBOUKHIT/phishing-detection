"""Regression tests for the frozen offline privacy filter."""

import csv
import gzip
import io

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from phishing_detection.data.privacy import (
    detect_sensitive_patterns,
    filter_sensitive_urls,
    mask_url,
)
from phishing_detection.data.rebuild_v1 import COLUMNS, canonical_payload


@pytest.mark.parametrize(
    ("url", "category"),
    [
        ("https://example.test/?x=alice@example.test", "EMAIL"),
        ("https://example.test/?p%2577d=fake", "PASSWORD"),
        ("https://example.test/?token=fake", "TOKEN"),
        ("https://example.test/?api_key=fake", "API_KEY"),
        ("https://fake:fake@example.test/", "URL_CREDENTIALS"),
        ("https://example.test/eyJabc.def.ghi", "JWT"),
        ("https://example.test/AKIA" + "A" * 16, "KNOWN_SECRET_FORMAT"),
        ("https://example.test/+33123456789", "PHONE"),
        ("https://example.test/?firstname=fake", "PERSONAL_PARAMETER"),
        ("https://example.test/?iban=fake", "PAYMENT_PARAMETER"),
        ("https://example.test/?v=" + "A" * 40, "OPAQUE_PARAMETER"),
    ],
)
def test_detects_each_category(url, category):
    assert category in detect_sensitive_patterns(url)


def test_filter_preserves_rows_and_partitions():
    frame = pd.DataFrame(
        [
            ("https://a.test/", 1, "ISCX", "host:a.test", "train"),
            ("https://b.test/?pwd=fake", 0, "PhiUSIIL", "host:b.test", "test"),
            ("https://c.test/?v=2", 0, "OWS", "host:c.test", "validation"),
            ("https://d.test/?email=alice@example.test", 0, "PhiUSIIL", "host:d.test", "train"),
        ],
        columns=COLUMNS,
    )
    original = frame.copy(deep=True)
    result, counts = filter_sensitive_urls(frame)
    assert_frame_equal(frame, original)
    assert_frame_equal(result, frame.iloc[[0, 2]].reset_index(drop=True))
    assert counts["PASSWORD"] == counts["EMAIL"] == counts["PERSONAL_PARAMETER"] == 1
    twice, residual = filter_sensitive_urls(result)
    assert_frame_equal(twice, result)
    assert not any(residual.values())


def test_csv_serialization_matches_initial_filter():
    frame = pd.DataFrame(
        [('https://a.test/a,b?x="q"', 1, "ISCX", "host:a.test", "train")],
        columns=COLUMNS,
    )
    buffer = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buffer, mtime=0) as gz:
        with io.TextIOWrapper(gz, encoding="utf-8", newline="") as text:
            writer = csv.DictWriter(text, fieldnames=COLUMNS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(frame.to_dict("records"))
    payload, _ = canonical_payload(frame)
    assert payload == buffer.getvalue()


# ---------- TICKET-92 : masquage avant stockage ----------


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (
            "https://site.test/login?email=jean@mail.test&next=/home",
            "https://site.test/login?email=***&next=/home",
        ),
        ("https://a.test/?token=abc123&x=1", "https://a.test/?token=***&x=1"),
        ("https://a.test/?pass=x&passport=y&q=ok", "https://a.test/?pass=***&passport=***&q=ok"),
        ("https://bob:secret@a.test/p", "https://***@a.test/p"),
        ("https://a.test/u/jean.dupont@mail.test", "https://a.test/u/***"),
        ("https://a.test/?v=" + "A" * 45 + "&page=2", "https://a.test/?v=***&page=2"),
        ("example.test/?email=a@b.test", "example.test/?email=***"),
    ],
)
def test_mask_url_hides_values_and_keeps_the_rest(url, expected):
    assert mask_url(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "https://www.google.com",
        "http://paypa1-secure-login.com/verify",
        "https://example.test/path?page=2&lang=fr",
        "",
    ],
)
def test_mask_url_leaves_clean_urls_untouched(url):
    assert mask_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "https://example.test/?x=alice@example.test",
        "https://example.test/?p%2577d=fake",
        "https://example.test/?token=fake",
        "https://example.test/?api_key=fake",
        "https://fake:fake@example.test/",
        "https://example.test/eyJabc.def.ghi",
        "https://example.test/AKIA" + "A" * 16,
        "https://example.test/+33123456789",
        "https://example.test/?firstname=fake",
        "https://example.test/?iban=fake",
        "https://example.test/?v=" + "A" * 40,
        "https://example.test/?e=jean%40mail.test",
    ],
)
def test_nothing_detectable_after_masking(url):
    masked = mask_url(url)
    assert "fake" not in masked and "alice" not in masked and "jean" not in masked
    assert not detect_sensitive_patterns(masked.replace("=***", "="))


def test_encoded_data_falls_back_to_origin_only():
    assert mask_url("https://a.test/path?e=jean%40mail.test") == "https://a.test/***"


# Les 5 cas trouvés par Nassim à la relecture de la #54 (régression).
@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://alice%40mail.test/path", "***"),
        ("https://a.test/?name=FakePerson123", "https://a.test/?name=***"),
        ("https://a.test/?customer_id=12345678", "https://a.test/?customer_id=***"),
        ("https://a.test/reset/FakeToken123", "https://a.test/reset/***"),
        ("https://a.test/?password=FakeSecret ExtraSecret", "https://a.test/?password=***"),
    ],
)
def test_review_cases_are_masked(url, expected):
    masked = mask_url(url)
    assert masked == expected
    assert "Fake" not in masked and "alice" not in masked and "12345678" not in masked
    assert not detect_sensitive_patterns(masked.replace("=***", "="))


@pytest.mark.parametrize(
    "url",
    [
        "https://paypal.com.secure-login.xyz/login/index.php",
        "https://a.test/verify/account",
        "https://a.test/?keyword=shoes&username_hint=1",
        "https://a.test/blog/2024/12/article",
    ],
)
def test_ordinary_paths_and_parameters_are_kept(url):
    """Le masquage ne doit pas cacher ce qui sert à comprendre une URL de phishing."""
    assert mask_url(url) == url


@pytest.mark.parametrize("url", ["https://[bad/?email=a@b.test", "not a url a@b.test", "%40%40"])
def test_malformed_urls_never_leak(url):
    masked = mask_url(url)
    assert "a@b.test" not in masked
    assert not detect_sensitive_patterns(masked.replace("=***", "="))
