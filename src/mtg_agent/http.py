"""HTTP client with on-disk cache and per-host throttling.

Only anonymous GET/POST requests to public MTG data APIs are made. No credentials are used.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

from . import PROJECT_ROOT

USER_AGENT = "mtg-commander-agent/0.1 (personal deckbuilding prototype)"
CACHE_DIR = Path(os.environ.get("MTG_AGENT_CACHE_DIR", PROJECT_ROOT / ".cache"))

DAY = 24 * 3600


class CachedClient:
    def __init__(self, min_interval: float = 0.3) -> None:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(CACHE_DIR / "http_cache.sqlite", check_same_thread=False)
        self._db.execute("CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, ts REAL, body TEXT)")
        self._db.commit()
        self._lock = threading.Lock()
        self._last_call: dict[str, float] = {}
        self._host_interval: dict[str, float] = {}
        self._min_interval = min_interval
        self._client = httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            timeout=30,
            follow_redirects=True,
        )

    def set_min_interval(self, host: str, seconds: float) -> None:
        self._host_interval[host] = seconds

    def _throttle(self, host: str) -> None:
        interval = self._host_interval.get(host, self._min_interval)
        wait = interval - (time.monotonic() - self._last_call.get(host, 0.0))
        if wait > 0:
            time.sleep(wait)
        self._last_call[host] = time.monotonic()

    def request_json(
        self,
        method: str,
        url: str,
        *,
        params: dict | None = None,
        json_body: object | None = None,
        ttl: float = DAY,
        allow_404: bool = False,
        store: bool = True,
    ):
        key_src = json.dumps([method, url, params, json_body], sort_keys=True)
        key = hashlib.sha256(key_src.encode()).hexdigest()
        with self._lock:
            row = self._db.execute("SELECT ts, body FROM cache WHERE key=?", (key,)).fetchone() if store else None
            if row and time.time() - row[0] < ttl:
                return json.loads(row[1])

            host = urlparse(url).netloc
            for attempt in range(3):
                self._throttle(host)
                resp = self._client.request(method, url, params=params, json=json_body)
                if resp.status_code == 429:
                    # Scryfall blocks for 30s after a 429; always back off at least that long.
                    retry_after = float(resp.headers.get("Retry-After") or 0)
                    time.sleep(max(31.0, retry_after))
                    continue
                if resp.status_code >= 500:
                    time.sleep(2.0 * (attempt + 1))
                    continue
                break
            if resp.status_code == 404 and allow_404:
                data = None
            else:
                resp.raise_for_status()
                data = resp.json()
            if store:
                self._db.execute(
                    "INSERT OR REPLACE INTO cache (key, ts, body) VALUES (?, ?, ?)",
                    (key, time.time(), json.dumps(data)),
                )
                self._db.commit()
            return data

    def memo(self, key: str, ttl: float, compute):
        """Cache a derived result (e.g. aggregated data from many requests) under a custom key."""
        key = "memo:" + key
        with self._lock:
            row = self._db.execute("SELECT ts, body FROM cache WHERE key=?", (key,)).fetchone()
        if row and time.time() - row[0] < ttl:
            return json.loads(row[1])
        data = compute()
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO cache (key, ts, body) VALUES (?, ?, ?)",
                             (key, time.time(), json.dumps(data)))
            self._db.commit()
        return data


_client: CachedClient | None = None


def client() -> CachedClient:
    global _client
    if _client is None:
        _client = CachedClient()
    return _client
