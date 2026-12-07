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
