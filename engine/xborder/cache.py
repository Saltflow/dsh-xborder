"""HTTP cache with source provenance.

Every network response is stored with its URL, query, retrieval timestamp and
SHA-256 so a report can be reproduced later.  ``--offline`` never touches the
network; a cache miss is a hard error rather than a silent fabricated value.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from .config import CACHE_DIR

logger = logging.getLogger(__name__)

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36"
)
SEC_UA = "xborder-research/0.1 (contact: research@example.com)"


class DataUnavailable(RuntimeError):
    """Raised when a required data point cannot be obtained."""


@dataclass
class CachedResponse:
    url: str
    retrieved_at: str
    status: int
    payload: Any
    from_cache: bool
    sha256: str


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Cache:
    def __init__(self, root: Path | None = None, offline: bool = False, force: bool = False):
        self.root = Path(root or CACHE_DIR)
        self.root.mkdir(parents=True, exist_ok=True)
        self.offline = offline
        self.force = force
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": DEFAULT_UA, "Accept": "*/*"})

    @staticmethod
    def _key(url: str, params: dict[str, Any] | None) -> str:
        raw = url + "?" + json.dumps(params or {}, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]

    def _paths(self, key: str) -> tuple[Path, Path]:
        return self.root / f"{key}.json", self.root / f"{key}.meta.json"

    def _read(self, key: str) -> tuple[Any, dict[str, Any]] | None:
        body_path, meta_path = self._paths(key)
        if not body_path.exists() or not meta_path.exists():
            return None
        try:
            payload = json.loads(body_path.read_text(encoding="utf-8"))
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            return payload, meta
        except (OSError, json.JSONDecodeError):
            return None

    def _write(self, key: str, url: str, params: dict[str, Any] | None, payload: Any) -> str:
        body_path, meta_path = self._paths(key)
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
        body_path.write_text(body, encoding="utf-8")
        meta = {
            "url": url,
            "params": params or {},
            "retrieved_at": _utc_now(),
            "status": 200,
            "sha256": digest,
            "bytes": len(body.encode("utf-8")),
        }
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return digest

    def get_json(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        sec: bool = False,
    ) -> CachedResponse:
        key = self._key(url, params)
        cached = self._read(key)
        if cached and not self.force:
            payload, meta = cached
            return CachedResponse(
                url=url,
                retrieved_at=meta.get("retrieved_at", ""),
                status=int(meta.get("status", 200)),
                payload=payload,
                from_cache=True,
                sha256=meta.get("sha256", ""),
            )
        if self.offline:
            raise DataUnavailable(f"offline cache miss for {url} {params or ''}")

        request_headers = dict(self.session.headers)
        if sec:
            request_headers["User-Agent"] = SEC_UA
            request_headers["Accept-Encoding"] = "gzip, deflate"
        if headers:
            request_headers.update(headers)

        last_error: Exception | None = None
        for attempt in range(3):
            try:
                response = self.session.get(
                    url, params=params, headers=request_headers, timeout=45
                )
                if response.status_code == 429:
                    time.sleep(2 + attempt * 2)
                    continue
                response.raise_for_status()
                payload = response.json()
                digest = self._write(key, url, params, payload)
                return CachedResponse(
                    url=url,
                    retrieved_at=_utc_now(),
                    status=response.status_code,
                    payload=payload,
                    from_cache=False,
                    sha256=digest,
                )
            except Exception as exc:  # noqa: BLE001 - one provider must not kill report
                last_error = exc
                logger.warning("HTTP attempt %s failed for %s: %s", attempt + 1, url, exc)
                time.sleep(0.8 * (attempt + 1))

        if cached:
            payload, meta = cached
            logger.warning("using stale cache for %s after network failure", url)
            return CachedResponse(
                url=url,
                retrieved_at=meta.get("retrieved_at", ""),
                status=int(meta.get("status", 200)),
                payload=payload,
                from_cache=True,
                sha256=meta.get("sha256", ""),
            )
        raise DataUnavailable(f"failed to fetch {url}: {last_error}")

    def get_text(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> CachedResponse:
        key = self._key(url, params) + "-text"
        cached = self._read(key)
        if cached and not self.force:
            payload, meta = cached
            return CachedResponse(
                url=url,
                retrieved_at=meta.get("retrieved_at", ""),
                status=int(meta.get("status", 200)),
                payload=payload.get("text", ""),
                from_cache=True,
                sha256=meta.get("sha256", ""),
            )
        if self.offline:
            raise DataUnavailable(f"offline cache miss for {url} {params or ''}")

        request_headers = dict(self.session.headers)
        if headers:
            request_headers.update(headers)
        try:
            response = self.session.get(
                url, params=params, headers=request_headers, timeout=45
            )
            response.raise_for_status()
            payload = {"text": response.text}
            digest = self._write(key, url, params, payload)
            return CachedResponse(
                url=url,
                retrieved_at=_utc_now(),
                status=response.status_code,
                payload=response.text,
                from_cache=False,
                sha256=digest,
            )
        except Exception as exc:  # noqa: BLE001
            if cached:
                payload, meta = cached
                return CachedResponse(
                    url=url,
                    retrieved_at=meta.get("retrieved_at", ""),
                    status=int(meta.get("status", 200)),
                    payload=payload.get("text", ""),
                    from_cache=True,
                    sha256=meta.get("sha256", ""),
                )
            raise DataUnavailable(f"failed to fetch {url}: {exc}") from exc

    def manifest(self) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for path in sorted(self.root.glob("*.meta.json")):
            try:
                meta = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            records.append(meta)
        return records
