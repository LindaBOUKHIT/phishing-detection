"""Regression tests for the frozen offline privacy filter."""

import csv
import gzip
import io

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from phishing_detection.data.privacy import detect_sensitive_patterns, filter_sensitive_urls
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
