"""Pulse Air backend - application factory and entry point."""
from flask import Flask
from flask_cors import CORS

from config import Config
from database.db import init_db
from routes import register_blueprints
from utils.errors import register_error_handlers


def create_app(config_class=Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Only the frontend origins listed in CORS_ORIGINS may call the API.
    CORS(app, resources={r"/api/*": {"origins": config_class.CORS_ORIGINS}})

    init_db(app)
    register_blueprints(app)
    register_error_handlers(app)
    return app


app = create_app()

if __name__ == "__main__":
    app.run(host=Config.HOST, port=Config.PORT, debug=Config.DEBUG)