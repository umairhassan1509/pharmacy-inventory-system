import os
from flask import Flask, jsonify, send_from_directory
from sqlalchemy.exc import IntegrityError, OperationalError
from werkzeug.exceptions import HTTPException
from .config import Config
from .extensions import csrf, db, limiter, migrate


def create_app(test_config=None):
    app = Flask(
        __name__, static_folder="../../frontend/dist", static_url_path="/assets-static"
    )
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
    if not app.config["SECRET_KEY"]:
        raise RuntimeError(
            "Set SECRET_KEY to a long random value before starting the application."
        )
    if app.config["TRUST_PROXY"]:
        from werkzeug.middleware.proxy_fix import ProxyFix

        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
    db.init_app(app)
    migrate.init_app(app, db, render_as_batch=True)
    csrf.init_app(app)
    limiter.init_app(app)
    from .security import load_user

    app.before_request(load_user)
    from .auth import auth
    from .admin import admin
    from .inventory import inventory
    from .registry import registry
    from .reports import reports
    from .sales import sales

    for blueprint in (auth, admin, inventory, registry, reports, sales):
        app.register_blueprint(blueprint)
    from .cli import register_commands

    register_commands(app)

    @app.get("/api/health")
    def health():
        db.session.execute(db.text("SELECT 1"))
        try:
            if app.config.get("RATELIMIT_ENABLED", True) and not limiter.storage.check():
                return jsonify(status="unavailable", dependency="rate limiter"), 503
        except Exception:
            app.logger.exception("Rate limiter storage unavailable")
            return jsonify(status="unavailable", dependency="rate limiter"), 503
        return jsonify(status="ok")

    @app.errorhandler(HTTPException)
    def http_error(error):
        db.session.rollback()
        return jsonify(error=error.description), error.code

    @app.errorhandler(IntegrityError)
    def conflict(error):
        db.session.rollback()
        return (
            jsonify(
                error="Record already exists or the request conflicts with saved data. Refresh and try again."
            ),
            409,
        )

    @app.errorhandler(OperationalError)
    def database_unavailable(error):
        db.session.rollback()
        app.logger.exception("Database operation failed")
        return (
            jsonify(
                error="Database is temporarily unavailable. Retry with the same request."
            ),
            503,
        )

    @app.after_request
    def headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        )
        if app.config["SESSION_COOKIE_SECURE"]:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        from flask import request

        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/")
    @app.get("/<path:path>")
    def frontend(path="index.html"):
        if path.startswith("api/"):
            from flask import abort

            abort(404)
        if os.path.isfile(os.path.join(app.static_folder, path)):
            options = {"mimetype": "image/webp"} if path == "pharmacy-logo.webp" else {}
            return send_from_directory(app.static_folder, path, **options)
        return send_from_directory(app.static_folder, "index.html")

    return app
