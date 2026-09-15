"""Thin, read-only HTTP client for the stampchain.io API (v2).

Everything the server exposes is a GET against https://stampchain.io/api/v2.
The client never signs, never builds a transaction, never sends BTC — the
explorer API also exposes PSBT builders and minting, and this package
deliberately does not wrap any of them.

Environment:
  STAMPCHAIN_API_URL   base URL (default https://stampchain.io)
  STAMPCHAIN_API_KEY   optional free API key (X-API-Key) — anonymous callers
                       get ~100 requests/min; keys get 3-5x that and a
                       50,000/day quota. Register: POST /api/v2/keys.
"""
import logging
import os
from typing import Any, Optional

import requests

logger = logging.getLogger("stampchain-mcp")

DEFAULT_BASE_URL = os.environ.get("STAMPCHAIN_API_URL", "https://stampchain.io")
REQUEST_TIMEOUT = 30
# a base64 payload of the stamp image rides on every /stamps/{id} answer —
# drop it unless the caller asks, it is not something a model should read
HEAVY_FIELDS = ("stamp_base64",)


class StampchainClient:
    def __init__(self, base_url: str = DEFAULT_BASE_URL, timeout: int = REQUEST_TIMEOUT):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._session: Optional[requests.Session] = None

    @property
    def session(self) -> requests.Session:
        if self._session is None:
            from stampchain_mcp import __version__
            s = requests.Session()
            s.headers.update({
                "User-Agent": f"stampchain-mcp/{__version__} (+https://github.com/sailorpepe/stampchain-mcp)",
                "Accept": "application/json",
            })
            key = os.environ.get("STAMPCHAIN_API_KEY")
            if key:
                s.headers["X-API-Key"] = key
            self._session = s
        return self._session

    def get(self, path: str, params: Optional[dict] = None) -> Any:
        """GET /api/v2{path}. Returns parsed JSON, or {"error": ..., "http_status": ...}."""
        url = f"{self.base_url}/api/v2{path}"
        clean = {k: v for k, v in (params or {}).items() if v is not None and v != ""}
        try:
            r = self.session.get(url, params=clean, timeout=self.timeout)
        except requests.RequestException as e:
            return {"error": f"stampchain.io unreachable: {str(e)[:120]}", "http_status": None}
        try:
            body = r.json()
        except ValueError:
            body = {"error": f"non-JSON answer ({r.status_code})", "raw": r.text[:300]}
        if r.status_code >= 400:
            if isinstance(body, dict):
                body.setdefault("error", f"HTTP {r.status_code}")
                body["http_status"] = r.status_code
                if r.status_code == 429:
                    body["hint"] = "rate limited — anonymous callers get ~100 req/min; set STAMPCHAIN_API_KEY for a free higher tier"
            else:
                body = {"error": f"HTTP {r.status_code}", "http_status": r.status_code, "raw": body}
        return body


def strip_heavy(obj: Any) -> Any:
    """Recursively drop base64 image payloads from a response."""
    if isinstance(obj, dict):
        return {k: strip_heavy(v) for k, v in obj.items() if k not in HEAVY_FIELDS}
    if isinstance(obj, list):
        return [strip_heavy(x) for x in obj]
    return obj
