"""Thread-safe per-IP sliding window rate limiter and Flask route decorator."""

import logging
import threading
import time
from collections import defaultdict, deque
from functools import wraps
from flask import Response, jsonify, request

logger = logging.getLogger(__name__)


class SlidingWindowRateLimiter:
    """In-memory per-IP sliding window rate limiter with bounded memory."""

    _MAX_TRACKED_IPS = 10000

    def __init__(self):
        self._buckets: dict[str, dict[str, deque]] = defaultdict(lambda: defaultdict(deque))
        self._lock = threading.Lock()

    def is_allowed(
        self, bucket: str, client_ip: str, max_requests: int, window_seconds: int
    ) -> tuple[bool, int, int]:
        """Check if request is within rate limit; returns (allowed, remaining, retry_after_s)."""
        now = time.monotonic()
        cutoff = now - window_seconds

        with self._lock:
            bucket_map = self._buckets[bucket]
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
