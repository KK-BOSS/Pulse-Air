"""Custom exceptions and global error handlers."""
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.exceptions import HTTPException

from database.db import db
from utils.responses import error


class APIError(Exception):
    """Raise this anywhere in services/routes to return a clean JSON error."""

    def __init__(self, code: str, message: str, status: int = 400, details=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.details = details


def register_error_handlers(app) -> None:
    @app.errorhandler(APIError)
    def handle_api_error(exc: APIError):
        return error(exc.code, exc.message, exc.status, exc.details)

    @app.errorhandler(HTTPException)
    def handle_http_error(exc: HTTPException):
        code = (exc.name or "HTTP_ERROR").upper().replace(" ", "_")
        return error(code, exc.description or exc.name, exc.code or 500)

    @app.errorhandler(SQLAlchemyError)
    def handle_db_error(exc: SQLAlchemyError):
        db.session.rollback()
        app.logger.exception("Database error")
        return error("DATABASE_ERROR", "A database error occurred.", 500)

    @app.errorhandler(Exception)
    def handle_unexpected_error(exc: Exception):
        app.logger.exception("Unexpected error")
        return error("INTERNAL_ERROR", "An unexpected error occurred.", 500)