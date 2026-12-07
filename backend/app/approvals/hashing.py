"""Stable hash of an action payload: approval binds to this exact hash (impl 11)."""

import hashlib
import json
from typing import Any


def payload_hash(payload: Any) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()
