"""
Pinterest Media Extractor Service.
Multi-strategy extraction for Videos (MP4/HLS) and High-Resolution Images (including carousels).
"""

import json
import logging
import re
import threading
import time
from collections import Counter
from urllib.parse import urljoin, urlparse
import yt_dlp

from pinfetch.config import Config
from pinfetch.utils.http_client import USER_AGENT, create_http_session
from pinfetch.utils.security import validate_pinterest_url

logger = logging.getLogger(__name__)

_SESSION = create_http_session()
_CACHE: dict[str, tuple[float, dict]] = {}
_CACHE_LOCK = threading.Lock()


def format_duration(seconds: float | int) -> str:
    """Format duration in seconds to MM:SS or H:MM:SS."""
    if not seconds:
        return ""
    total = int(seconds)
    mins, secs = divmod(total, 60)
    hours, mins = divmod(mins, 60)
    return f"{hours}:{mins:02d}:{secs:02d}" if hours > 0 else f"{mins}:{secs:02d}"


def extract_pin_id(url: str) -> str | None:
    """Extract numeric pin ID from a Pinterest URL."""
    match = re.search(r'/pin/(?:[\w-]+--)?(\d+)', url)
    if match:
        return match.group(1)
    match_num = re.search(r'(\d{10,25})', url)
    return match_num.group(1) if match_num else None


def clean_pinterest_url(url: str) -> str:
    """Normalize and resolve short pin.it URLs with SSRF re-validation."""
    cleaned = url.strip()
    if not cleaned.startswith(("http://", "https://")):
        cleaned = "https://" + cleaned

    parsed = urlparse(cleaned)
    if "pin.it" in (parsed.netloc or "").lower():
        resolved = None
        try:
            resp = _SESSION.head(cleaned, allow_redirects=True, timeout=5)
            resolved = resp.url
        except Exception as exc:
            logger.warning(f"HEAD redirect resolution failed for pin.it: {exc}")
            try:
                with _SESSION.get(cleaned, allow_redirects=True, timeout=5, stream=True) as resp:
                    resolved = resp.url
            except Exception:
                pass
        if resolved:
            ok, safe_resolved = validate_pinterest_url(resolved, allow_pin_it=True, resolve_dns=True)
            if ok:
                cleaned = safe_resolved
    return cleaned


def _classify_video_url(
    video_url: str,
    format_id: str = "",
    width: int = 0,
    height: int = 0,
    audio_url: str | None = None,
) -> dict:
    """Build a normalized video format dictionary."""
    is_hls = ".m3u8" in video_url or "hls" in format_id.lower()
    dim = min(width, height) if (width and height) else (height or width)

    if dim >= 1080 or "/1080p/" in video_url:
        quality = "1080p Full HD"
    elif dim >= 720 or "/720p/" in video_url or "720p" in video_url:
        quality = "720p HD"
    elif dim >= 480 or "/480p/" in video_url:
        quality = "480p SD"
    elif dim >= 360 or "/360p/" in video_url:
        quality = "360p Medium"
    elif dim >= 240 or "/240p/" in video_url:
        quality = "240p Mobile"
    elif dim > 0:
        quality = f"{dim}p"
    elif "expmp4" in video_url.lower() or "exp" in video_url.lower():
        quality = "Standard HD"
    elif is_hls:
        quality = "HD Stream (HLS)"
    else:
        quality = "Default Video"

    return {
        "format_id": format_id or ("hls" if is_hls else "mp4"),
        "quality": quality,
        "height": height or (720 if "720p" in video_url else 0),
        "width": width,
        "resolution": f"{width}x{height}" if width and height else quality,
        "ext": "mp4",
        "url": video_url,
        "audio_url": audio_url,
        "filesize": None,
        "is_hls": is_hls,
        "is_direct_mp4": not is_hls and (".mp4" in video_url),
    }


