"""Health check endpoint."""
from datetime import datetime, timezone

from flask import Blueprint
from sqlalchemy import text

from database.db import db, to_iso
from utils.responses import success

health_bp = Blueprint("health", __name__)


@health_bp.get("/health")
def health_check():
    """GET /api/health - is the backend (and its database) running?"""
    db.session.execute(text("SELECT 1"))
    return success(
        {
            "status": "ok",
            "database": "connected",
            "server_time": to_iso(datetime.now(timezone.utc)),
        },
        "Backend is running.",
    )
