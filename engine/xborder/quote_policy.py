"""Synchronous A/H quote scheduling. Only the host owns HTTP and coordination."""
from __future__ import annotations

import errno
import json
import math
import os
import random
import ssl
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import requests
from urllib3.util import Timeout

INTERVAL = {"tencent": 0.5, "yahoo": 1.0, "eastmoney": 1.0}
NAMES = {"tencent": "腾讯", "yahoo": "Yahoo", "eastmoney": "东方财富"}
TRANSIENT = {"connection", "timeout", "http_transient"}


class Skipped(RuntimeError):
    """No upstream failure to count (budget, coordination or cooldown)."""

    def __init__(self, message, kind="coordination", until=None):
        super().__init__(message)
        self.kind, self.until = kind, until


def _stamp(until):
    if until and until > time.time():
        return datetime.fromtimestamp(until, timezone.utc).isoformat()


def safe_reason(exc):
    # Preserve controlled validation messages. Never infer status from text.
    message = str(exc)
    if "://" in message or "Yahoo chart unavailable" in message:
        return "行情响应不可用"
    return (message or type(exc).__name__)[:140]


def _retry_after(value, now):
    try:
        value = value.strip()
        if value.isascii() and value.isdecimal():
            return min(now + int(value), 253402300799)
        return parsedate_to_datetime(value).timestamp()
    except (AttributeError, TypeError, ValueError, OverflowError, OSError):
        return 0


def _failure(exc):
    if isinstance(exc, (requests.exceptions.SSLError, ssl.SSLError)):
        return "TLS 验证或握手失败", "tls"
    if isinstance(exc, (requests.Timeout, TimeoutError)):
        return "连接或读取超时", "timeout"
    if isinstance(exc, (requests.ConnectionError, ConnectionError,
                        requests.exceptions.ChunkedEncodingError)):
        return "上游断开连接或连接失败", "connection"
    return safe_reason(exc), "transport"


def _try_lock(file):
    if os.name == "nt":
        import msvcrt

        file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _load(path):
    if not path.exists():
        return dict(last=None, blocked=0, retry_after=0, failures=[], recent={})
    try:
        state = json.loads(path.read_text("utf8"))
        stamps = [state["blocked"], state["retry_after"], *state["failures"]]
        if state["last"] is not None:
            stamps.append(state["last"])
        for stamp, error, refreshed in state["recent"].values():
            stamps.append(stamp)
            if not isinstance(error, str) or not isinstance(refreshed, dict):
                raise ValueError
            if not all(isinstance(pair, list) and len(pair) == 2 and
                       all(isinstance(v, str) for v in pair) for pair in refreshed.values()):
                raise ValueError
        if not isinstance(state["failures"], list) or not all(
            type(n) in (int, float) and math.isfinite(n) and n >= 0 for n in stamps
        ):
            raise ValueError
        return state
    except (KeyError, AttributeError, ValueError, TypeError, OverflowError) as exc:
        raise Skipped("行情调度状态损坏，已跳过该源") from exc