def _parse_m3u8_variants(master_url: str) -> list[dict]:
    """Fetch a master .m3u8 playlist and extract resolution variants + separate audio tracks."""
    variants: list[dict] = []
    try:
        resp = _SESSION.get(master_url, timeout=4)
        if resp.status_code != 200 or "#EXTM3U" not in resp.text:
            return variants

        lines = [line.strip() for line in resp.text.splitlines() if line.strip()]
        audio_groups: dict[str, str] = {}
        default_audio_url: str | None = None

        for line in lines:
            if line.startswith("#EXT-X-MEDIA:") and "TYPE=AUDIO" in line:
                uri_match = re.search(r'URI="([^"]+)"', line)
                grp_match = re.search(r'GROUP-ID="([^"]+)"', line)
                if uri_match:
                    a_url = urljoin(master_url, uri_match.group(1))
                    if grp_match:
                        audio_groups[grp_match.group(1)] = a_url
                    if "DEFAULT=YES" in line or default_audio_url is None:
                        default_audio_url = a_url

        for idx, line in enumerate(lines):
            if line.startswith("#EXT-X-STREAM-INF:") and idx + 1 < len(lines):
                next_line = lines[idx + 1]
                if next_line.startswith("#"):
                    continue
                res_match = re.search(r'RESOLUTION=(\d+)x(\d+)', line)
                width = int(res_match.group(1)) if res_match else 0
                height = int(res_match.group(2)) if res_match else 0
                audio_grp = re.search(r'AUDIO="([^"]+)"', line)
                audio_url = (
                    audio_groups.get(audio_grp.group(1)) if audio_grp else None
                ) or default_audio_url
                variant_url = urljoin(master_url, next_line)
                variants.append(
                    _classify_video_url(
                        variant_url,
                        format_id=f"hls_{width}x{height}",
                        width=width,
                        height=height,
                        audio_url=audio_url,
                    )
                )
    except Exception as exc:
        logger.debug(f"Failed to parse m3u8 variants from {master_url}: {exc}")
    return variants


def _extract_videos_from_html(html: str) -> list[dict]:
    """Extract video streams from embedded pin HTML JSON and return up to 3 quality tiers."""
    raw_urls: list[str] = []

    vid_block = re.search(r'"videos"\s*:\s*\{\s*"videoUrls"\s*:\s*\[([^\]]+)\]', html)
    if vid_block:
        raw_urls.extend(re.findall(r'https://v\d*\.pinimg\.com/videos/[^"\'\s<>]+', vid_block.group(1)))

    if not raw_urls:
        vlist_block = re.search(r'"video_list"\s*:\s*\{(.*?)\}\s*\}', html)
        if vlist_block:
            raw_urls.extend(re.findall(r'https://v\d*\.pinimg\.com/videos/[^"\'\s<>]+', vlist_block.group(1)))

    if not raw_urls:
        all_v = re.findall(r'https://v\d*\.pinimg\.com/videos/[^"\'\s<>]+\.(?:mp4|m3u8)', html)
        if all_v:
            hash_match = re.search(r'/([a-f0-9]{32})\.(?:mp4|m3u8)', all_v[0])
            if hash_match:
                video_hash = hash_match.group(1)
                raw_urls = [u for u in all_v if video_hash in u]
            else:
                raw_urls = all_v[:6]

    direct_mp4s: list[dict] = []
    hls_masters: list[str] = []
    seen: set[str] = set()

    for raw in raw_urls:
        normalized = raw.replace("\\u002F", "/").replace("\\/", "/")
        if normalized in seen or normalized.endswith(".mpd"):
            continue
        seen.add(normalized)
        if ".mp4" in normalized:
            direct_mp4s.append(_classify_video_url(normalized))
        elif ".m3u8" in normalized:
            hls_masters.append(normalized)

    hls_masters.sort(key=lambda u: 0 if "/hls/" in u else 1)
    hls_variants = _parse_m3u8_variants(hls_masters[0]) if hls_masters else []

    all_formats = direct_mp4s + hls_variants
    if not all_formats and hls_masters:
        all_formats = [_classify_video_url(hls_masters[0])]

    all_formats.sort(
        key=lambda f: (1 if f["is_direct_mp4"] else 0, min(f["width"] or 0, f["height"] or 0) or (f["height"] or 0)),
        reverse=True,
    )

    selected: list[dict] = []
    seen_qualities: set[str] = set()
    for fmt in all_formats:
        if fmt["quality"] in seen_qualities:
            continue
        seen_qualities.add(fmt["quality"])
        selected.append(fmt)
        if len(selected) >= 3:
            break
    return selected


