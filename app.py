"""
Flask Application for Pinterest Video Downloader
Compatible across desktop, tablet, and mobile devices (iOS, Android, etc.)
"""

import os
import re
import json
import time
import uuid
import secrets
import mimetypes
import logging
import subprocess
import threading
from collections import defaultdict, deque
from datetime import datetime, timezone
from functools import wraps
from urllib.parse import unquote
import requests
from requests.adapters import HTTPAdapter

_download_session = requests.Session()
_download_adapter = HTTPAdapter(pool_connections=10, pool_maxsize=20)
_download_session.mount("https://", _download_adapter)
_download_session.mount("http://", _download_adapter)
from flask import (
    Flask,
    render_template,
    request,
    jsonify,
    Response,
    send_from_directory,
    stream_with_context,
)
from werkzeug.exceptions import HTTPException
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

from updater import get_installed_version, start_background_updater, update_ytdlp_if_needed

# Check for yt-dlp updates before importing extractor so new releases take effect immediately
update_ytdlp_if_needed()

from extractor import extract_pinterest_media, clean_pinterest_url
from security import validate_pinterest_url

start_background_updater()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
TAKEDOWN_LOG_PATH = os.path.join(BASE_DIR, "takedown_requests.jsonl")

CONTACT_EMAIL = os.environ.get("CONTACT_EMAIL", "contact@pinfetch.app")

app = Flask(__name__, static_folder=STATIC_DIR, template_folder=TEMPLATES_DIR)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
# Cap request body size at 64 KB to prevent large-payload DoS
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024
# Secure cookie defaults
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = bool(os.environ.get("RENDER"))

_csrf_serializer = URLSafeTimedSerializer(app.config["SECRET_KEY"], salt="pinfetch-csrf")
# Cap concurrent ffmpeg remux/transcode processes to prevent CPU/RAM exhaustion
_FFMPEG_SEMAPHORE = threading.Semaphore(4)


@app.after_request
def apply_security_headers(response: Response) -> Response:
    """Attach standard HTTP security headers to every response."""
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://pagead2.googlesyndication.com https://partner.googleadservices.com; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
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


# ---------------------------------------------------------------------------
# Thread-safe Sliding Window Rate Limiter
# ---------------------------------------------------------------------------
class SlidingWindowRateLimiter:
    """In-memory per-IP sliding window rate limiter to prevent server overload."""

    _MAX_TRACKED_IPS = 10000

    def __init__(self):
        self._buckets: dict[str, dict[str, deque]] = defaultdict(lambda: defaultdict(deque))
        self._lock = threading.Lock()

    def is_allowed(self, bucket: str, client_ip: str, max_requests: int, window_seconds: int) -> tuple[bool, int, int]:
        """
        Check if request is within rate limit.
        Returns (allowed, remaining, retry_after_seconds).
        """
        now = time.monotonic()
        cutoff = now - window_seconds

        with self._lock:
            bucket_map = self._buckets[bucket]
            # Evict stale entries if spoofed headers grow the map
            if len(bucket_map) >= self._MAX_TRACKED_IPS and client_ip not in bucket_map:
                stale_ips = [ip for ip, dq in bucket_map.items() if not dq or dq[-1] <= cutoff]
                for ip in stale_ips:
                    del bucket_map[ip]
                if len(bucket_map) >= self._MAX_TRACKED_IPS:
                    bucket_map.pop(next(iter(bucket_map)))

            timestamps = bucket_map[client_ip]
            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()

            if len(timestamps) >= max_requests:
                retry_after = max(1, int(timestamps[0] + window_seconds - now) + 1)
                return False, 0, retry_after

            timestamps.append(now)
            remaining = max_requests - len(timestamps)
            return True, remaining, 0


rate_limiter = SlidingWindowRateLimiter()
_takedown_lock = threading.Lock()


def get_client_ip() -> str:
    """Resolve client IP address, accounting for reverse proxies."""
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    if forwarded:
        return forwarded
    real_ip = request.headers.get("X-Real-IP", "").strip()
    if real_ip:
        return real_ip
    return request.remote_addr or "unknown"


