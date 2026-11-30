"""Web UI & Legal Page Blueprint."""

from flask import Blueprint, Response, current_app, render_template, request, send_from_directory

from pinfetch.config import Config
from pinfetch.services.takedown import record_takedown_request
from pinfetch.utils.rate_limiter import get_client_ip, rate_limiter
from pinfetch.utils.security import CsrfManager, is_same_origin

web_bp = Blueprint("web", __name__)


def _csrf() -> CsrfManager:
    return current_app.extensions["csrf_manager"]


@web_bp.route("/")
def index():
    """Render the main mobile-friendly web application."""
    return render_template("index.html")


@web_bp.route("/privacy")
def privacy():
    """Privacy Policy page."""
    return render_template("privacy.html")


@web_bp.route("/terms")
def terms():
    """Terms of Use page."""
    return render_template("terms.html")


@web_bp.route("/takedown", methods=["GET", "POST"])
def takedown():
    """DMCA Takedown request page with rate limiting, CSRF token, and same-origin check."""
    if request.method == "POST":
        max_reqs, window_s = Config.RATE_LIMIT_TAKEDOWN
        allowed, _, retry_after = rate_limiter.is_allowed(
            "takedown", get_client_ip(), max_reqs, window_s
        )
        if not allowed:
            return Response(
                f"Too many takedown submissions. Please wait {retry_after} seconds.",
                status=429,
                mimetype="text/plain",
                headers={"Retry-After": str(retry_after)},
            )

        origin = request.headers.get("Origin") or request.headers.get("Referer")
        if not is_same_origin(origin, request.host):
            return "Cross-site form submission rejected.", 403

        form = request.form
        if not _csrf().verify(form.get("csrf_token", "")):
            return "Invalid or expired CSRF token. Please reload the page and try again.", 403

        record_takedown_request(
            name=form.get("name", ""),
            email=form.get("email", ""),
            pin_url=form.get("pin_url", ""),
            reason=form.get("reason", ""),
            client_ip=get_client_ip(),
        )
        return render_template("takedown.html", submitted=True, csrf_token="")

    return render_template("takedown.html", submitted=False, csrf_token=_csrf().generate("takedown"))


@web_bp.route("/manifest.json")
def manifest():
    """PWA Web App Manifest."""
    return send_from_directory(Config.STATIC_DIR, "manifest.json", mimetype="application/manifest+json")


@web_bp.route("/sw.js")
def service_worker():
    """PWA Service Worker file."""
    response = send_from_directory(Config.STATIC_DIR, "sw.js", mimetype="application/javascript")
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response