class QuoteChain:
    """One budget spans all providers, including waits for other processes."""

    def __init__(self, root, symbol, close):
        self.root = root / ".quote-policy"
        self.identity = f"{symbol}/{close.isoformat()}"
        self.started = time.time_ns()
        self.deadline = time.monotonic() + 30
        self.requests = 0
        self.round = 1
        self.attempts = []
        self.eligible = set()
        self.selected = None
        self.cooldowns = {}
        self.delay = None
        self.stop = None
        self.series = None
        self.sent = set()

    def record(self, name, start, outcome, kind=None, reason=None, status=None, retry=False, until=None):
        request = name, self.series
        if outcome in ("failed", "success"):
            retry = retry or request in self.sent
            self.sent.add(request)
        self.attempts.append(dict(
            provider=name, round=self.round, outcome=outcome, http_status=status,
            failure_kind=kind, reason=reason, cooldown_until=_stamp(until),
            elapsed_ms=round((time.monotonic() - start) * 1000), series=self.series, retry=retry))

    def cache_hit(self, name, response):
        self.record(name, time.monotonic(), "cache")
        self.attempts[-1].update(retrieved_at=response.retrieved_at, stale=response.stale,
                                 refresh_failed=response.refresh_failed)

    def final_rows(self, number):
        return {r["provider"]: r for r in self.attempts if r["round"] == number}

    def reasons(self, number):
        return "，".join(f"{NAMES[name]} {row['reason']}" for name, row in
                        self.final_rows(number).items() if row["reason"])

    def recover(self):
        if self.round != 1:
            return False
        self.eligible = {name for name, row in self.final_rows(1).items()
                         if row["failure_kind"] in TRANSIENT and self.cooldowns.get(name, 0) <= time.time()}
        if not self.eligible:
            return False
        delay = random.uniform(3, 5)
        if self.requests >= 8 or time.monotonic() + delay >= self.deadline:
            self.stop = "报价链剩余预算不足，未发起延迟重试"
            return False
        # Ignore this chain's own first-round failures when joining concurrent work.
        self.started = time.time_ns()
        try:
            self.wait(delay)
        except Skipped as exc:
            self.stop = str(exc)
            return False
        self.round, self.delay = 2, delay
        return True

    def receipt(self):
        return dict(attempts=self.attempts, retry_count=sum(r["retry"] for r in self.attempts),
                    cooldown_until=max((r["cooldown_until"] for r in self.attempts
                                        if r["cooldown_until"]), default=None),
                    selected_provider=self.selected, recovered=self.round == 2 and bool(self.selected),
                    recovery_delay_seconds=self.delay, recovery_stop=self.stop)

    @contextmanager
    def candidate(self, cache, name, close):
        if self.round == 2 and name not in self.eligible:
            raise Skipped("首轮无重试资格")
        start, offset = time.monotonic(), len(self.attempts)
        self.series = None
        try:
            with cache.quote_candidate(self, name, close):
                yield
        except Skipped as exc:
            self.record(name, start, "skipped", exc.kind, str(exc), until=exc.until)
            raise
        except Exception as exc:
            if len(self.attempts) == offset or self.attempts[-1]["outcome"] == "cache":
                self.record(name, start, "rejected", "cache" if cache.offline else "data_quality",
                            safe_reason(exc))
            elif self.attempts[-1]["outcome"] == "success":
                self.attempts[-1].update(outcome="failed", failure_kind="data_quality",
                                         reason=safe_reason(exc))
            raise
        else:
            self.selected = name
            if len(self.attempts) == offset:
                self.record(name, start, "cache")

    def remaining(self):
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise Skipped("报价链已达 30 秒预算，停止取数", "budget")
        return left

    def wait(self, delay):
        if delay >= self.remaining():
            raise Skipped("报价链剩余预算不足，已跳过等待", "budget")
        if delay > 0:
            time.sleep(delay)
            self.remaining()

    @contextmanager
    def source(self, name):
        # The kernel releases the lock on close or process death. Never replace
        # the lock inode. A separate atomic file holds the scheduling state.
        try:
            self.root.mkdir(exist_ok=True)
            lock = (self.root / f"{name}.lock").open("a+b")
        except OSError as exc:
            raise Skipped("行情调度锁不可用，已跳过该源") from exc
        with lock:
            while True:
                self.remaining()
                try:
                    _try_lock(lock)
                    break
                except OSError as exc:
                    if exc.errno not in (errno.EAGAIN, errno.EACCES):
                        raise Skipped("行情调度加锁失败，已跳过该源") from exc
                    self.wait(0.05)
            path = self.root / f"{name}.json"
            try:
                state = _load(path)
            except OSError as exc:
                raise Skipped("行情调度状态无法读取，已跳过该源") from exc
            source = Source(self, state, name)
            try:
                yield source
            except Skipped:
                raise
            except Exception as exc:
                if source.sent:
                    source.finish(safe_reason(exc))
                raise
            else:
                if source.sent:
                    source.finish("")
            finally:
                if source.sent:
                    temp = path.with_suffix(".tmp")
                    try:
                        temp.write_text(json.dumps(state, allow_nan=False), "utf8")
                        os.replace(temp, path)
                    except OSError as exc:
                        raise Skipped("行情调度状态写入失败，已停止使用该源") from exc


