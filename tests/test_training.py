import pandas as pd

from phishing_detection.config import load_config
from phishing_detection.features import FEATURE_NAMES
from phishing_detection.training.train import train


def test_train_uses_url_features_and_preserves_c4_class_labels() -> None:
    urls = [f"http://unsafe{i}.test" for i in range(20)]
    urls += [f"https://safe{i}.test" for i in range(20)]
    dataset = pd.DataFrame({"URL": urls, "label": [0] * 20 + [1] * 20})

    model, metrics = train(dataset, load_config())

    assert model.feature_names_in_.tolist() == FEATURE_NAMES
    assert model.classes_.tolist() == [0, 1]
    assert metrics == dict.fromkeys(("accuracy", "f1", "precision", "recall"), 1.0)


def test_partitioned_dataset_does_not_read_reserved_test(monkeypatch):
    from phishing_detection import features as shared_features

    calls = []

    def recording_features(url):
        assert not url.endswith("reserved.test")
        calls.append(url)
        return shared_features.compute_features(url)

    monkeypatch.setattr("phishing_detection.training.train.compute_features", recording_features)
    dataset = pd.DataFrame(
        {
            "URL": [
                "http://a.test",
                "https://b.test",
                "http://c.test",
                "https://d.test",
                "http://bad.reserved.test",
                "https://good.reserved.test",
            ],
            "label": [0, 1, 0, 1, 0, 1],
            "group": ["a", "b", "c", "d", "e", "f"],
            "source": ["PhiUSIIL"] * 6,
            "split": ["train", "train", "validation", "validation", "test", "test"],
        }
    )
    train(dataset, load_config())
    assert calls == dataset["URL"].tolist()[:4]
