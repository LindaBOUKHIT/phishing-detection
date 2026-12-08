import pandas as pd
import pytest

from phishing_detection.config import load_config
from phishing_detection.data.cleaning import clean_dataset


def test_remove_duplicates():
    dataset = pd.DataFrame(
        {
            "URL": [
                "https://example.com",
                "https://example.com",
                "http://unsafe.test",
            ],
            "label": [1, 1, 0],
        }
    )

    result = clean_dataset(dataset, load_config())

    assert len(result) == 2


def test_remove_empty_urls():
    dataset = pd.DataFrame(
        {
            "URL": ["https://example.com", "", "   ", None],
            "label": [1, 0, 0, 0],
        }
    )

    result = clean_dataset(dataset, load_config())

    assert len(result) == 1


def test_remove_abnormal_urls():
    config = load_config()
    config["cleaning"]["max_url_length"] = 2048

    dataset = pd.DataFrame(
        {
            "URL": [
                "https://example.com",
                "https://" + "a" * 3000,
            ],
            "label": [1, 0],
        }
    )

    result = clean_dataset(dataset, config)

    assert len(result) == 1


def test_original_dataset_not_modified():
    dataset = pd.DataFrame(
        {
            "URL": ["https://example.com", "https://example.com"],
            "label": [1, 1],
        }
    )

    original = dataset.copy(deep=True)

    clean_dataset(dataset, load_config())

    pd.testing.assert_frame_equal(dataset, original)


def test_empty_dataset_after_cleaning():
    dataset = pd.DataFrame(
        {
            "URL": ["", "   "],
            "label": [0, 1],
        }
    )

    with pytest.raises(ValueError, match="Dataset vide"):
        clean_dataset(dataset, load_config())


def test_conflicting_labels():
    dataset = pd.DataFrame(
        {
            "URL": ["https://example.com", "https://example.com"],
            "label": [0, 1],
        }
    )

    with pytest.raises(ValueError, match="labels contradictoires"):
        clean_dataset(dataset, load_config())


def test_disable_duplicate_removal():
    config = load_config()
    config["cleaning"]["drop_duplicates"] = False

    dataset = pd.DataFrame(
        {
            "URL": ["https://example.com", "https://example.com"],
            "label": [1, 1],
        }
    )

    result = clean_dataset(dataset, config)

    assert len(result) == 2


def test_preserve_long_urls_without_max_length():
    config = load_config()
    config["cleaning"]["max_url_length"] = None

    dataset = pd.DataFrame(
        {
            "URL": [
                "https://example.com",
                "https://" + "a" * 6000,
            ],
            "label": [1, 0],
        }
    )

    result = clean_dataset(dataset, config)

    assert len(result) == 2