def extract_from_html(url: str, pin_id: str | None = None) -> dict | None:
    """Fast single-request HTML parser for Video Pins, Image Pins, and Carousels."""
    try:
        resp = _SESSION.get(url, timeout=8)
        if resp.status_code != 200:
            return None

        html = resp.text
        title_match = re.search(r'<title>([^<]+)</title>', html)
        raw_title = title_match.group(1).strip() if title_match else "Pinterest Media"
        title = re.sub(r'\s*\|\s*Pinterest$', '', raw_title, flags=re.IGNORECASE).strip()

        desc_match = re.search(r'<meta\s+(?:name|property)="description"\s+content="([^"]*)"', html, re.IGNORECASE)
        description = desc_match.group(1).strip() if desc_match else ""

        og_match = re.search(r'<meta\s+(?:name|property)="og:image"\s+content="([^"]+)"', html, re.IGNORECASE)
        og_image = og_match.group(1).strip() if og_match else ""

        creator_match = re.search(r'"pinner":\{"username":"([^"]+)","full_name":"([^"]+)"', html)
        uploader = "Pinterest Creator"
        uploader_url = ""
        if creator_match:
            uploader = creator_match.group(2) or creator_match.group(1)
            uploader_url = f"https://www.pinterest.com/{creator_match.group(1)}/"

        resolved_id = pin_id or extract_pin_id(url) or "pin"

        video_formats = _extract_videos_from_html(html)
        if video_formats:
            best_direct = next((f for f in video_formats if f["is_direct_mp4"]), None)
            best_stream_url = best_direct["url"] if best_direct else video_formats[0]["url"]
            return {
                "success": True,
                "id": resolved_id,
                "title": title,
                "description": description,
                "thumbnail": og_image,
                "duration": None,
                "duration_str": None,
                "uploader": uploader,
                "uploader_url": uploader_url,
                "webpage_url": url,
                "preview_url": best_stream_url,
                "formats": video_formats,
                "type": "video",
            }

        pattern = r'i\.pinimg\.com/(?:originals|\d+x|\d+x\d+)/([a-f0-9]{2}/[a-f0-9]{2}/[a-f0-9]{2}/[a-f0-9]+\.(?:jpg|png|webp|gif))'
        matches = re.findall(pattern, html, re.IGNORECASE)
        if not matches:
            return None

        counter = Counter(matches)
        top_hashes = [h for h, count in counter.most_common() if count >= 2] or [matches[0]]
        top_hashes = top_hashes[:12]

        images_list = []
        formats = []
        for idx, h in enumerate(top_hashes):
            ext = h.split(".")[-1].lower()
            orig_url = f"https://i.pinimg.com/originals/{h}"
            img_resolutions = [
                {"quality": "Original Max-Res", "resolution": "Original", "url": orig_url, "ext": ext},
                {"quality": "2K Ultra HD", "resolution": "1200px", "url": f"https://i.pinimg.com/1200x/{h}", "ext": ext},
                {"quality": "Full HD", "resolution": "736px", "url": f"https://i.pinimg.com/736x/{h}", "ext": ext},
                {"quality": "Standard HD", "resolution": "474px", "url": f"https://i.pinimg.com/474x/{h}", "ext": ext},
            ]
            images_list.append({
                "index": idx + 1,
                "hash": h,
                "ext": ext,
                "original_url": orig_url,
                "resolutions": img_resolutions,
            })
            if idx == 0:
                for res in img_resolutions:
                    formats.append({
                        "format_id": f"image_{res['resolution']}",
                        "quality": res["quality"],
                        "resolution": res["resolution"],
                        "ext": ext,
                        "url": res["url"],
                        "is_image": True,
                        "is_direct_mp4": False,
                        "is_hls": False,
                    })

        best_image = images_list[0]["original_url"]
        return {
            "success": True,
            "id": resolved_id,
            "title": title,
            "description": description,
            "thumbnail": best_image,
            "duration": None,
            "duration_str": None,
            "uploader": uploader,
            "uploader_url": uploader_url,
            "webpage_url": url,
            "preview_url": best_image,
            "type": "image",
            "is_carousel": len(images_list) > 1,
            "images": images_list,
            "formats": formats,
        }
    except Exception as exc:
        logger.warning(f"HTML extraction error: {exc}")
        return None