class Source:
    def __init__(self, chain, state, name):
        self.chain, self.state, self.name = chain, state, name
        self.sent = False
        self.refreshed = {}
        self.probe = bool(state["blocked"])
        self.shared = {}
        previous = state["recent"].get(chain.identity)
        if previous and chain.started < previous[0] <= time.time_ns():
            _, error, self.shared = previous
            if error:
                raise Skipped(f"并发请求未取得行情（{error}）", "shared_failure")

    def finish(self, error):
        state, now = self.state, time.time()
        if error:
            failures = [t for t in state["failures"] if now - t < 60]
            failures.append(now)
            if self.probe or len(failures) >= 3:
                state["blocked"] = max(state["blocked"], now + 30)
                failures.clear()
            state["failures"] = failures
            until = max(state["blocked"], state["retry_after"])
            self.chain.cooldowns[self.name] = until
            if self.chain.attempts:
                self.chain.attempts[-1]["cooldown_until"] = _stamp(until)
        elif self.probe:
            state.update(blocked=0, failures=[])
        # Only overlapping chains may share an outcome. Never replay a price
        # from this file. The cache must still verify the exact envelope.
        stamp = time.time_ns()
        recent = {k: v for k, v in state["recent"].items() if stamp - v[0] < 30_000_000_000}
        recent[self.chain.identity] = [stamp, error, self.refreshed if not error else {}]
        state["recent"] = recent

    def fetch(self, session, url, params, headers):
        chain, state = self.chain, self.state
        until = max(state["blocked"], state["retry_after"])
        if until > time.time():
            raise Skipped(f"来源冷却中，已跳过，未发起请求（至 {_stamp(until)}）", "cooldown", until)
        if chain.requests >= 8:
            raise Skipped("报价链已达 8 次请求上限，已跳过", "budget")
        if state["last"] is not None:
            chain.wait(state["last"] + INTERVAL[self.name] - time.time())
        for attempt in range(2):
            left = chain.remaining()
            timeout = (3, 8) if left >= 11 else Timeout(total=left, connect=3, read=8)
            state["last"] = time.time()
            chain.requests += 1
            self.sent = True
            start, status = time.monotonic(), None
            try:
                response = session.get(url, params=params, headers=headers, timeout=timeout,
                                       allow_redirects=False)
            except OSError as exc:
                reason, kind = _failure(exc)
            else:
                status = response.status_code
                if status == 200:
                    try:
                        data = response.json()
                        chain.remaining()
                    except ValueError as exc:
                        chain.record(self.name, start, "failed", "data_quality",
                                     "行情响应不是有效 JSON", status, bool(attempt))
                        raise RuntimeError("行情响应不是有效 JSON") from exc
                    except Skipped as exc:
                        chain.record(self.name, start, "failed", exc.kind, str(exc), status, bool(attempt))
                        raise
                    chain.record(self.name, start, "success", status=status, retry=bool(attempt))
                    return data
                reason = f"HTTP {status}"
                transient = status == 408 or (500 <= status < 600 and status != 501)
                kind = "http_transient" if transient else "http_refused"
                if status in (429, 503):
                    after = _retry_after(getattr(response, "headers", {}).get("Retry-After"), time.time())
                    if after > time.time():
                        state["retry_after"] = after
            chain.record(self.name, start, "failed", kind, reason, status, bool(attempt), state["retry_after"])
            if kind not in TRANSIENT or attempt or self.probe or chain.round == 2 or chain.requests >= 8:
                raise RuntimeError(reason)
            delay = max(random.uniform(0.8, 1.2),
                        max(state["retry_after"], state["last"] + INTERVAL[self.name]) - time.time())
            if time.monotonic() + delay >= chain.deadline:
                raise RuntimeError(f"{reason}，剩余预算不足以重试")
            chain.wait(delay)
