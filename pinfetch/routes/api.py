"""Scalable Versioned API Blueprint (/api/* and /api/v1/*)."""

import logging
from flask import Blueprint, jsonify, request
from werkzeug.exceptions import HTTPException

from pinfetch.config import Config
from pinfetch.services.extractor import extract_pinterest_media
from pinfetch.services.media_proxy import (
    stream_audio_as_mp3,
    stream_direct_cdn_file,
    stream_hls_as_mp4,
)
from pinfetch.services.updater import get_installed_version
from pinfetch.utils.rate_limiter import rate_limit
from pinfetch.utils.security import validate_pinterest_url

logger = logging.getLogger(__name__)

SAMPLE_PINS = [
    {
        "title": "Origami Paper Craft Video",
        "url": "https://www.pinterest.com/pin/664281013778109217/",
        "label": "Origami Craft (1080p Video)",
    },
    {
        "title": "Cool Kitchen Gadgets",
        "url": "https://www.pinterest.com/pin/1084663891475263837/",
        "label": "Kitchen Gadgets (HD Video)",
    },
    {
        "title": "Norse Goddess Digital Art",
        "url": "https://www.pinterest.com/pin/7036943152646399/",
        "label": "Digital Art (Original HD Image)",
    },
]


def create_api_blueprint(name: str = "api") -> Blueprint:
    """Factory creating an API Blueprint mountable at /api and /api/v1."""
    bp = Blueprint(name, __name__)

    @bp.route("/sample", methods=["GET"])
    def get_sample():
        """Return sample pins for 1-click testing."""
        return jsonify({"samples": SAMPLE_PINS})

    @bp.route("/health", methods=["GET"])
    def health():
        """Health check endpoint."""
        return jsonify({
            "status": "ok",
            "app": Config.APP_NAME,
            "version": Config.APP_VERSION,
            "yt_dlp_version": get_installed_version(),
        })

    @bp.route("/extract", methods=["POST"])
    @rate_limit("extract", *Config.RATE_LIMIT_EXTRACT, json_response=True)
    def api_extract():
        """Extract metadata and downloadable formats for a Pinterest URL."""
        try:
            data = request.get_json(silent=True) or {}
            raw_url = (data.get("url") or "").strip()

            if not raw_url:
                return jsonify({"success": False, "error": "Please enter a valid Pinterest URL."}), 400

            ok, validated_url = validate_pinterest_url(raw_url, allow_pin_it=True, resolve_dns=True)
            if not ok:
                return jsonify({
                    "success": False,
                    "error": "Please enter a valid Pinterest URL (e.g. https://pinterest.com/pin/... or https://pin.it/...).",
                }), 400

            result = extract_pinterest_media(validated_url)
            if not result.get("success"):
                return jsonify(result), 400
            return jsonify(result)
        except HTTPException:
            raise
        except Exception as exc:
            logger.error(f"Error in api_extract: {exc}", exc_info=True)
            return jsonify({
                "success": False,
                "error": "An error occurred while fetching media details. Please try again.",
            }), 500

    @bp.route("/download", methods=["GET"])
    @rate_limit("download", *Config.RATE_LIMIT_DOWNLOAD, json_response=False)
    def api_download():
        """Stream MP4/image or remux HLS .m3u8 (+ optional separate audio) to MP4."""
        target_url = request.args.get("url", "").strip()
        audio_url = request.args.get("audio_url", "").strip()
        title = request.args.get("title", "pinterest_video").strip()
        media_type = request.args.get("type", "video").strip()
        inline = request.args.get("inline") == "1"

        if not target_url:
            return "Missing url parameter", 400

        ok_target, target_checked = validate_pinterest_url(
            target_url, allow_pin_it=False, require_https=True, resolve_dns=True
        )
        if not ok_target:
            return "Invalid download URL origin", 403

        if audio_url:
            ok_audio, audio_checked = validate_pinterest_url(
                audio_url, allow_pin_it=False, require_https=True, resolve_dns=True
            )
            audio_url = audio_checked if ok_audio else ""

        is_image = (media_type == "image") or any(
            target_checked.lower().endswith(ext) for ext in (".jpg", ".jpeg", ".png", ".webp", ".gif")
        )
        if not is_image and ".m3u8" in target_checked:
            return stream_hls_as_mp4(target_checked, audio_url, title, inline=inline)

        return stream_direct_cdn_file(
            target_checked,
            title=title,
            media_type=media_type,
            inline=inline,
            client_range=request.headers.get("Range"),
        )

    @bp.route("/audio", methods=["GET"])
    @rate_limit("audio", *Config.RATE_LIMIT_AUDIO, json_response=False)
    def api_audio():
        """Extract audio track from a validated Pinterest video stream as MP3."""
        video_url = request.args.get("url", "").strip()
        title = request.args.get("title", "pinterest_audio").strip()

        if not video_url:
            return "Missing video url", 400

        ok_audio, video_url_checked = validate_pinterest_url(
            video_url, allow_pin_it=False, require_https=True, resolve_dns=True
        )
        if not ok_audio:
            return "Invalid audio URL origin", 403

        return stream_audio_as_mp3(video_url_checked, title)

    return bp
