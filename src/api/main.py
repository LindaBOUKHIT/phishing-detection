
from fastapi import FastAPI
from pydantic import BaseModel, HttpUrl, Field


# ==========================================
# 1. INITIALISATION DE L'API
# ==========================================

app = FastAPI(
    title="Phishing Detection API",
    description="API de détection des URLs de phishing",
    version="1.0.0"
)


# ==========================================
# 2. VALIDATION DES DONNÉES AVEC PYDANTIC
# ==========================================

class PredictionRequest(BaseModel):
    url: HttpUrl


class PredictionResponse(BaseModel):
    label: str
    proba: float = Field(ge=0.0, le=1.0)
    model_version: str


# ==========================================
# 3. FAUX MODÈLE DE DÉTECTION
# ==========================================

class FakePhishingModel:

    def __init__(self):
        self.version = "mock-v1"

    def predict(self, url: str) -> PredictionResponse:

        # Prédiction fictive en attendant le vrai modèle
        return PredictionResponse(
            label="phishing",
            proba=0.87,
            model_version=self.version
        )


model = FakePhishingModel()


# ==========================================
# 4. ENDPOINT HEALTH
# ==========================================

@app.get("/health")
def health():
    return {
        "status": "ok",
        "message": "Phishing Detection API is running"
    }


# ==========================================
# 5. ENDPOINT PREDICT
# ==========================================

@app.post("/predict", response_model=PredictionResponse)
def predict(request: PredictionRequest):

    result = model.predict(str(request.url))

    return result
