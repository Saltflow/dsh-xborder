"""REIT-only observations. Cache lifetime and eligibility for valuation are independent."""
from datetime import date, datetime, timezone
from decimal import Decimal
from hashlib import sha256
from math import isfinite
from queue import Empty, Queue
from threading import Thread
from time import monotonic, sleep
from zoneinfo import ZoneInfo

import requests

from ..reit_data import decimal_text
from ..reit_errors import ReitError
from .yahoo import CHART

PUSH = "https://push2.eastmoney.com/api/qt/stock/get"
BEIJING = ZoneInfo("Asia/Shanghai")


def now():
    return datetime.now(timezone.utc)


def today():
    return now().astimezone(BEIJING).date().isoformat()


def listing(company):
    code = company.key[:6]
    expected = {"508": ("SSE", ".SS"), "180": ("SZSE", ".SZ")}.get(code[:3])
    if (not expected or not company.is_reit or not code.isdigit() or len(code) != 6
            or (company.exchange, company.key[6:]) != expected or company.market != "A"
            or company.price_currency != "CNY"):
        raise ReitError("identity_error", "REIT 基础资料与代码、交易所或报价币种冲突")
    return code


def observation(payload, company, vendor, as_of, receipt):
    code = company.key[:6]
    if vendor == "eastmoney":
        row = payload.get("data") or {}
        if row.get("f57") in (None, "", "-", "--"):
            raise ValueError("主源缺证券代码")
        if str(row["f57"]) != code:
            raise ReitError("identity_error", f"东方财富报价代码 {row['f57']} 与 {code} 冲突")
        if payload.get("rc", 0) != 0:
            raise ValueError("主源未返回有效证券数据")
        raw, stamp, zone = row.get("f43"), row.get("f86"), timezone.utc
    else:
        chart = payload["chart"]
        if chart.get("error") or len(chart["result"]) != 1:
            raise ValueError("Yahoo 未返回唯一有效结果")
        meta = chart["result"][0]["meta"]
        if meta.get("symbol") != company.key or meta.get("currency") != "CNY":
            raise ValueError("Yahoo 代码、交易所或币种不匹配")
        exchange = {"SSE": "SHH", "SZSE": "SHZ"}[company.exchange]
        if "exchangeName" in meta and meta["exchangeName"] != exchange:
            raise ValueError("Yahoo 交易所不匹配")
        try:
            zone = ZoneInfo(meta["exchangeTimezoneName"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("Yahoo 缺少有效交易所时区") from None
        raw, stamp = meta.get("regularMarketPrice"), meta.get("regularMarketTime")
        if type(raw) not in (int, float):
            raise ValueError("Yahoo 缺少有效常规市场价格")
    price = decimal_text(raw)
    if not price or not isfinite(float(price)) or float(price) <= 0:
        raise ValueError("报价缺失或不是正有限数")
    if type(stamp) not in (int, float) or not isfinite(stamp) or stamp <= 0:
        raise ValueError("缺少有效报价时刻")
    observed = datetime.fromtimestamp(stamp, zone)
    # Retain the observation for audit even when the date gate rejects it.
    value = {"price": price, "timestamp": observed.isoformat(), "currency": "CNY"}
    receipt.update(value)
    age = (as_of - observed.astimezone(BEIJING).date()).days
    if age < 0 or observed > now():
        receipt["rejection"] = "future_quote"
        raise ValueError(f"未来报价 {observed.isoformat()}")
    if age > 4:
        receipt["rejection"] = "expired_quote"
        raise ValueError(f"报价超过四个自然日 {observed.isoformat()}")
    return value


def request(session, url, params, timeout):
    # requests' inactivity timeout alone cannot bound DNS or a trickling body.
    # Only the caller may write evidence or cache a completed response.
    result = Queue()

    def fetch():
        try:
            result.put(session.get(url, params=params, timeout=timeout, allow_redirects=False))
        except Exception as exc:
            result.put(exc)

    Thread(target=fetch, daemon=True).start()
    try:
        response = result.get(timeout=timeout)
    except Empty:
        raise requests.Timeout("报价请求超时") from None
    if isinstance(response, Exception):
        raise response
    return response


class QuoteLookup:
    def __init__(self, cache, company, as_of):
        self.cache, self.company = cache, company
        self.as_of = date.fromisoformat(as_of)
        self.deadline = monotonic() + 25
        self.attempts, self.reads = [], []
        self.evidence = {"attempts": self.attempts, "cache_reads": self.reads}
        self.prices = {}
        self.conflict = False

    def parse(self, payload, receipt):
        try:
            value = observation(payload, self.company, receipt["provider"], self.as_of, receipt)
        except ReitError as exc:
            receipt.update(result="identity_error", reason=exc.message)
            exc.details.update(self.evidence)
            raise
        except (AttributeError, KeyError, IndexError, TypeError, ValueError, OverflowError, OSError) as exc:
            receipt.update(result="rejected", reason=f"报价解析或校验失败（{exc}）")
            return None
        receipt.update(result="valid", reason=None)
        instant = datetime.fromisoformat(value["timestamp"])
        price = Decimal(value["price"])
        if self.prices.setdefault(instant, price) != price:
            self.conflict = True
        return value

    def network(self, vendor, url, params, full_url):
        for number in (1, 2):
            if number == 2:
                if self.deadline - monotonic() <= 0.8:
                    break
                sleep(0.8)
            remaining = self.deadline - monotonic()
            if remaining <= 0:
                break
            entry = dict(provider=vendor, url=full_url, attempt=number, requested_at=now().isoformat(),
                         http_status=None, sha256=None, result="failed", reason=None)
            self.attempts.append(entry)
            try:
                response = request(self.cache.session, url, params, min(5, remaining))
            except (requests.RequestException, OSError) as exc:
                entry["reason"] = f"{type(exc).__name__}: {exc}"
                if isinstance(exc, requests.exceptions.SSLError) or not isinstance(
                        exc, (requests.ConnectionError, requests.Timeout, TimeoutError,
                              requests.exceptions.ChunkedEncodingError)):
                    break
                continue
            status = response.status_code
            entry.update(http_status=status, sha256=sha256(response.content).hexdigest()
                         if response.content is not None else None)
            if monotonic() >= self.deadline:
                entry["reason"] = "报价总预算已耗尽"
                break
            if status != 200:
                entry["reason"] = f"HTTP {status}"
                if status in (408, 429, 500, 502, 503, 504):
                    continue
                break
            try:
                payload = response.json()
            except ValueError as exc:
                entry["reason"] = f"JSON 解析失败（{exc}）"
                break
            value = self.parse(payload, entry)
            if not value:
                break
            if self.conflict:
                entry.update(result="conflict", reason="同一观察时刻的报价冲突")
                break
            source = dict(provider=vendor, url=full_url, retrieved_at=now().isoformat(timespec="seconds"),
                          http_status=status, from_cache=False,
                          stale=False, refresh_failed=False)
            try:
                source["sha256"] = self.cache._write(self.cache._key(url, params), url, params, payload)
            except OSError as exc:
                source.update(sha256=entry["sha256"], cache_error=type(exc).__name__)
            return {**value, "source": source}, None
        reason = "报价总预算已耗尽" if monotonic() >= self.deadline else self.attempts[-1]["reason"]
        return None, reason

    def cached(self, vendor, url, params, full_url):
        entry = dict(provider=vendor, url=full_url, result="miss", reason="无缓存")
        self.reads.append(entry)
        record = self.cache._read(self.cache._key(url, params))
        if not record:
            return None, entry["reason"]
        payload, meta = record
        try:
            response = self.cache._cached_response(url, payload, meta)
            if (meta.get("status") != 200 or meta.get("url") != url or meta.get("params") != params
                    or datetime.fromisoformat(response.retrieved_at) > now()):
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            entry.update(result="rejected", reason="缓存状态或抓取时间无效")
            return None, entry["reason"]
        source = dict(provider=vendor, url=full_url, retrieved_at=response.retrieved_at,
                      http_status=response.status, sha256=response.sha256, from_cache=True,
                      stale=response.stale, refresh_failed=False)
        entry.update(source)
        value = self.parse(payload, entry)
        return ({**value, "source": source} if value else None), entry["reason"]

    def fetch(self, vendor, url, params, *, compare_only=False):
        full = requests.Request("GET", url, params=params).prepare().url
        cached, reason = self.cached(vendor, url, params, full)
        if compare_only or self.cache.offline or self.conflict:
            return cached, reason, None
        if cached and not self.cache.force and not cached["source"]["stale"]:
            return cached, None, None
        live, reason = self.network(vendor, url, params, full)
        if not live and self.reads[-1].get("from_cache") and any(
                a["provider"] == vendor for a in self.attempts):
            self.reads[-1].update(refresh_failed=True, refresh_reason=reason)
            if cached and self.cache.allow_stale:
                cached["source"].update(refresh_failed=True, refresh_reason=reason)
                return None, reason, cached
            if cached:
                self.reads[-1]["rejection"] = "stale_disallowed"
        return live, reason, None

    def shared_close(self, requested):
        from ..ah_quotes import (KLINE, daily_close, kline_params, session_cutoff,
                                  tencent_rows, tencent_symbol, usable_receipt)
        from ..cache import DataUnavailable
        symbol = tencent_symbol(self.company.key)
        params = kline_params(symbol, "day", 10)
        url = requests.Request("GET", KLINE, params=params).prepare().url
        try:
            day, close = session_cutoff("A", now())
            if day > self.as_of or requested != f"{symbol}:{day}":
                raise ReitError("identity_error", "共享收盘请求与上市地或已完成交易日不符")
            response = self.cache.get_json(KLINE, params=params)
            if (response.stale or response.refresh_failed or response.url != KLINE
                    or not usable_receipt(response.retrieved_at, close, now())):
                raise ValueError("腾讯收盘回执时点无效")
            rows = tencent_rows(response.payload, symbol, "day")
            price = daily_close([(r[0], r[2]) for r in rows], day)
            source = dict(provider="tencent", url=url, retrieved_at=response.retrieved_at,
                          http_status=response.status, from_cache=response.from_cache,
                          stale=False, refresh_failed=False, sha256=response.sha256)
            return dict(price=decimal_text(price), timestamp=close.astimezone(BEIJING).isoformat(),
                        currency="CNY", source=source)
        except (DataUnavailable, ValueError, TypeError, LookupError, OSError) as exc:
            self.attempts.append(dict(provider="tencent", url=url, result="failed", reason=type(exc).__name__))
            return None

    def run(self):
        import os
        code = listing(self.company)
        requested = os.getenv("XBORDER_REIT_SESSION")
        if requested:
            selected = self.shared_close(requested)
            if selected:
                return {**selected, **self.evidence, "status": "observed_quote_not_trade_validation", "gap": None}
            return {**self.evidence, "price": None, "timestamp": None, "currency": "CNY",
                    "status": "unavailable", "missing_close": requested, "gap": "腾讯完整交易日收盘不可用，未采用盘中价"}
        params = {"secid": ("1." if self.company.exchange == "SSE" else "0.") + code,
                  "fields": "f43,f57,f58,f86", "fltt": 2}
        primary, failure, old_primary = self.fetch("eastmoney", PUSH, params)
        # Read only local evidence for conflicts after primary success. Never poll Yahoo then.
        backup, error, old_backup = self.fetch(
            "yahoo", CHART.format(symbol=self.company.key), {"range": "5d", "interval": "1d"},
            compare_only=bool(primary))
        self.evidence.update(primary_failure=failure, backup_failure=error if not primary else None)
        selected = primary or backup or old_primary or old_backup
        if self.conflict:
            self.evidence["conflict"] = True
            gap = "同一观察时刻的报价冲突，拒绝自动选价"
        elif not selected:
            gap = f"东方财富（{failure}）和 Yahoo（{error}）报价均不可用"
        else:
            source = selected["source"]
            yahoo = source["provider"] == "yahoo"
            status = ("fallback_yahoo_observed_quote_not_trade_validation" if yahoo
                      else "observed_quote_not_trade_validation")
            notes = []
            if yahoo:
                notes.append(f"东方财富报价不可用（{failure}），改用 Yahoo 备源")
            if source.get("cache_error"):
                notes.append(f"{source['provider']} 报价写入缓存失败（{source['cache_error']}），本次使用在线响应")
            if source["refresh_failed"]:
                notes.append(f"刷新失败（{source['refresh_reason']}）")
            if source["stale"] or source["refresh_failed"]:
                notes.append(f"使用{source['provider']} 于 {source['retrieved_at']} 抓取的"
                             + ("过期缓存" if source["stale"] else "缓存"))
            if notes:
                notes.append(f"按 {selected['timestamp']} 的报价计算现价相关指标，未核验交易有效性")
            self.cache._last_manifest.append(source)
            return {**selected, **self.evidence, "status": status, "gap": "；".join(notes) or None}
        return {**self.evidence, "price": None, "timestamp": None, "status": "unavailable",
                "currency": self.company.price_currency, "currency_source": "fund_metadata",
                "gap": f"quote unavailable：{gap}，未用于现价相关计算"}
