"""PinFetch Flask application factory."""

import logging
from datetime import datetime
from flask import Flask, Response, jsonify, request

from pinfetch.config import Config
from pinfetch.services.updater import start_background_updater, update_ytdlp_if_needed
from pinfetch.utils.security import CsrfManager

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


def create_app(config_class=Config, run_updater: bool = True) -> Flask:
    """Create and configure the PinFetch Flask application."""
    if run_updater:
        # Check yt-dlp updates before importing extractor so new releases take effect immediately
        update_ytdlp_if_needed()

    from pinfetch.routes.api import create_api_blueprint
    from pinfetch.routes.web import web_bp

    app = Flask(
        __name__,
        static_folder=config_class.STATIC_DIR,
        template_folder=config_class.TEMPLATES_DIR,
    )
    app.config.from_object(config_class)
    app.extensions["csrf_manager"] = CsrfManager(app.config["SECRET_KEY"])

    @app.context_processor
    def inject_site_globals():
        return {
            "contact_email": app.config["CONTACT_EMAIL"],
            "current_year": datetime.now().year,
        }

    @app.after_request
    def apply_security_headers(response: Response) -> Response:
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' https://pagead2.googlesyndication.com https://partner.googleadservices.com; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdn.jsdelivr.net; "
            "font-src 'self' https://fonts.gstatic.com; "
            "img-src 'self' data: https://*.pinimg.com https://*.pinterest.com; "
            "media-src 'self' blob: https://*.pinimg.com https://*.pinterest.com; "
            "connect-src 'self'; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "object-src 'none';",
        )
        if request.is_secure or request.headers.get("X-Forwarded-Proto", "").lower() == "https":
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response

    @app.errorhandler(413)
    def request_too_large(_err):
        if request.path.startswith("/api"):
            return jsonify({"success": False, "error": "Request payload is too large."}), 413
        return "Request payload is too large.", 413

    @app.errorhandler(404)
    def not_found(_err):
        if request.path.startswith("/api"):
            return jsonify({"success": False, "error": "Endpoint not found."}), 404
        return "Page not found.", 404

    app.register_blueprint(web_bp)
    app.register_blueprint(create_api_blueprint("api"), url_prefix="/api")
    app.register_blueprint(create_api_blueprint("api_v1"), url_prefix="/api/v1")

    if run_updater:
        start_background_updater()

    return app