def rate_limit(bucket: str, max_requests: int, window_seconds: int, json_response: bool = True):
    """Decorator enforcing per-IP sliding window rate limiting."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            client_ip = get_client_ip()
            allowed, remaining, retry_after = rate_limiter.is_allowed(
                bucket, client_ip, max_requests, window_seconds
            )
            if not allowed:
                logger.warning(f"Rate limit exceeded for {client_ip} on bucket '{bucket}'")
                msg = f"Too many requests. Please wait {retry_after} seconds before trying again."
                if json_response:
                    resp = jsonify({"success": False, "error": msg, "retry_after": retry_after})
                    resp.status_code = 429
                else:
                    resp = Response(msg, status=429, mimetype="text/plain")
                resp.headers["Retry-After"] = str(retry_after)
                resp.headers["X-RateLimit-Limit"] = str(max_requests)
                resp.headers["X-RateLimit-Remaining"] = "0"
                return resp

            result = fn(*args, **kwargs)
            if isinstance(result, Response):
                result.headers["X-RateLimit-Limit"] = str(max_requests)
                result.headers["X-RateLimit-Remaining"] = str(remaining)
            return result
        return wrapper
    return decorator


@app.context_processor
def inject_site_globals():
    """Make contact email and site metadata available to all templates."""
    return {
        "contact_email": CONTACT_EMAIL,
        "current_year": datetime.now().year,
    }

# Sample working pins for 1-click testing
SAMPLE_PINS = [
    {
        "title": "Origami Paper Craft Video",
        "url": "https://www.pinterest.com/pin/664281013778109217/",
        "label": "Origami Craft (1080p Video)"
    },
    {
        "title": "Cool Kitchen Gadgets",
        "url": "https://www.pinterest.com/pin/1084663891475263837/",
        "label": "Kitchen Gadgets (HD Video)"
    },
    {
        "title": "Norse Goddess Digital Art",
        "url": "https://www.pinterest.com/pin/7036943152646399/",
        "label": "Digital Art (Original HD Image)"
    }
]


def sanitize_filename(filename: str) -> str:
    """Make filename ASCII-safe for HTTP Content-Disposition headers."""
    import unicodedata
    ascii_name = unicodedata.normalize("NFKD", filename or "").encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r'[\\/*?:"<>|]', "", ascii_name)
    cleaned = re.sub(r'\s+', "_", cleaned).strip("._")
    if not cleaned:
        cleaned = "pinterest_video"
    return cleaned[:80]


@app.route("/")
def index():
    """Render the main mobile-friendly web application."""
    return render_template("index.html")


@app.route("/api/sample")
def get_sample():
    """Return sample pins for 1-click test."""
    return jsonify({"samples": SAMPLE_PINS})


@app.route("/api/extract", methods=["POST"])
@rate_limit("extract", max_requests=15, window_seconds=60, json_response=True)
def api_extract():
    """Extract metadata and formats for a Pinterest URL."""
    try:
        data = request.get_json(silent=True) or {}
        raw_url = data.get("url", "").strip()

        if not raw_url:
            return jsonify({"success": False, "error": "Please enter a valid Pinterest URL."}), 400

        # Strict SSRF & Pinterest domain validation
        ok, validated = validate_pinterest_url(raw_url, allow_pin_it=True, resolve_dns=True)
        if not ok:
            return jsonify({
                "success": False,
                "error": "Please enter a valid Pinterest URL (e.g. https://pinterest.com/pin/... or https://pin.it/...)."
            }), 400

        result = extract_pinterest_media(validated)
        if not result.get("success"):
            return jsonify(result), 400

        return jsonify(result)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in api_extract: {e}", exc_info=True)
        return jsonify({
            "success": False,
            "error": "An error occurred while fetching video details. Please try again."
        }), 500


@app.route("/api/download")
@rate_limit("download", max_requests=30, window_seconds=60, json_response=False)
def api_download():
    """
    Stream video/image file from Pinterest to client as a downloadable file.
    Guarantees videos are downloaded in .mp4 format.
    Supports HTTP Range requests and on-the-fly HLS remuxing.
    """
    target_url = request.args.get("url", "").strip()
    audio_url = request.args.get("audio_url", "").strip()
    custom_title = request.args.get("title", "pinterest_video").strip()
    media_type = request.args.get("type", "video").strip()
    is_inline = request.args.get("inline") == "1"
    disposition_type = "inline" if is_inline else "attachment"

    if not target_url:
        return "Missing url parameter", 400

    # Strict SSRF validation: only HTTPS URLs on official Pinterest/pinimg domains with public IPs
    ok_target, target_checked = validate_pinterest_url(
        target_url, allow_pin_it=False, require_https=True, resolve_dns=True
    )
    if not ok_target:
        return "Invalid download URL origin", 403
    target_url = target_checked

    if audio_url:
        ok_audio, audio_checked = validate_pinterest_url(
            audio_url, allow_pin_it=False, require_https=True, resolve_dns=True
        )
        audio_url = audio_checked if ok_audio else ""

    safe_title = sanitize_filename(custom_title)
    is_image = (media_type == "image") or any(target_url.lower().endswith(x) for x in ['.jpg', '.jpeg', '.png', '.webp', '.gif'])
    if is_image:
        if ".png" in target_url.lower():
            img_ext = "png"
            content_type = "image/png"
        elif ".webp" in target_url.lower():
            img_ext = "webp"
            content_type = "image/webp"
        else:
            img_ext = "jpg"
            content_type = "image/jpeg"
        filename = f"{safe_title}.{img_ext}"
    else:
        filename = f"{safe_title}.mp4"
        content_type = "video/mp4"

    # Case 1: Video stream is an HLS .m3u8 playlist -> remux to MP4 on-the-fly using ffmpeg
    if not is_image and ".m3u8" in target_url:
        try:
            ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
            if audio_url:
                cmd = [
                    "ffmpeg", "-y",
                    "-protocol_whitelist", "https,tls,tcp",
                    "-rw_timeout", "15000000",
                    "-user_agent", ua,
                    "-headers", "Referer: https://www.pinterest.com/\r\n",
                    "-i", target_url,
                    "-user_agent", ua,
                    "-headers", "Referer: https://www.pinterest.com/\r\n",
                    "-i", audio_url,
                    "-map", "0:v:0",
                    "-map", "1:a:0?",
                    "-c:v", "copy",
                    "-c:a", "aac",
                    "-b:a", "128k",
                    "-movflags", "frag_keyframe+empty_moov+default_base_moof",
                    "-f", "mp4",
                    "pipe:1"
                ]
            else:
                cmd = [
                    "ffmpeg", "-y",
                    "-protocol_whitelist", "https,tls,tcp",
                    "-rw_timeout", "15000000",
                    "-user_agent", ua,
                    "-headers", "Referer: https://www.pinterest.com/\r\n",
                    "-i", target_url,
                    "-map", "0:v:0",
                    "-map", "0:a:0?",
                    "-c:v", "copy",
                    "-c:a", "aac",
                    "-b:a", "128k",
                    "-movflags", "frag_keyframe+empty_moov+default_base_moof",
                    "-f", "mp4",
                    "pipe:1"
                ]
            if not _FFMPEG_SEMAPHORE.acquire(blocking=False):
                return "Server is busy processing other videos. Please try again in a few seconds.", 503

            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=10**6
            )

            def generate_hls_mp4():
                try:
                    while True:
                        data = proc.stdout.read(64 * 1024)
                        if not data:
                            break
                        yield data
                finally:
                    proc.terminate()
                    try:
                        proc.wait(timeout=2)
                    except Exception:
                        pass
                    _FFMPEG_SEMAPHORE.release()

            return Response(
                stream_with_context(generate_hls_mp4()),
                mimetype="video/mp4",
                headers={
                    "Content-Disposition": f'{disposition_type}; filename="{filename}"',
                    "Content-Type": "video/mp4",
                    "Cache-Control": "public, max-age=3600",
                }
            )
        except Exception as e:
            logger.error(f"HLS to MP4 remux error: {e}")
            return "Error converting video to MP4.", 500

    # Case 2: Direct file stream (MP4 video or JPG image)
    req_headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ),
        "Referer": "https://www.pinterest.com/",
    }

    # Pass client Range header if provided
    client_range = request.headers.get("Range")
    if client_range:
        req_headers["Range"] = client_range

    try:
        remote_resp = _download_session.get(
            target_url, headers=req_headers, stream=True, timeout=20, allow_redirects=False
        )
        if remote_resp.is_redirect and remote_resp.headers.get("Location"):
            redir_url = remote_resp.headers["Location"]
            ok_redir, redir_checked = validate_pinterest_url(
                redir_url, allow_pin_it=False, require_https=True, resolve_dns=True
            )
            if not ok_redir:
                remote_resp.close()
                return "Invalid redirect target", 403
            remote_resp.close()
            remote_resp = _download_session.get(
                redir_checked, headers=req_headers, stream=True, timeout=20, allow_redirects=False
            )

        # Build response headers
        resp_headers = {
            "Content-Disposition": f'{disposition_type}; filename="{filename}"',
            "Accept-Ranges": "bytes",
            "Cache-Control": "public, max-age=3600",
            "Content-Type": content_type
        }

        # Content-Length and Range
        if "Content-Length" in remote_resp.headers:
            resp_headers["Content-Length"] = remote_resp.headers["Content-Length"]
        if "Content-Range" in remote_resp.headers:
            resp_headers["Content-Range"] = remote_resp.headers["Content-Range"]

        status_code = remote_resp.status_code if remote_resp.status_code in [200, 206] else 200

        def generate():
            try:
                for chunk in remote_resp.iter_content(chunk_size=64 * 1024):
                    if chunk:
                        yield chunk
            finally:
                remote_resp.close()

        return Response(
            stream_with_context(generate()),
            status=status_code,
            headers=resp_headers
        )
    except Exception as e:
        logger.error(f"Download stream error: {e}")
        return "Error downloading file.", 500


@app.route("/api/audio")
@rate_limit("audio", max_requests=10, window_seconds=60, json_response=False)
def api_audio():
    """
    Extract audio track from video stream on-the-fly using ffmpeg as an MP3.
    """
    video_url = request.args.get("url", "").strip()
    title = request.args.get("title", "pinterest_audio").strip()

    if not video_url:
        return "Missing video url", 400

    ok_audio, video_url_checked = validate_pinterest_url(
        video_url, allow_pin_it=False, require_https=True, resolve_dns=True
    )
    if not ok_audio:
        return "Invalid audio URL origin", 403

    safe_title = sanitize_filename(title)
    filename = f"{safe_title}.mp3"

    try:
        # ffmpeg command to extract MP3 to stdout pipe (restricted to HTTPS protocols)
        cmd = [
            "ffmpeg",
            "-y",
            "-protocol_whitelist", "https,tls,tcp",
            "-rw_timeout", "15000000",
            "-user_agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            "-headers", "Referer: https://www.pinterest.com/\r\n",
            "-i", video_url_checked,
            "-vn",
            "-acodec", "libmp3lame",
            "-q:a", "2",
            "-f", "mp3",
            "pipe:1"
        ]

        if not _FFMPEG_SEMAPHORE.acquire(blocking=False):
            return "Server is busy processing other audio requests. Please try again in a few seconds.", 503

        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=10**6
        )

        def generate_audio():
            try:
                while True:
                    data = proc.stdout.read(64 * 1024)
                    if not data:
                        break
                    yield data
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except Exception:
                    pass
                _FFMPEG_SEMAPHORE.release()

        return Response(
            stream_with_context(generate_audio()),
            mimetype="audio/mpeg",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-cache",
            }
        )
    except Exception as e:
        logger.error(f"Audio extraction error: {e}")
        return "Error extracting audio.", 500


@app.route("/manifest.json")
def manifest():
    """PWA Web App Manifest."""
    return send_from_directory(STATIC_DIR, "manifest.json", mimetype="application/manifest+json")


@app.route("/sw.js")
def service_worker():
    """PWA Service Worker file."""
    response = send_from_directory(STATIC_DIR, "sw.js", mimetype="application/javascript")
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.route("/api/health")
def health():
    """Health check endpoint."""
    return jsonify({
        "status": "ok",
        "app": "PinFetch",
        "version": "2.0.0",
        "yt_dlp_version": get_installed_version(),
    })


@app.route("/privacy")
def privacy():
    """Privacy Policy page."""
    return render_template("privacy.html")


@app.route("/terms")
def terms():
    """Terms of Use page."""
    return render_template("terms.html")


@app.route("/takedown", methods=["GET", "POST"])
def takedown():
    """Takedown request page with rate limiting, CSRF token verification, and same-origin check."""
    if request.method == "POST":
        # Rate-limit takedown submissions (5 per 10 minutes per IP)
        allowed, _, retry_after = rate_limiter.is_allowed("takedown", get_client_ip(), 5, 600)
        if not allowed:
            return Response(
                f"Too many takedown submissions. Please wait {retry_after} seconds.",
                status=429,
                mimetype="text/plain",
                headers={"Retry-After": str(retry_after)},
            )

        # Verify Origin/Referer host matches request host when present
        origin = request.headers.get("Origin") or request.headers.get("Referer")
        if origin:
            from urllib.parse import urlparse
            origin_host = urlparse(origin).netloc.lower()
            req_host = (request.host or "").lower()
            if origin_host and req_host and origin_host != req_host:
                return "Cross-site form submission rejected.", 403

        # Verify signed CSRF token (valid for 2 hours)
        form = request.form
        token = form.get("csrf_token", "")
        try:
            _csrf_serializer.loads(token, max_age=7200)
        except (BadSignature, SignatureExpired):
            return "Invalid or expired CSRF token. Please reload the page and try again.", 403

        entry = {
            "id": str(uuid.uuid4()),
            "submitted_at": datetime.now(timezone.utc).isoformat(),
            "name": form.get("name", "").strip()[:100],
            "email": form.get("email", "").strip()[:200],
            "pin_url": form.get("pin_url", "").strip()[:500],
            "reason": form.get("reason", "").strip()[:2000],
            "ip": get_client_ip(),
        }
        with _takedown_lock:
            with open(TAKEDOWN_LOG_PATH, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
        logger.info(f"Takedown request submitted: id={entry['id']} pin_url={entry['pin_url']}")
        return render_template("takedown.html", submitted=True, csrf_token="")

    csrf_token = _csrf_serializer.dumps("takedown")
    return render_template("takedown.html", submitted=False, csrf_token=csrf_token)


if __name__ == "__main__":
    import socket
    port = int(os.environ.get("PORT", 5000))

    # Discover host IP addresses
    wifi_ips = []
    vpn_ips = []
    try:
        hostname = socket.gethostname()
        for ip in socket.gethostbyname_ex(hostname)[2]:
            if ip.startswith("192.168.") and not ip.startswith("192.168.56."):
                wifi_ips.append(ip)
            elif ip.startswith("10."):
                vpn_ips.append(ip)
    except Exception:
        pass

    print(f"\n=======================================================")
    print(f" PinFetch - Pinterest Video & Image Downloader")
    print(f"=======================================================")
    print(f" [PC / Laptop]:          http://localhost:{port}")
    if wifi_ips:
        for ip in wifi_ips:
            print(f" [Phone / Tablet Wi-Fi]: http://{ip}:{port}")
    if vpn_ips:
        print(f"\n ⚠️ VPN Detected ({', '.join(vpn_ips)}):")
        print(f" If your phone cannot connect, enable 'Allow LAN' in your")
        print(f" VPN app, or temporarily pause the VPN so local devices connect.")
    print(f"=======================================================\n")
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
