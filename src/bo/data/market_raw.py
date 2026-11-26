"""Immutable raw cache for market API responses (rule 10: raw data is never modified).

Each response body is written byte for byte to ``<name>.json`` with a sidecar
``<name>.meta.json`` (URL, parameters, retrieval time in UTC, HTTP status, SHA-256, size and the
licence field when the body carries one). An existing file is reused and never overwritten.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import pandas as pd
import requests

from bo.market.config import USER_AGENT


class RawCacheError(RuntimeError):
    pass


def _meta_path(path: Path) -> Path:
    return path.with_name(path.stem + ".meta.json")


def read_raw(path: Path) -> bytes:
    body = path.read_bytes()
    meta_p = _meta_path(path)
    if meta_p.exists():
        meta = json.loads(meta_p.read_text())
        if hashlib.sha256(body).hexdigest() != meta["sha256"]:
            raise RawCacheError(f"raw file changed since download: {path}")
    return body


def write_raw(path: Path, body: bytes, meta: dict) -> None:
    """Write once. Refuses to overwrite an existing raw file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = {**meta, "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body)}
    with open(path, "xb") as fh:  # 'x' fails if the file exists
        fh.write(body)
    with open(_meta_path(path), "x") as fh:
        json.dump(meta, fh, indent=1)


class PoliteSession:
    """GET with a minimum spacing between requests and Retry-After handling on HTTP 429."""

    def __init__(self, min_interval_s: float, max_retries: int = 6, timeout_s: float = 120):
        self.min_interval_s = min_interval_s
        self.max_retries = max_retries
        self.timeout_s = timeout_s
        self._last = 0.0
        self.n_requests = 0
        self.s = requests.Session()
        self.s.headers["User-Agent"] = USER_AGENT

    def get(self, url: str, params: dict | None = None) -> requests.Response:
        for attempt in range(self.max_retries):
            wait = self.min_interval_s - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            r = self.s.get(url, params=params, timeout=self.timeout_s)
            self._last = time.monotonic()
            self.n_requests += 1
            if r.status_code == 429:
                ra = r.headers.get("Retry-After")
                time.sleep(float(ra) + 1 if ra and ra.isdigit() else 30 * (attempt + 1))
                continue
            return r
        raise RawCacheError(f"HTTP 429 persisted after {self.max_retries} attempts: {url}")


def fetch_cached(session: PoliteSession, path: Path, url: str, params: dict | None = None,
                 licence_key: str | None = None) -> bytes:
    """Return the cached body if present, else download, check HTTP 200 and cache unchanged."""
    if path.exists():
        return read_raw(path)
    r = session.get(url, params=params)
    if r.status_code != 200:
        raise RawCacheError(f"HTTP {r.status_code} for {r.url}")
    body = r.content
    meta = {"url": r.url, "params": params or {}, "http_status": r.status_code,
            "retrieved_utc": pd.Timestamp.now(tz="UTC").isoformat()}
    if licence_key:
        meta["licence"] = json.loads(body).get(licence_key)
    write_raw(path, body, meta)
    return body


def read_meta(path: Path) -> dict:
    return json.loads(_meta_path(path).read_text())
