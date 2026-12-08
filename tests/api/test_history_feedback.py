"""TICKET-47 (table predictions) et TICKET-74 (/history, /feedback, table feedback)."""

import pytest
from sqlalchemy import func, select

from phishing_detection.db import feedback_table, predictions_table
from phishing_detection.features import FEATURE_NAMES
from phishing_detection.inference.main import app


def count_rows(table) -> int:
    with app.state.engine.connect() as connection:
        return connection.execute(select(func.count()).select_from(table)).scalar_one()


def predict(client, url: str) -> dict:
    response = client.post("/predict", json={"url": url})
    assert response.status_code == 200
    return response.json()


# ---------- TICKET-47 : chaque /predict ajoute une ligne ----------


def test_three_predictions_give_three_rows(client):
    ids = [predict(client, f"https://example{i}.com")["prediction_id"] for i in range(3)]

    assert ids == [1, 2, 3]
    assert count_rows(predictions_table) == 3


def test_prediction_row_content(client):
    data = predict(client, "http://paypa1-secure-login.com/verify")

    with app.state.engine.connect() as connection:
        row = connection.execute(select(predictions_table)).mappings().one()

    assert row["id"] == data["prediction_id"]
    assert row["url"] == "http://paypa1-secure-login.com/verify"
    assert row["label"] == "phishing"
    assert row["proba_phishing"] == pytest.approx(0.93)
    assert row["model_version"] == "3"
    assert set(row["features"]) == set(FEATURE_NAMES)
    assert row["created_at"] is not None


def test_personal_data_is_masked_before_storage(client, fake_model):
    """TICKET-92 : la base et la réponse ne contiennent pas l'e-mail, le modèle l'a vu."""
    url = "https://site.com/login?email=jean@mail.com&next=/home"

    data = predict(client, url)

    with app.state.engine.connect() as connection:
        row = connection.execute(select(predictions_table)).mappings().one()

    assert row["url"] == "https://site.com/login?email=***&next=/home"
    assert data["url"] == row["url"]
    assert "jean" not in str(row["url"]) and "jean" not in str(data)
    # la prédiction et les features sont calculées sur l'URL complète
    features = fake_model.predict_proba.call_args.args[0]
    assert features.iloc[0]["url_length"] == len(url)
    assert row["features"]["url_length"] == len(url)

    history = client.get("/history").json()
    assert history[0]["url"] == row["url"]


def test_predict_still_answers_without_database(client):
    app.state.engine = None

    data = predict(client, "https://example.com")

    assert data["prediction_id"] is None
    assert data["label"] == "phishing"


# ---------- TICKET-74 : GET /history ----------


def test_history_most_recent_first(client):
    for i in range(3):
        predict(client, f"https://example{i}.com")

    response = client.get("/history")

    assert response.status_code == 200
    items = response.json()
    assert [item["url"] for item in items] == [
        "https://example2.com",
        "https://example1.com",
        "https://example0.com",
    ]
    assert set(items[0]) == {
        "prediction_id",
        "url",
        "label",
        "proba_phishing",
        "model_version",
        "explanations",
        "created_at",
    }


def test_history_limit(client):
    for i in range(25):
        predict(client, f"https://example{i}.com")

    assert len(client.get("/history").json()) == 20  # 20 par défaut (contrat C5)
    assert len(client.get("/history?limit=5").json()) == 5


@pytest.mark.parametrize("limit", [0, 101, "abc"])
def test_history_invalid_limit(client, limit):
    assert client.get(f"/history?limit={limit}").status_code == 422


def test_history_empty(client):
    response = client.get("/history")

    assert response.status_code == 200
    assert response.json() == []


# ---------- TICKET-74 : POST /feedback ----------


def test_feedback_creates_a_row(client):
    prediction_id = predict(client, "https://example.com")["prediction_id"]

    response = client.post("/feedback", json={"prediction_id": prediction_id, "correct": False})

    assert response.status_code == 201
    assert response.json() == {"feedback_id": 1, "prediction_id": prediction_id, "correct": False}
    with app.state.engine.connect() as connection:
        row = connection.execute(select(feedback_table)).mappings().one()
    assert row["prediction_id"] == prediction_id
    assert row["correct"] is False


def test_feedback_unknown_prediction(client):
    response = client.post("/feedback", json={"prediction_id": 999, "correct": False})

    assert response.status_code == 404
    assert response.json() == {"detail": "Prédiction introuvable"}
    assert count_rows(feedback_table) == 0


@pytest.mark.parametrize(
    "body",
    [{}, {"prediction_id": 1}, {"correct": False}, {"prediction_id": "abc", "correct": False}],
)
def test_feedback_invalid_body(client, body):
    assert client.post("/feedback", json=body).status_code == 422


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("get", "/history", None),
        ("post", "/feedback", {"prediction_id": 1, "correct": False}),
    ],
)
def test_database_unavailable(client, method, path, body):
    app.state.engine = None

    response = client.request(method, path, json=body)

    assert response.status_code == 503
    assert response.json() == {"detail": "Base de données indisponible"}