def extract_with_ytdlp(url: str) -> dict | None:
    """Fallback video extraction using yt-dlp (restricted to Pinterest extractors)."""
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "nocheckcertificate": True,
        "noplaylist": True,
        "hls_prefer_native": True,
        "allowed_extractors": ["Pinterest.*"],
        "user_agent": USER_AGENT,
        "socket_timeout": 8,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if not info:
                return None

            video_formats = []
            seen_urls = set()
            for fmt in info.get("formats", []):
                f_url = fmt.get("url", "")
                if not f_url or f_url in seen_urls:
                    continue
                seen_urls.add(f_url)
                video_formats.append(
                    _classify_video_url(
                        f_url,
                        format_id=fmt.get("format_id") or "",
                        width=fmt.get("width") or 0,
                        height=fmt.get("height") or 0,
                    )
                )

            video_formats.sort(key=lambda x: (1 if x["is_direct_mp4"] else 0, x["height"] or 0), reverse=True)
            if not video_formats:
                return None

            duration = info.get("duration") or 0
            best_direct = next((f for f in video_formats if f["is_direct_mp4"]), None)
            return {
                "success": True,
                "id": info.get("id") or extract_pin_id(url),
                "title": info.get("title") or "Pinterest Video",
                "description": info.get("description") or "",
                "thumbnail": info.get("thumbnail") or "",
                "duration": round(duration, 1) if duration else None,
                "duration_str": format_duration(duration) if duration else None,
                "uploader": info.get("uploader") or info.get("uploader_id") or "Pinterest Creator",
                "uploader_url": info.get("uploader_url") or "",
                "webpage_url": info.get("webpage_url") or url,
                "preview_url": best_direct["url"] if best_direct else video_formats[0]["url"],
                "formats": video_formats[:3],
                "type": "video",
            }
    except Exception as exc:
        logger.warning(f"yt-dlp extraction failed for {url}: {exc}")
        return None


def extract_with_pinterest_api(url: str, pin_id: str) -> dict | None:
    """Last-resort fallback extraction using Pinterest's PinResource endpoint."""
    try:
        resp = _SESSION.get(
            "https://www.pinterest.com/resource/PinResource/get/",
            params={
                "source_url": f"/pin/{pin_id}/",
                "data": json.dumps({"options": {"field_set_key": "unauth_react_main_pin", "id": pin_id}, "context": {}}),
            },
            timeout=8,
        )
        if resp.status_code != 200:
            return None

        data = resp.json().get("resource_response", {}).get("data", {})
        if not data:
            return None

        images = data.get("images", {})
        thumbnail = next((images[k]["url"] for k in ("orig", "736x", "474x") if k in images and images[k].get("url")), "")
        videos = data.get("videos", {}).get("video_list", {})
        video_formats = []
        if isinstance(videos, dict):
            for v_key, v_info in videos.items():
                v_url = v_info.get("url")
                if v_url:
                    video_formats.append(
                        _classify_video_url(
                            v_url,
                            format_id=v_key,
                            width=v_info.get("width", 0),
                            height=v_info.get("height", 0),
                        )
                    )
        if not video_formats:
            return None

        video_formats.sort(key=lambda x: (1 if x["is_direct_mp4"] else 0, x["height"] or 0), reverse=True)
        pinner = data.get("pinner", {})
        username = pinner.get("username") or ""
        return {
            "success": True,
            "id": pin_id,
            "title": data.get("title") or data.get("grid_title") or "Pinterest Media",
            "description": data.get("description") or "",
            "thumbnail": thumbnail,
            "duration": None,
            "duration_str": None,
            "uploader": pinner.get("full_name") or username or "Pinterest User",
            "uploader_url": f"https://www.pinterest.com/{username}/" if username else "",
            "webpage_url": url,
            "preview_url": video_formats[0]["url"],
            "formats": video_formats[:3],
            "type": "video",
        }
    except Exception as exc:
        logger.warning(f"Pinterest API extraction failed for {pin_id}: {exc}")
        return None


def extract_pinterest_media(url: str) -> dict:
    """Main extraction entry point with 15-minute thread-safe TTL cache."""
    clean_url = clean_pinterest_url(url)

    now = time.monotonic()
    with _CACHE_LOCK:
        cached = _CACHE.get(clean_url)
        if cached and cached[0] > now:
            return cached[1]

    pin_id = extract_pin_id(clean_url)
    data = extract_from_html(clean_url, pin_id)
    if not data or not data.get("formats"):
        data = extract_with_ytdlp(clean_url)
    if (not data or not data.get("formats")) and pin_id:
        data = extract_with_pinterest_api(clean_url, pin_id)

    if not data or not data.get("formats"):
        return {
            "success": False,
            "error": "Could not extract video or image from this Pinterest link. Please verify that the link is from a public pin.",
        }

    unique_formats = []
    seen_urls = set()
    for fmt in data["formats"]:
        if fmt["url"] not in seen_urls:
            seen_urls.add(fmt["url"])
            unique_formats.append(fmt)
    data["formats"] = unique_formats

    with _CACHE_LOCK:
        _CACHE[clean_url] = (time.monotonic() + Config.CACHE_TTL_SECONDS, data)
        if len(_CACHE) > Config.CACHE_MAX_ENTRIES:
            _CACHE.pop(next(iter(_CACHE)))

    return data
