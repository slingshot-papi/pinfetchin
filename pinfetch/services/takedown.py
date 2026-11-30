"""DMCA Takedown persistence service."""

import json
import logging
import threading
import uuid
from datetime import datetime, timezone

from pinfetch.config import Config

logger = logging.getLogger(__name__)
_TAKEDOWN_LOCK = threading.Lock()


def record_takedown_request(
    name: str,
    email: str,
    pin_url: str,
    reason: str,
    client_ip: str,
) -> dict:
    """Persist a takedown submission safely to the append-only JSONL log."""
    entry = {
        "id": str(uuid.uuid4()),
        "submitted_at": datetime.now(timezone.utc).isoformat(),
        "name": (name or "").strip()[:100],
        "email": (email or "").strip()[:200],
        "pin_url": (pin_url or "").strip()[:500],
        "reason": (reason or "").strip()[:2000],
        "ip": client_ip,
    }
    with _TAKEDOWN_LOCK:
        with open(Config.TAKEDOWN_LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
    logger.info(f"Takedown request submitted: id={entry['id']} pin_url={entry['pin_url']}")
    return entry
