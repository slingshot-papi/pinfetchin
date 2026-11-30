"""Centralized environment configuration for PinFetch."""

import os
import secrets


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() not in ("0", "false", "no", "off")


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, str(default)))
    except ValueError:
        return default


class Config:
    """Application settings loaded from environment variables with safe defaults."""

    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    STATIC_DIR = os.path.join(BASE_DIR, "static")
    TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
    TAKEDOWN_LOG_PATH = os.environ.get(
        "TAKEDOWN_LOG_PATH", os.path.join(BASE_DIR, "takedown_requests.jsonl")
    )

    APP_NAME = "PinFetch"
    APP_VERSION = "2.1.0"
    PORT = _env_int("PORT", 5000)
    CONTACT_EMAIL = os.environ.get("CONTACT_EMAIL", "contact@pinfetch.app")
    TEMPLATES_AUTO_RELOAD = True

    SECRET_KEY = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
    MAX_CONTENT_LENGTH = _env_int("MAX_CONTENT_LENGTH_BYTES", 64 * 1024)

    # Secure session cookie defaults
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = bool(os.environ.get("RENDER"))

    # Extraction, caching & media processing
    CACHE_TTL_SECONDS = _env_int("CACHE_TTL_SECONDS", 900)
    CACHE_MAX_ENTRIES = _env_int("CACHE_MAX_ENTRIES", 500)
    FFMPEG_MAX_CONCURRENT = max(1, _env_int("FFMPEG_MAX_CONCURRENT", 4))
    FFMPEG_RW_TIMEOUT_US = "15000000"

    # Rate limits (requests per window_seconds)
    RATE_LIMIT_EXTRACT = (_env_int("RATE_LIMIT_EXTRACT_MAX", 15), 60)
    RATE_LIMIT_DOWNLOAD = (_env_int("RATE_LIMIT_DOWNLOAD_MAX", 30), 60)
    RATE_LIMIT_AUDIO = (_env_int("RATE_LIMIT_AUDIO_MAX", 10), 60)
    RATE_LIMIT_TAKEDOWN = (_env_int("RATE_LIMIT_TAKEDOWN_MAX", 5), 600)

    # Automatic yt-dlp updates
    YTDLP_AUTO_UPDATE = _env_bool("YTDLP_AUTO_UPDATE", True)
    YTDLP_UPDATE_INTERVAL_HOURS = _env_float("YTDLP_UPDATE_INTERVAL_HOURS", 12.0)
