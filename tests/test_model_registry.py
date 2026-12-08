import pytest

from phishing_detection.training.register import should_promote


@pytest.mark.parametrize(
    ("accuracy", "f1", "champion_f1", "expected"),
    [
        (0.8, 0.75, None, True),
        (0.79, 0.9, None, False),
        (0.9, 0.74, None, False),
        (0.9, 0.8, 0.8, False),
        (0.9, 0.81, 0.8, True),
    ],
)
def test_should_promote(
    accuracy: float, f1: float, champion_f1: float | None, expected: bool
) -> None:
    metrics = {"accuracy": accuracy, "f1": f1}
    thresholds = {"min_accuracy": 0.8, "min_f1": 0.75}
    assert should_promote(metrics, thresholds, champion_f1) is expected
