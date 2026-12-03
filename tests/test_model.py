
from api.model import load_champion_model, predict_url


def test_champion_model():
    model, version = load_champion_model()

    url = "https://www.google.com"
    prediction = predict_url(url, model)

    assert model is not None
    assert version == "1"
    assert prediction in [0, 1]
