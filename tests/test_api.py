
import sys
from pathlib import Path

from fastapi.testclient import TestClient

# Ajouter src au chemin Python
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from api.main import app


client = TestClient(app)


# ==========================================
# TEST 1 : HEALTH
# ==========================================

def test_health():
    response = client.get("/health")

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "ok"


# ==========================================
# TEST 2 : PREDICTION
# ==========================================

def test_predict():
    response = client.post(
        "/predict",
        json={"url": "https://example.com"}
    )

    assert response.status_code == 200

    data = response.json()

    assert "label" in data
    assert "proba" in data
    assert "model_version" in data

    assert data["label"] == "phishing"
    assert data["proba"] == 0.87
    assert data["model_version"] == "mock-v1"


# ==========================================
# TEST 3 : URL VIDE
# ==========================================

def test_predict_empty_url():
    response = client.post(
        "/predict",
        json={"url": ""}
    )

    assert response.status_code == 422


# ==========================================
# TEST 4 : URL INVALIDE
# ==========================================

def test_predict_invalid_url():
    response = client.post(
        "/predict",
        json={"url": "bonjour"}
    )

    assert response.status_code == 422


# ==========================================
# TEST 5 : CHAMP URL MANQUANT
# ==========================================

def test_predict_missing_url():
    response = client.post(
        "/predict",
        json={}
    )

    assert response.status_code == 422
