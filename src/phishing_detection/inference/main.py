import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import Engine, select
from sqlalchemy.exc import SQLAlchemyError

from phishing_detection.db import create_tables, feedback_table, get_engine, predictions_table
from phishing_detection.features import FEATURE_VERSION
from phishing_detection.inference.explain import explain_prediction
from phishing_detection.inference.model import (
    PHISHING_THRESHOLD,
    load_champion_model,
    predict_url,
)

logger = logging.getLogger(__name__)

HISTORY_DEFAULT_LIMIT = 20
HISTORY_MAX_LIMIT = 100


# ==========================================
# 1. CHARGEMENT DU MODÈLE ET DE LA BASE AU DÉMARRAGE
# ==========================================


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.model = None
    app.state.model_version = None
    app.state.engine = None

    try:
        model, version = load_champion_model()

        app.state.model = model
        app.state.model_version = version

        logger.info("Modèle champion chargé : version %s", version)

    except Exception:
        logger.exception("Impossible de charger le modèle champion")

    # Tables predictions et feedback (contrat C6), créées si elles n'existent pas.
    # Sans base, /predict répond quand même (prediction_id à null) ; /history et
    # /feedback renvoient 503.
    try:
        engine = get_engine()
        create_tables(engine)
        app.state.engine = engine

        logger.info("Base de données prête")

    except Exception:
        logger.exception("Base de données indisponible")

    yield

    if app.state.engine is not None:
        app.state.engine.dispose()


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
    # null seulement si la base est indisponible : la prédiction n'a pas pu être enregistrée
    prediction_id: int | None
    url: str
    label: Literal["phishing", "legitimate"]
    proba_phishing: float = Field(ge=0.0, le=1.0)
    model_version: str
    explanations: list[Explanation] = Field(default_factory=list)


class HistoryItem(PredictionResponse):
    created_at: datetime


class FeedbackRequest(BaseModel):
    prediction_id: int
    correct: bool


class FeedbackResponse(BaseModel):
    feedback_id: int
    prediction_id: int
    correct: bool


def require_engine(app_request: Request) -> Engine:
    engine = app_request.app.state.engine

    if engine is None:
        raise HTTPException(
            status_code=503,
            detail="Base de données indisponible",
        )

    return engine


def save_prediction(engine: Engine | None, url: str, result: dict, model_version: str):
    """Enregistre la prédiction (TICKET-47) et renvoie son id, ou None si la base échoue."""

    if engine is None:
        return None

    try:
        with engine.begin() as connection:
            inserted = connection.execute(
                predictions_table.insert()
                .values(
                    url=url,
                    features=result["features"],
                    label=result["label"],
                    proba_phishing=result["proba_phishing"],
                    model_version=model_version,
                )
                .returning(predictions_table.c.id)
            )
            return inserted.scalar_one()

    except SQLAlchemyError:
        logger.exception("Impossible d'enregistrer la prédiction")
        return None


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
        "feature_version": FEATURE_VERSION,
        "phishing_threshold": PHISHING_THRESHOLD,  # proba à partir de laquelle on dit phishing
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

    except Exception as error:
        logger.exception("Erreur pendant la prédiction")

        raise HTTPException(
            status_code=500,
            detail="Erreur pendant la prédiction",
        ) from error

    model_version = app_request.app.state.model_version

    # Les explications ne doivent jamais faire échouer une prédiction (TICKET-72).
    try:
        explanations = explain_prediction(model, result["features"], result["label"])
    except Exception:
        logger.exception("Impossible de calculer les explications")
        explanations = []

    return PredictionResponse(
        prediction_id=save_prediction(
            app_request.app.state.engine, request.url, result, model_version
        ),
        url=request.url,
        label=result["label"],
        proba_phishing=result["proba_phishing"],
        model_version=model_version,
        explanations=explanations,
    )


# ==========================================
# 6. ENDPOINT HISTORY (TICKET-74)
# ==========================================


@app.get("/history", response_model=list[HistoryItem])
def history(
    app_request: Request,
    limit: int = Query(HISTORY_DEFAULT_LIMIT, ge=1, le=HISTORY_MAX_LIMIT),
):
    """Les dernières prédictions, de la plus récente à la plus ancienne."""

    engine = require_engine(app_request)
    query = select(predictions_table).order_by(predictions_table.c.id.desc()).limit(limit)

    with engine.connect() as connection:
        rows = connection.execute(query).mappings().all()

    return [
        HistoryItem(
            prediction_id=row["id"],
            url=row["url"],
            label=row["label"],
            proba_phishing=row["proba_phishing"],
            model_version=row["model_version"],
            explanations=[],  # non enregistrées : seul /predict les renvoie
            created_at=row["created_at"],
        )
        for row in rows
    ]


# ==========================================
# 7. ENDPOINT FEEDBACK (TICKET-74)
# ==========================================


@app.post("/feedback", response_model=FeedbackResponse, status_code=201)
def feedback(request: FeedbackRequest, app_request: Request):
    """Enregistre si la prédiction était juste (bouton « le modèle s'est trompé »)."""

    engine = require_engine(app_request)

    with engine.begin() as connection:
        exists = connection.execute(
            select(predictions_table.c.id).where(predictions_table.c.id == request.prediction_id)
        ).first()

        if exists is None:
            raise HTTPException(
                status_code=404,
                detail="Prédiction introuvable",
            )

        feedback_id = connection.execute(
            feedback_table.insert()
            .values(prediction_id=request.prediction_id, correct=request.correct)
            .returning(feedback_table.c.id)
        ).scalar_one()

    return FeedbackResponse(
        feedback_id=feedback_id,
        prediction_id=request.prediction_id,
        correct=request.correct,
    )
