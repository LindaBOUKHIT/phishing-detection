import logging
import os
from contextlib import asynccontextmanager
from itertools import count
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from phishing_detection.inference.model import (
    load_champion_model,
    predict_url,
)

logger = logging.getLogger(__name__)

prediction_counter = count(1)


# ==========================================
# 1. CHARGEMENT DU MODÈLE AU DÉMARRAGE
# ==========================================


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.model = None
    app.state.model_version = None

    try:
        model, version = load_champion_model()

        app.state.model = model
        app.state.model_version = version

        logger.info("Modèle champion chargé : version %s", version)

    except Exception:
        logger.exception("Impossible de charger le modèle champion")

    yield


# ==========================================
# 2. INITIALISATION DE L'API
# ==========================================

app = FastAPI(
    title="Phishing Detection API",
    description="API de détection des URLs de phishing",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ==========================================
# 3. VALIDATION DES DONNÉES
# ==========================================


class PredictionRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


class Explanation(BaseModel):
    feature: str
    message: str


class PredictionResponse(BaseModel):
    prediction_id: int
    url: str
    label: Literal["phishing", "legitimate"]
    proba_phishing: float = Field(ge=0.0, le=1.0)
    model_version: str
    explanations: list[Explanation] = Field(default_factory=list)


# ==========================================
# 4. ENDPOINT HEALTH
# ==========================================


@app.get("/health")
def health(request: Request):

    if request.app.state.model is None:
        raise HTTPException(
            status_code=503,
            detail="Modèle indisponible",
        )

    return {
        "status": "ok",
        "model_version": request.app.state.model_version,
    }


# ==========================================
# 5. ENDPOINT PREDICT
# ==========================================


@app.post("/predict", response_model=PredictionResponse)
def predict(request: PredictionRequest, app_request: Request):

    if not request.url.strip():
        raise HTTPException(
            status_code=422,
            detail="L'URL ne peut pas être vide",
        )

    model = app_request.app.state.model

    if model is None:
        raise HTTPException(
            status_code=503,
            detail="Modèle indisponible",
        )

    try:
        result = predict_url(request.url, model)

        return PredictionResponse(
            prediction_id=next(prediction_counter),
            url=request.url,
            label=result["label"],
            proba_phishing=result["proba_phishing"],
            model_version=app_request.app.state.model_version,
            explanations=[],
        )

    except Exception as error:
        logger.exception("Erreur pendant la prédiction")

        raise HTTPException(
            status_code=500,
            detail="Erreur pendant la prédiction",
        ) from error
