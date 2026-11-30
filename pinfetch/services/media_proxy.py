"""
Media Proxy & Transcoding Service.
Shared ffmpeg streaming helper (HLS-to-MP4 remuxing, MP3 extraction) and pooled CDN streaming.
"""

import logging
import subprocess
import threading
from flask import Response, stream_with_context

from pinfetch.config import Config
from pinfetch.utils.http_client import USER_AGENT, create_http_session
from pinfetch.utils.security import sanitize_filename, validate_pinterest_url

logger = logging.getLogger(__name__)

_DOWNLOAD_SESSION = create_http_session()
_FFMPEG_SEMAPHORE = threading.Semaphore(Config.FFMPEG_MAX_CONCURRENT)


def _stream_ffmpeg(cmd: list[str], mimetype: str, filename: str, disposition: str, cache_control: str) -> Response:
    """Run an ffmpeg subprocess under concurrency limits and stream stdout to the client."""
    if not _FFMPEG_SEMAPHORE.acquire(blocking=False):
        return Response(
            "Server is busy processing other media requests. Please try again in a few seconds.",
            status=503,
            mimetype="text/plain",
        )

    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=10**6,
        )
    except Exception as exc:
        _FFMPEG_SEMAPHORE.release()
        logger.error(f"Failed to start ffmpeg: {exc}")
        return Response("Media conversion failed.", status=500, mimetype="text/plain")

    def generate():
        try:
            while True:
                chunk = proc.stdout.read(64 * 1024)
                if not chunk:
                    break
                yield chunk
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except Exception:
                pass
            _FFMPEG_SEMAPHORE.release()

    return Response(
        stream_with_context(generate()),
        mimetype=mimetype,
        headers={
            "Content-Disposition": f'{disposition}; filename="{filename}"',
            "Content-Type": mimetype,
            "Cache-Control": cache_control,
        },
    )


def _ffmpeg_input_args(url: str) -> list[str]:
    """Build hardened ffmpeg input flags for a validated HTTPS Pinterest URL."""
    return [
        "-user_agent", USER_AGENT,
        "-headers", "Referer: https://www.pinterest.com/\r\n",
        "-i", url,
    ]


def stream_hls_as_mp4(video_url: str, audio_url: str, title: str, inline: bool = False) -> Response:
    """Remux an HLS .m3u8 stream (and optional separate audio track) to fragmented MP4."""
    filename = f"{sanitize_filename(title)}.mp4"
    disposition = "inline" if inline else "attachment"

    cmd = [
        "ffmpeg", "-y",
        "-protocol_whitelist", "https,tls,tcp",
        "-rw_timeout", Config.FFMPEG_RW_TIMEOUT_US,
        *_ffmpeg_input_args(video_url),
    ]
    if audio_url:
        cmd.extend([
            *_ffmpeg_input_args(audio_url),
            "-map", "0:v:0",
            "-map", "1:a:0?",
        ])
    else:
        cmd.extend([
            "-map", "0:v:0",
            "-map", "0:a:0?",
        ])

    cmd.extend([
        "-c:v", "copy",
        "-c:a", "aac",
        "-b:a", "128k",
        "-movflags", "frag_keyframe+empty_moov+default_base_moof",
        "-f", "mp4",
        "pipe:1",
    ])
    return _stream_ffmpeg(cmd, "video/mp4", filename, disposition, "public, max-age=3600")


def stream_audio_as_mp3(video_url: str, title: str) -> Response:
    """Extract and stream audio from a Pinterest video URL as MP3."""
    filename = f"{sanitize_filename(title, fallback='pinterest_audio')}.mp3"
    cmd = [
        "ffmpeg", "-y",
        "-protocol_whitelist", "https,tls,tcp",
        "-rw_timeout", Config.FFMPEG_RW_TIMEOUT_US,
        *_ffmpeg_input_args(video_url),
        "-vn",
        "-acodec", "libmp3lame",
        "-q:a", "2",
        "-f", "mp3",
        "pipe:1",
    ]
    return _stream_ffmpeg(cmd, "audio/mpeg", filename, "attachment", "no-cache")


def stream_direct_cdn_file(
    target_url: str,
    title: str,
    media_type: str,
    inline: bool = False,
    client_range: str | None = None,
) -> Response:
    """Stream a direct MP4 or image file from Pinterest's CDN with Range & redirect checks."""
    safe_title = sanitize_filename(title)
    is_image = (media_type == "image") or any(
        target_url.lower().endswith(ext) for ext in (".jpg", ".jpeg", ".png", ".webp", ".gif")
    )

    if is_image:
        lower = target_url.lower()
        if ".png" in lower:
            ext, content_type = "png", "image/png"
        elif ".webp" in lower:
            ext, content_type = "webp", "image/webp"
        else:
            ext, content_type = "jpg", "image/jpeg"
        filename = f"{safe_title}.{ext}"
    else:
        content_type = "video/mp4"
        filename = f"{safe_title}.mp4"

    req_headers = {"User-Agent": USER_AGENT, "Referer": "https://www.pinterest.com/"}
    if client_range:
        req_headers["Range"] = client_range

    try:
        remote_resp = _DOWNLOAD_SESSION.get(
            target_url, headers=req_headers, stream=True, timeout=20, allow_redirects=False
        )
        if remote_resp.is_redirect and remote_resp.headers.get("Location"):
            redir_url = remote_resp.headers["Location"]
            remote_resp.close()
            ok_redir, redir_checked = validate_pinterest_url(
                redir_url, allow_pin_it=False, require_https=True, resolve_dns=True
            )
            if not ok_redir:
                return Response("Invalid redirect target", status=403, mimetype="text/plain")
            remote_resp = _DOWNLOAD_SESSION.get(
                redir_checked, headers=req_headers, stream=True, timeout=20, allow_redirects=False
            )

        disposition = "inline" if inline else "attachment"
        resp_headers = {
            "Content-Disposition": f'{disposition}; filename="{filename}"',
            "Accept-Ranges": "bytes",
            "Cache-Control": "public, max-age=3600",
            "Content-Type": content_type,
        }
        for hdr in ("Content-Length", "Content-Range"):
            if hdr in remote_resp.headers:
                resp_headers[hdr] = remote_resp.headers[hdr]

        status_code = remote_resp.status_code if remote_resp.status_code in (200, 206) else 200

        def generate():
            try:
                for chunk in remote_resp.iter_content(chunk_size=64 * 1024):
                    if chunk:
                        yield chunk
            finally:
                remote_resp.close()

        return Response(stream_with_context(generate()), status=status_code, headers=resp_headers)
    except Exception as exc:
        logger.error(f"Download stream error: {exc}")
        return Response("Error downloading file.", status=500, mimetype="text/plain")
