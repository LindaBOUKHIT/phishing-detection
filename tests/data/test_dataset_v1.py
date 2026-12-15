"""C1 v1 profile, frozen partitions, gzip loading and upload regression tests."""

import gzip
from dataclasses import replace

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from phishing_detection.data import (
    DatasetIntegrityError,
    DatasetValidationError,
    load_data_config,
    sha256_bytes,
)
from phishing_detection.data.loader import load_dataset, validate_dataset
from phishing_detection.data.rebuild_v1 import (
    COLUMNS,
    assign_splits,
    canonical_payload,
    prepare_sources,
    rebuild,
)
from phishing_detection.data.upload import upload_csv_payload


class MemoryS3:
    def __init__(self):
        self.objects = {}

    def get_object(self, *, Bucket, Key):
        return {"Body": self.objects[(Bucket, Key)]}

    def put_object(self, *, Bucket, Key, Body, ContentType):
        self.objects[(Bucket, Key)] = Body
        return {}


@pytest.fixture
def frame():
    return pd.DataFrame(
        [
            ("a.test", 0, "PhiUSIIL", "host:a.test", "train"),
            ("b.test", 1, "ISCX", "host:b.test", "train"),
            ("c.test", 0, "OWS", "host:c.test", "validation"),
            ("d.test", 1, "LegitPhish", "host:d.test", "validation"),
            ("e.test", 0, "LegitPhish", "host:e.test", "test"),
            ("f.test", 1, "PhiUSIIL", "host:f.test", "test"),
        ],
        columns=COLUMNS,
    )


@pytest.fixture
def config():
    return replace(
        load_data_config(dataset_version="v1"),
        expected_row_count=6,
        expected_label_counts={0: 3, 1: 3},
        expected_split_counts={"train": 2, "validation": 2, "test": 2},
        expected_source_counts={"PhiUSIIL": 2, "ISCX": 1, "OWS": 1, "LegitPhish": 2},
    )


def test_profiles_keep_v0_default():
    old = load_data_config()
    new = load_data_config(dataset_version="v1")
    assert old.expected_row_count == 235_795
    assert new.expected_row_count == 373_817
    assert new.raw_key == "processed/v1.1/partitions.csv.gz"
    assert new.raw_key != old.raw_key
    assert new.compression == "gzip"
    assert sum(new.expected_label_counts.values()) == new.expected_row_count
    assert sum(new.expected_split_counts.values()) == new.expected_row_count
    assert sum(new.expected_source_counts.values()) == new.expected_row_count


def test_gzip_round_trip(frame, config):
    payload, csv_hash = canonical_payload(frame)
    assert canonical_payload(frame) == (payload, csv_hash)
    assert sha256_bytes(gzip.decompress(payload)) == csv_hash
    client = MemoryS3()
    old_key = (config.bucket, load_data_config().raw_key)
    client.objects[old_key] = b"original untouched"
    assert upload_csv_payload(payload, client, config) == sha256_bytes(payload)
    assert client.objects[old_key] == b"original untouched"
    assert_frame_equal(load_dataset(client, config), frame)
    client.objects[(config.bucket, config.raw_key)] = payload + b"bad"
    with pytest.raises(DatasetIntegrityError):
        load_dataset(client, config)


@pytest.mark.parametrize(
    ("column", "index", "value", "message"),
    [
        ("URL", 2, "a.test", "dupliquées"),
        ("group", 2, "host:a.test", "Fuite"),
        ("source", 2, "inconnue", "Sources"),
        ("split", 2, "inconnue", "Partitions"),
        ("split", 2, "train", "deux labels"),
        ("source", 2, "", "invalides"),
        ("group", 2, None, "manquantes"),
    ],
)
def test_v1_rejects_bad_partitions(frame, config, column, index, value, message):
    frame.loc[index, column] = value
    with pytest.raises(DatasetValidationError, match=message):
        validate_dataset(frame, config)


def test_v1_rejects_wrong_counts(frame, config):
    with pytest.raises(DatasetValidationError, match="Effectifs v1"):
        validate_dataset(frame, replace(config, expected_split_counts={"train": 6}))


def test_prepare_removes_conflicts_and_preserves_priority():
    def rows(*entries):
        return pd.DataFrame(entries, columns=["URL", "label"])

    raw = {
        "PhiUSIIL": rows(("a.test", 1), ("conflict.test", 1)),
        "ISCX": rows(("a.test", 1), ("benign.test", 1)),
        "OWS": rows(("conflict.test", 0), ("bad.test", 0), ("bad.test", 0)),
        "LegitPhish": rows(("other.test", 0), ("", 1)),
    }
    result = prepare_sources(raw)
    assert result["URL"].is_unique
    assert set(result["URL"]) == {"a.test", "benign.test", "bad.test", "other.test"}
    assert result.set_index("URL").loc["a.test", "source"] == "PhiUSIIL"


def test_split_assignment_is_deterministic(monkeypatch):
    monkeypatch.setattr(
        "phishing_detection.data.rebuild_v1.group_key", lambda url: url.split("/")[0]
    )
    phi = pd.DataFrame({"URL": [f"domain{i}/a" for i in range(20)], "label": [0, 1] * 10})
    full = pd.concat([phi, phi.assign(URL=lambda x: x["URL"].str.replace("/a", "/b"))])
    full = full.assign(source="PhiUSIIL").reset_index(drop=True)
    result = assign_splits(full, phi, check_original=False)
    assert_frame_equal(result, assign_splits(full, phi, check_original=False))
    assert result.groupby("group")["split"].nunique().max() == 1
    assert set(result["split"]) == {"train", "validation", "test"}


def test_wrong_source_hash_fails_before_parse(tmp_path):
    from phishing_detection.data.rebuild_v1 import SOURCES

    for name, _ in SOURCES.values():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"not the audited file")
    with pytest.raises(DatasetIntegrityError, match="SHA-256 source incorrect"):
        rebuild(tmp_path)


def test_grouping_real_psl():
    pytest.importorskip("tldextract")
    from phishing_detection.data.rebuild_v1 import group_key

    assert group_key("https://a.example.co.uk") == "host:example.co.uk"
    assert group_key("https://b.example.co.uk") == "host:example.co.uk"
    assert group_key("https://a.blogspot.com") == "host:a.blogspot.com"
    assert group_key("http://[::1]:8080/") == "ip:::1"
    assert group_key("https://[bad") == "invalid-host"
    assert group_key("https://bad host.example/") == "invalid-host"
