"""Ingestion statistics endpoint."""
from flask import Blueprint

from services import stats_service
from utils.responses import success

ingestion_bp = Blueprint("ingestion", __name__)


@ingestion_bp.get("/ingestion/stats")
def ingestion_stats():
    """GET /api/ingestion/stats - received, stored and rejected counts."""
    return success(stats_service.get_ingestion_stats(), "Ingestion statistics.")