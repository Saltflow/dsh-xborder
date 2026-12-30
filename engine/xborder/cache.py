"""HTTP cache with freshness and content-addressed provenance.

The cache stores each response as a single JSON envelope::

    {"meta": {...}, "payload": ...}

The envelope is written to a temporary file and atomically replaced, so a
reader can only observe a complete old or complete new generation.  The
payload hash is verified on read; a mismatched body+meta pair is treated as a
miss rather than being returned with false provenance.

Freshness is deliberately data-class specific: quotes are short-lived,
fundamentals are allowed to live for a day, and ``offline`` mode can still
return stale data but marks it explicitly.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path
from typing import Any

import requests

from .ah_quotes import EAST_HISTORY, KLINE, QUOTE_TTL, usable_receipt
from .config import CACHE_DIR
from .quote_policy import Skipped

logger = logging.getLogger(__name__)

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36"
)
SEC_UA = "xborder-research/0.1 (contact: research@example.com)"
CACHE_SCHEMA_VERSION = 2


def sec_contact_note() -> str:
    return "SEC 联系标识已通过环境变量配置" if os.environ.get("XBORDER_SEC_CONTACT", "").strip() else "联系标识未配置"


def sec_user_agent() -> str:
    contact = os.environ.get("XBORDER_SEC_CONTACT", "").strip()
    if any(ord(char) < 32 or ord(char) > 126 for char in contact):
        raise ValueError("XBORDER_SEC_CONTACT 必须为单行 ASCII 联系标识")
    return f"xborder-research/0.1 (contact: {contact})" if contact else SEC_UA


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
    stale: bool = False
    age_seconds: float | None = None
    ttl_seconds: int | None = None
    refresh_failed: bool = False


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _age_seconds(retrieved_at: str) -> float | None:
    if not retrieved_at:
        return None
    try:
        then = datetime.fromisoformat(retrieved_at)
        if then.tzinfo is None:
            then = then.replace(tzinfo=timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - then).total_seconds())
    except ValueError:
        return None


def _canonical(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def ttl_for(url: str, params: dict[str, Any] | None = None) -> int:
    """Return a freshness policy in seconds for the request class."""

    del params
    if "push2.eastmoney.com" in url or "push2delay.eastmoney.com" in url:
        return 15 * 60
    if url in (KLINE, EAST_HISTORY) or "query1.finance.yahoo.com/v8/finance/chart" in url:
        return QUOTE_TTL
    if "finance.yahoo.com" in url:
        return 60 * 60
    if "datacenter.eastmoney.com" in url:
        return 24 * 60 * 60
    if "sec.gov" in url:
        return 24 * 60 * 60
    if "stockanalysis.com" in url:
        return 24 * 60 * 60
    if any(host in url for host in ("www1.hkexnews.hk", "www.hkexnews.hk", "www.1823.gov.hk")):
        return 24 * 60 * 60
    return 60 * 60


# One top-level report/export owns the observations, even when identity and
# valuation construct separate Cache objects. Never share this map across calls.
_snapshot = ContextVar("research_snapshot", default=None)


@contextmanager
def research_snapshot():
    token = _snapshot.set({})
    try:
        yield
    finally:
        _snapshot.reset(token)


def _once(read):
    @wraps(read)
    def get(self, url, **kwargs):
        # Pagers mutate their request dict in place. Keep the key, receipt
        # and pending writes bound to the page that was actually fetched.
        if "params" in kwargs:
            kwargs["params"] = deepcopy(kwargs["params"])
        observations = _snapshot.get()
        if observations is None:
            return read(self, url, **kwargs)
        key = (self.root.resolve(), read.__name__, self._key(url, kwargs.get("params")))
        if key not in observations:
            response = read(self, url, **kwargs)
            # Failed requests retain their normal retry and rejection behavior.
            if response.status == 200 and not response.refresh_failed and not response.stale:
                # Serialize JSON once: provider-specific normalization can mutate nested fields.
                frozen = _canonical(response.payload) if read.__name__ == "get_json" else response.payload
                observations[key] = (replace(response, payload=frozen), deepcopy(self._last_manifest[-1]))
            return response
        response, receipt = observations[key]
        if self._quote_close and not usable_receipt(
            response.retrieved_at, self._quote_close, datetime.now(timezone.utc)
        ):
            raise DataUnavailable("本次研究行情未通过收盘时点或有效期核对")
        self._last_manifest.append(deepcopy(receipt))
        payload = json.loads(response.payload) if read.__name__ == "get_json" else response.payload
        return replace(response, payload=payload)

    return get


class Cache:
    def __init__(
        self,
        root: Path | None = None,
        offline: bool = False,
        force: bool = False,
        allow_stale: bool = True,
    ):
        self.root = Path(root or CACHE_DIR)
        self.root.mkdir(parents=True, exist_ok=True)
        self.offline = offline
        self.force = force
        self.allow_stale = allow_stale
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": DEFAULT_UA, "Accept": "*/*"})
        self._locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()
        self._quote_close = None
        self._quote_source = None
        self._quote_trace = None
        self._quote_attempted = False
        self._last_manifest: list[dict[str, Any]] = []

    @staticmethod
    def _key(url: str, params: dict[str, Any] | None) -> str:
        raw = url + "?" + json.dumps(params or {}, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]

    def _envelope_path(self, key: str) -> Path:
        return self.root / f"{key}.cache.json"

    def _legacy_paths(self, key: str) -> tuple[Path, Path]:
        return self.root / f"{key}.json", self.root / f"{key}.meta.json"

    def _lock(self, key: str) -> threading.Lock:
        with self._locks_guard:
            return self._locks.setdefault(key, threading.Lock())

    def _read(self, key: str) -> tuple[Any, dict[str, Any]] | None:
        envelope = self._envelope_path(key)
        if envelope.exists():
            try:
                document = json.loads(envelope.read_text(encoding="utf-8"))
                payload = document["payload"]
                meta = dict(document["meta"])
                digest = hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()
                if digest != meta.get("sha256"):
                    logger.warning("cache hash mismatch for %s; treating as miss", key)
                    return None
                return payload, meta
            except (OSError, KeyError, TypeError, json.JSONDecodeError):
                return None

        # Read old body/meta pairs only if they still validate.  They are a
        # migration path, not a second write format.
        body_path, meta_path = self._legacy_paths(key)
        if not body_path.exists() or not meta_path.exists():
            return None
        try:
            payload = json.loads(body_path.read_text(encoding="utf-8"))
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            digest = hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()
            if digest != meta.get("sha256"):
                logger.warning("legacy cache hash mismatch for %s; treating as miss", key)
                return None
            return payload, meta
        except (OSError, json.JSONDecodeError):
            return None

    def _write(
        self,
        key: str,
        url: str,
        params: dict[str, Any] | None,
        payload: Any,
        *,
        retrieved_at: str | None = None,
    ) -> str:
        content = _canonical(payload)
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        meta = {
            "schema_version": CACHE_SCHEMA_VERSION,
            "url": url,
            "params": params or {},
            "retrieved_at": retrieved_at or _utc_now(),
            "status": 200,
            "sha256": digest,
            "bytes": len(content.encode("utf-8")),
            "ttl_seconds": ttl_for(url, params),
        }
        document = {"meta": meta, "payload": payload}
        path = self._envelope_path(key)
        temp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
        with self._lock(key):
            temp.write_text(
                json.dumps(document, ensure_ascii=False, separators=(",", ":")),
                encoding="utf-8",
            )
            os.replace(temp, path)
        return digest

    @staticmethod
    def _is_fresh(meta: dict[str, Any]) -> bool:
        age = _age_seconds(str(meta.get("retrieved_at") or ""))
        ttl = meta.get("ttl_seconds")
        if age is None or ttl is None:
            return False
        return age <= float(ttl)

    def _cached_response(
        self,
        url: str,
        payload: Any,
        meta: dict[str, Any],
        *,
        refresh_failed: bool = False,
    ) -> CachedResponse:
        age = _age_seconds(str(meta.get("retrieved_at") or ""))
        ttl = meta.get("ttl_seconds")
        return CachedResponse(
            url=url,
            retrieved_at=str(meta.get("retrieved_at") or ""),
            status=int(meta.get("status", 200)),
            payload=payload,
            from_cache=True,
            sha256=str(meta.get("sha256") or ""),
            stale=age is None or ttl is None or age > float(ttl),
            age_seconds=round(age, 1) if age is not None else None,
            ttl_seconds=int(ttl) if ttl is not None else None,
            refresh_failed=refresh_failed,
        )

    def _request_headers(
        self,
        headers: dict[str, str] | None,
        sec: bool = False,
    ) -> dict[str, str]:
        request_headers = dict(self.session.headers)
        if sec:
            request_headers["User-Agent"] = sec_user_agent()
            request_headers["Accept-Encoding"] = "gzip, deflate"
        if headers:
            request_headers.update(headers)
        return request_headers

    @_once
    def get_json(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        sec: bool = False,
    ) -> CachedResponse:
        key = self._key(url, params)
        if self._quote_trace:
            chain, name = self._quote_trace
            chain.series = (params["param"].split(",")[1] if url == KLINE
                            else "day" if url == EAST_HISTORY else "month")
        cached = self._read(key)
        if cached and self._quote_close and not usable_receipt(
            cached[1].get("retrieved_at"), self._quote_close, datetime.now(timezone.utc)
        ):
            if self.offline:
                raise DataUnavailable("离线行情早于收盘、已过期或时间无效")
            cached = None
        source = self._quote_source
        shared = source and cached and source.shared.get(key) == [
            cached[1].get("sha256"), cached[1].get("retrieved_at")
        ]
        if cached and (not self.force or shared):
            payload, meta = cached
            if self.offline or self._is_fresh(meta):
                response = self._cached_response(url, payload, meta)
                if self._quote_trace:
                    chain.cache_hit(name, response)
                self._last_manifest.append(
                    {
                        **meta,
                        "from_cache": True,
                        "stale": response.stale,
                        "age_seconds": response.age_seconds,
                    }
                )
                return response

        if self.offline:
            if cached:
                payload, meta = cached
                response = self._cached_response(url, payload, meta)
                self._last_manifest.append(
                    {
                        **meta,
                        "from_cache": True,
                        "stale": response.stale,
                        "age_seconds": response.age_seconds,
                    }
                )
                return response
            raise DataUnavailable(f"offline cache miss for {url} {params or ''}")

        request_headers = self._request_headers(headers, sec)
        if source:
            try:
                payload = source.fetch(self.session, url, params, request_headers)
            except Skipped:
                raise
            except RuntimeError as exc:
                raise DataUnavailable(str(exc)) from exc
            stamp = _utc_now()
            digest = hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()
            ttl = ttl_for(url, params)
            self._pending_quotes.append((key, url, params, payload, stamp))
            self._last_manifest.append(dict(url=url, params=params or {}, retrieved_at=stamp,
                sha256=digest, ttl_seconds=ttl, stale=False, from_cache=False))
            return CachedResponse(url, stamp, 200, payload, False, digest, age_seconds=0.0, ttl_seconds=ttl)

        last_error: Exception | None = None
        for attempt in range(3):
            try:
                response = self.session.get(
                    url, params=params, headers=request_headers, timeout=45
                )
                if response.status_code == 429:
                    last_error = DataUnavailable("HTTP 429: 来源限频")
                    time.sleep(2 + attempt * 2)
                    continue
                response.raise_for_status()
                payload = response.json()
                digest = self._write(key, url, params, payload)
                fresh = CachedResponse(
                    url=url,
                    retrieved_at=_utc_now(),
                    status=response.status_code,
                    payload=payload,
                    from_cache=False,
                    sha256=digest,
                    stale=False,
                    age_seconds=0.0,
                    ttl_seconds=ttl_for(url, params),
                )
                self._last_manifest.append(
                    {
                        "url": url,
                        "params": params or {},
                        "retrieved_at": fresh.retrieved_at,
                        "sha256": digest,
                        "ttl_seconds": fresh.ttl_seconds,
                        "stale": False,
                        "from_cache": False,
                    }
                )
                return fresh
            except Exception as exc:  # noqa: BLE001 - one provider must not kill report
                last_error = exc
                logger.warning("HTTP attempt %s failed for %s: %s", attempt + 1, url, exc)
                time.sleep(0.8 * (attempt + 1))

        if cached and self.allow_stale:
            payload, meta = cached
            logger.warning("using stale cache for %s after network failure", url)
            response = self._cached_response(
                url, payload, meta, refresh_failed=True
            )
            self._last_manifest.append(
                {
                    **meta,
                    "from_cache": True,
                    "stale": response.stale,
                    "age_seconds": response.age_seconds,
                    "refresh_failed": True,
                }
            )
            return response
        raise DataUnavailable(f"failed to fetch {url}: {last_error}")

    def _text_receipt(self, response, params, reason=None):
        self._last_manifest.append({
            "url": response.url, "params": params or {}, "retrieved_at": response.retrieved_at,
            "sha256": response.sha256, "from_cache": response.from_cache,
            "stale": response.stale, "age_seconds": response.age_seconds,
            "ttl_seconds": response.ttl_seconds, "refresh_failed": response.refresh_failed,
            "refresh_reason": reason, "response_type": "text",
        })
        return response

    @staticmethod
    def _text_fresh(meta):
        try:
            then = datetime.fromisoformat(meta["retrieved_at"])
            ttl = float(meta["ttl_seconds"])
            age = (datetime.now(timezone.utc) - then).total_seconds()
            return 0 <= age <= ttl and 0 < ttl < float("inf")
        except (KeyError, TypeError, ValueError, OverflowError):
            return False

    def _usable_text(self, url, cached, params, reason=None):
        payload, meta = cached
        # Reject before exposing a payload; invalid metadata never authorizes substitution.
        if not self._text_fresh(meta) or (reason and not self.allow_stale):
            raise DataUnavailable(f"文本缓存不可用：{url}；{reason or '离线缓存'}；"
                                  f"来源日期 {meta.get('retrieved_at') or '未知'}；"
                                  "已过期、日期无效、缺使用门槛或禁止缓存替代，已停止取数")
        response = self._cached_response(url, payload.get("text", ""), meta,
                                         refresh_failed=reason is not None)
        return self._text_receipt(response, params, reason)

    @_once
    def get_text(
        self, url: str, *, params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> CachedResponse:
        key = self._key(url, params) + "-text"
        cached = self._read(key)
        if cached and not self.force and (self.offline or self._text_fresh(cached[1])):
            return self._usable_text(url, cached, params)
        if self.offline:
            if cached:
                return self._usable_text(url, cached, params, "强刷请求处于离线模式，未执行刷新")
            raise DataUnavailable(f"offline cache miss for {url} {params or ''}")
        try:
            response = self.session.get(url, params=params,
                headers=self._request_headers(headers), timeout=45)
            response.raise_for_status()
            digest = self._write(key, url, params, {"text": response.text})
            fresh = CachedResponse(url=url, retrieved_at=_utc_now(), status=response.status_code,
                payload=response.text, from_cache=False, sha256=digest,
                age_seconds=0.0, ttl_seconds=ttl_for(url, params))
            return self._text_receipt(fresh, params)
        except Exception as exc:  # noqa: BLE001
            if cached:
                return self._usable_text(url, cached, params, f"来源刷新失败（{type(exc).__name__}）")
            raise DataUnavailable(f"failed to fetch {url}: {exc}") from exc

    @contextmanager
    def quote_candidate(self, chain, name, close):
        self._quote_attempted = True
        self._quote_trace = (chain, name)
        try:
            with self._quote_session(chain, name, close):
                yield
        finally:
            self._quote_trace = None

    @contextmanager
    def _quote_session(self, chain, name, close):
        with self.candidate(require_fresh=True, quote_close=close):
            if self.offline:
                if self.force:
                    raise DataUnavailable("离线模式无法强制刷新行情")
                yield
                return
            with chain.source(name) as source:
                self._quote_source = source
                self._pending_quotes = []
                try:
                    yield
                    # Publish only after shared listing, currency, day and bar checks.
                    chain.remaining()
                    for key, url, params, payload, stamp in self._pending_quotes:
                        digest = self._write(key, url, params, payload, retrieved_at=stamp)
                        source.refreshed[key] = [digest, stamp]
                finally:
                    self._pending_quotes = []
                    self._quote_source = None

    @contextmanager
    def candidate(self, *, require_fresh=False, quote_close=None):
        """Only accepted sources belong in a valuation's evidence manifest."""
        start, previous = len(self._last_manifest), self.allow_stale
        observations = _snapshot.get()
        accepted = set(observations) if observations is not None else set()
        previous_close = self._quote_close
        self._quote_close = quote_close or previous_close
        try:
            if require_fresh:
                self.allow_stale = False
            yield
            if require_fresh:
                for row in self._last_manifest[start:]:
                    if row.get("stale") or row.get("refresh_failed"):
                        raise DataUnavailable("候选资料过期或刷新失败")
        except Exception:
            del self._last_manifest[start:]
            if observations is not None:
                for key in observations.keys() - accepted:
                    del observations[key]
            raise
        finally:
            self._quote_close = previous_close
            self.allow_stale = previous

    def include_receipts(self, receipts):
        """Carry over the exact request-local evidence used during identity resolution."""
        self._last_manifest.extend(receipts)

    def manifest(self) -> list[dict[str, Any]]:
        # Prefer the responses actually used by this run.  Enumerating every
        # historical cache file makes the report huge and can include unrelated
        # companies' data.
        if self._last_manifest or self._quote_attempted or _snapshot.get() is not None:
            by_url = {
                (
                    str(item.get("url")),
                    json.dumps(item.get("params", {}), sort_keys=True),
                    str(item.get("retrieved_at")), item.get("refresh_failed", False),
                    item.get("response_type"),
                ): item
                for item in self._last_manifest
            }
            return list(by_url.values())

        records: list[dict[str, Any]] = []
        for path in sorted(self.root.glob("*.cache.json")):
            try:
                document = json.loads(path.read_text(encoding="utf-8"))
                meta = dict(document["meta"])
                payload = document["payload"]
                digest = hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()
                meta["hash_matches"] = digest == meta.get("sha256")
                meta["stale"] = not self._is_fresh(meta)
                records.append(meta)
            except (OSError, KeyError, TypeError, json.JSONDecodeError):
                continue
        return records
