"""MAEVON — personal AI knowledge assistant. Created by Mohib Ullah."""
from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from urllib.parse import urlparse

from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException

from .config import default_config, load_dotenv
from .db import close_db, init_db
from .utils import redact

__version__ = "1.0.0"


class _RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(str(record.msg))
        if record.args:
            args = record.args if isinstance(record.args, tuple) else (record.args,)
            record.args = tuple(
                redact(a) if isinstance(a, str) else a for a in args
            )
        return True


def _setup_logging(log_dir) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger("maevon")
    root.setLevel(logging.INFO)

    fmt = logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s"
    )

    for handler in list(root.handlers):
        if getattr(handler, "_maevon", False):
            root.removeHandler(handler)
            handler.close()

    handlers = [
        RotatingFileHandler(
            log_dir / "maevon.log",
            maxBytes=1_000_000,
            backupCount=3,
            encoding="utf-8",
        ),
        logging.StreamHandler(),
    ]

    for handler in handlers:
        handler.setFormatter(fmt)
        handler.addFilter(_RedactFilter())
        handler._maevon = True
        root.addHandler(handler)

    logging.getLogger("urllib3").setLevel(logging.WARNING)


def create_app(overrides: dict | None = None) -> Flask:
    load_dotenv()

    app = Flask(
        __name__,
        static_folder="static",
        template_folder="templates",
    )

    app.config.update(default_config())

    if overrides:
        app.config.update(overrides)

        if "DATA_DIR" in overrides:
            data_dir = overrides["DATA_DIR"]
            for key, sub in (
                ("DB_PATH", "maevon.db"),
                ("UPLOAD_DIR", "uploads"),
                ("LOG_DIR", "logs"),
            ):
                if key not in overrides:
                    app.config[key] = data_dir / sub

    session_secret = os.environ.get("MAEVON_SESSION_SECRET")
    if not session_secret:
        raise RuntimeError(
            "MAEVON_SESSION_SECRET is missing from your .env file."
        )

    app.config["SECRET_KEY"] = session_secret
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = (
        os.environ.get("MAEVON_COOKIE_SECURE", "0") == "1"
    )

    for key in ("DATA_DIR", "UPLOAD_DIR", "LOG_DIR"):
        app.config[key].mkdir(parents=True, exist_ok=True)

    _setup_logging(app.config["LOG_DIR"])
    log = logging.getLogger("maevon")

    init_db(app.config["DB_PATH"])

    from .services.processing import recover_interrupted

    stuck = recover_interrupted(app.config["DB_PATH"])
    if stuck:
        log.warning(
            "%d document(s) were left processing by a previous run "
            "and were marked failed",
            stuck,
        )

    app.teardown_appcontext(close_db)

    from .routes import bp as api_bp
    from .routes.pages import pages
    from .auth import auth

    app.register_blueprint(api_bp)
    app.register_blueprint(pages)
    app.register_blueprint(auth)

    @app.before_request
    def _same_origin_guard():
        if (
            request.method in ("POST", "PUT", "PATCH", "DELETE")
            and request.path.startswith("/api/")
        ):
            origin = request.headers.get("Origin")
            if origin and urlparse(origin).netloc != request.host:
                return jsonify(
                    error={
                        "message": "Cross-site requests are not allowed.",
                        "code": "forbidden",
                    }
                ), 403

    @app.after_request
    def _headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        resp.headers.setdefault("Referrer-Policy", "same-origin")

        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"

        if resp.mimetype == "text/html":
            resp.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; "
                "style-src 'self' 'unsafe-inline'; "
                "font-src 'self'; img-src 'self' data:; "
                "connect-src 'self'; object-src 'none'; "
                "base-uri 'self'; form-action 'self'; "
                "frame-ancestors 'self'",
            )

        return resp

    @app.errorhandler(HTTPException)
    def _http_error(exc: HTTPException):
        if (
            request.path.startswith("/api/")
            or request.accept_mimetypes.best == "application/json"
        ):
            msg = {
                404: "That resource doesn't exist.",
                405: "That action isn't supported.",
                413: (
                    f"The upload is too large "
                    f"(limit {app.config['MAX_UPLOAD_MB']} MB per file)."
                ),
            }.get(exc.code, exc.description or "Request failed.")

            return jsonify(
                error={
                    "message": msg,
                    "code": (exc.name or "error").lower().replace(" ", "_"),
                }
            ), exc.code

        return exc

    @app.errorhandler(Exception)
    def _unexpected(exc: Exception):
        log.exception(
            "Unhandled error on %s %s",
            request.method,
            request.path,
        )
        return jsonify(
            error={
                "message": (
                    "Something went wrong on the server. "
                    "Details are in the server log."
                ),
                "code": "server_error",
            }
        ), 500

    return app