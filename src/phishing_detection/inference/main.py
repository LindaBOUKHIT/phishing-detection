
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, HttpUrl, Field

from api.model import load_champion_model, predict_url


# ==========================================
# 1. CHARGEMENT DU MODÈLE AU DÉMARRAGE
# ==========================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    model, version = load_champion_model()

    app.state.model = model
    app.state.model_version = version

    yield


# ==========================================
# 2. INITIALISATION DE L'API
# ==========================================

app = FastAPI(
    title="Phishing Detection API",
    description="API de détection des URLs de phishing",
    version="1.0.0",
    lifespan=lifespan
)


# ==========================================
# 3. VALIDATION DES DONNÉES AVEC PYDANTIC
# ==========================================

class PredictionRequest(BaseModel):
    url: HttpUrl


class PredictionResponse(BaseModel):
    label: str
    proba: float = Field(ge=0.0, le=1.0)
    model_version: str


# ==========================================
# 4. ENDPOINT HEALTH
# ==========================================

@app.get("/health")
def health(request: Request):
    return {
        "status": "ok",
        "message": "Phishing Detection API is running",
        "model_version": request.app.state.model_version
    }


# ==========================================
# 5. ENDPOINT PREDICT
# ==========================================

@app.post("/predict", response_model=PredictionResponse)
def predict(request: PredictionRequest, app_request: Request):

    try:
        model = app_request.app.state.model

        result = predict_url(
            str(request.url),
            model
        )

        return PredictionResponse(
            label=result["label"],
            proba=result["proba"],
            model_version=app_request.app.state.model_version
        )

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Prediction error: {str(error)}"
        )
