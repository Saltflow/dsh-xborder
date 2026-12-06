"""Explicit daily evidence contract for fixed-allocation portfolio replay.

Provider downloads are candidates, never automatically certified account data.
All monetary quotes are unadjusted; FX is CNY per quote-currency unit.
默认组合为示例配置，非用户真实持仓；CLI 可选择独立的本地 YAML。
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests
import yaml

from .cache import DEFAULT_UA

DEFAULT_PORTFOLIO = Path(__file__).resolve().parents[1] / "data" / "portfolio_sample_kpis.yaml"
EVIDENCE = ("prices", "calendar", "actions", "connect", "execution", "fees", "fx", "forced_events")


class Ineligible(ValueError):
    """Required evidence is absent; do not emit financial results."""


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def dates(start, end):
    day = date.fromisoformat(start)
    while day <= date.fromisoformat(end):
        yield day.isoformat()
        day += timedelta(days=1)


def number(value, label, minimum=0, positive=False):
    import math
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise Ineligible(f"{label}: finite number required")
    if value < minimum or (positive and value == 0):
        raise Ineligible(f"{label}: out of range")
    return value


def load_portfolio(path=None):
    """Read explicit path > XBORDER_PORTFOLIO_CONFIG > 示例组合, without fallback."""
    source = Path(path if path is not None else os.environ.get("XBORDER_PORTFOLIO_CONFIG", DEFAULT_PORTFOLIO))
    try:
        config = yaml.safe_load(source.read_text(encoding="utf-8"))
        if not isinstance(config, dict) or config.get("schema") != 1:
            raise Ineligible("portfolio schema=1 required")
        for key in ("name", "description"):
            if not isinstance(config.get(key), str) or not config[key].strip():
                raise Ineligible(f"portfolio {key} required")
        number(config.get("initial_capital"), "initial_capital", positive=True)
        fraction = number(config.get("dividend_withdrawal_fraction"), "dividend_withdrawal_fraction")
        if fraction > 1:
            raise Ineligible("dividend_withdrawal_fraction must be <= 1")
        securities = config.get("securities")
        if not isinstance(securities, dict) or not securities:
            raise Ineligible("nonempty securities mapping required")
        for symbol, spec in securities.items():
            if not isinstance(symbol, str) or not symbol or not isinstance(spec, dict):
                raise Ineligible("security keys must be quoted strings with metadata")
            for key in ("name", "cluster", "secid", "yahoo", "listed"):
                if not isinstance(spec.get(key), str) or not spec[key].strip():
                    raise Ineligible(f"{symbol}/{key}: nonempty string required")
            if spec.get("market") not in {"A", "H"}:
                raise Ineligible(f"{symbol}: market must be A or H")
            date.fromisoformat(spec["listed"])
            number(spec.get("weight"), f"{symbol}/weight", positive=True)
            lot = number(spec.get("lot"), f"{symbol}/lot", positive=True)
            if lot != int(lot):
                raise Ineligible(f"{symbol}/lot: integer required")
        if abs(sum(s["weight"] for s in securities.values()) - 1) > 1e-10:
            raise Ineligible("portfolio weights must sum to one")
    except (OSError, yaml.YAMLError, ValueError, TypeError) as exc:
        raise Ineligible(f"portfolio config {source}: {exc}") from exc
    return config


# Keep imported mapping identities stable for the single-run manual CLI.
PORTFOLIO = load_portfolio(DEFAULT_PORTFOLIO)
SECURITIES = PORTFOLIO["securities"]


def configure_portfolio(path=None):
    """Select configuration before starting a replay/probe; invalid input stops it."""
    config = load_portfolio(path)
    SECURITIES.clear()
    SECURITIES.update(config["securities"])
    PORTFOLIO.clear()
    PORTFOLIO.update(config, securities=SECURITIES)
    return PORTFOLIO


def validate(bundle, start, end, symbols):
    """Validate evidence and every day, including explicit closed-market marks."""
    if bundle.get("schema") != 1 or bundle.get("price_basis") != "unadjusted":
        raise Ineligible("schema=1 and unadjusted prices required; adjusted-close is not cash")
    if start >= end:
        raise Ineligible("start must precede end")
    wanted = set(symbols)
    if not wanted or not wanted <= SECURITIES.keys():
        raise Ineligible("unknown or empty security pool")
    for symbol in wanted:
        if start < SECURITIES[symbol]["listed"]:
            raise Ineligible(f"{symbol}: not listed at start")
        for field in EVIDENCE:
            proof = bundle.get("coverage", {}).get(symbol, {}).get(field, {})
            accepted = {"complete", "conditional"} if bundle.get("allow_assumptions") else {"complete"}
            if (proof.get("status") not in accepted or not proof.get("source")
                    or proof.get("from", "9999") > start or proof.get("through", "") < end):
                raise Ineligible(f"{symbol}/{field}: 不可评价，缺完整区间来源证据")
    rows = bundle.get("days", [])
    keys = [r["date"] for r in rows]
    if keys != sorted(set(keys)):
        raise Ineligible("daily rows must be unique and sorted")
    selected = [r for r in rows if start <= r["date"] <= end]
    if [r["date"] for r in selected] != list(dates(start, end)):
        raise Ineligible("calendar-day ledger has gaps; do not forward-fill missing sessions")
    for row in selected:
        if row.get("union_open") and row.get("observed_quotes") == 0:
            raise Ineligible(f"A/H/{row['date']}/prices: 并集开市日全部市场无新价格")
        if not isinstance(row.get("withdrawable"), bool):
            raise Ineligible(f"{row['date']}: explicit cash-transfer calendar required")
        for symbol in wanted:
            q = row.get("quotes", {}).get(symbol, {})
            prefix = f"{SECURITIES[symbol]['market']}/{symbol}/{row['date']}"
            limit = bundle.get("max_stale_sessions", 60)
            for stale_key, field in (("stale_sessions", "price"), ("fx_stale_sessions", "fx")):
                if q.get(stale_key, 0) > limit:
                    raise Ineligible(f"{prefix}/{field}: 陈旧{q[stale_key]}个并集交易日超过N={limit}")
            if q.get("state") not in {"open", "closed", "suspended", "delisted", "stale"}:
                raise Ineligible(f"{prefix}: explicit trading state required")
            for key in ("close", "fx", "fx_buy", "fx_sell", "lot"):
                number(q.get(key), f"{prefix}/{key}", positive=key != "close")
            if q["lot"] != int(q["lot"]):
                raise Ineligible(f"{prefix}: lot must be integer")
            if not q["fx_sell"] <= q["fx"] <= q["fx_buy"]:
                raise Ineligible(f"{prefix}: invalid FX execution spread")
            if SECURITIES[symbol]["market"] == "A" and any(q[k] != 1 for k in ("fx", "fx_buy", "fx_sell")):
                raise Ineligible(f"{prefix}: A shares must be CNY")
            for key in ("buyable", "sellable", "eligible"):
                if not isinstance(q.get(key), bool):
                    raise Ineligible(f"{prefix}/{key}: explicit boolean required")
            for key in ("other_buy_rate", "other_sell_rate", "volume", "adv20"):
                number(q.get(key), f"{prefix}/{key}")
            if q["state"] == "open":
                number(q.get("open"), f"{prefix}/open", positive=True)
                for key in ("sell_settle", "buy_sellable"):
                    if date.fromisoformat(q.get(key, "")) < date.fromisoformat(row["date"]):
                        raise Ineligible(f"{prefix}: settlement precedes trade")
                if SECURITIES[symbol]["market"] == "H" and q["eligible"] and row["date"] < "2014-11-17":
                    raise Ineligible(f"{prefix}: Connect did not exist")
    if not isinstance(bundle.get("actions"), list):
        raise Ineligible("explicit company-action list required, including verified empty lists")
    event_ids = set()
    for event in bundle.get("actions", []):
        if not event.get("id") or event["id"] in event_ids:
            raise Ineligible("company-action IDs must be nonempty and unique")
        event_ids.add(event["id"])
        if event.get("symbol") not in wanted or not start <= event["date"] <= end:
            continue
        if not event.get("source"):
            raise Ineligible("company action requires source")
        if not event.get("known_at") or event["known_at"] >= event["date"]:
            raise Ineligible("company action needs evidence available before effective day")
        if event["kind"] not in {"dividend", "split", "rights_cash", "delist_cash", "forced_sale"}:
            raise Ineligible(f"unsupported action {event['id']}: 不可评价")
        if event["kind"] == "split":
            number(event.get("factor"), "split factor", positive=True)
        elif event["kind"] != "forced_sale":
            number(event.get("amount"), "cash per share")
            currency = "HKD" if SECURITIES[event["symbol"]]["market"] == "H" else "CNY"
            if event.get("currency") != currency:
                raise Ineligible("cash action needs verified quote-currency amount; do not substitute declared RMB for HKD payment")
            if date.fromisoformat(event.get("pay_date", "")) < date.fromisoformat(event["date"]):
                raise Ineligible("payment precedes entitlement")
            if event["kind"] == "dividend" and SECURITIES[event["symbol"]]["market"] == "A" and not event.get("record_date", "9999") < event["date"]:
                raise Ineligible("dividend requires the actual pre-ex record date for tax policy")
            if "tax_amount" in event:
                number(event["tax_amount"], "taxable cash plus bonus-share face value")
        # Simultaneous events must provide amounts per pre-event share.
        if event.get("basis") != "pre_event_share":
            raise Ineligible("action basis must be pre_event_share")
    return selected


def probe(destination, through="2026-11-27"):
    """Fetch raw candidates once per source, retaining failures and provenance.

EM fqt=0 is a raw-price candidate. Yahoo events lack payable-date/complete
corporate-action evidence, so neither download can certify a replay bundle.
"""
    root = Path(destination)
    root.mkdir(parents=True, exist_ok=True)
    tasks = []
    for symbol, spec in SECURITIES.items():
        if spec["market"] == "A":
            tasks.append((symbol, "dividend_terms", "https://datacenter-web.eastmoney.com/api/data/v1/get", {
                "reportName": "RPT_SHAREBONUS_DET", "columns": "ALL", "filter": f'(SECURITY_CODE="{symbol}")',
                "pageSize": 500, "pageNumber": 1,
            }))
        tasks.append((symbol, "raw_prices", "https://push2his.eastmoney.com/api/qt/stock/kline/get", {
            "secid": spec["secid"], "klt": 101, "fqt": 0, "beg": "20150101", "end": through.replace("-", ""),
            "lmt": 10000, "fields1": "f1,f2,f3,f4,f5,f6", "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
        }))
        tasks.append((symbol, "action_candidates", f"https://query1.finance.yahoo.com/v8/finance/chart/{spec['yahoo']}", {
            "period1": 1420070400, "period2": int(datetime.combine(date.fromisoformat(through) + timedelta(days=1), datetime.min.time(), timezone.utc).timestamp()),
            "interval": "1d", "events": "div,splits", "includeAdjustedClose": "true",
        }))

    def fetch(task):
        symbol, kind, url, params = task
        receipt = dict(symbol=symbol, kind=kind, url=url, params=params, retrieved_at=datetime.now(timezone.utc).isoformat())
        try:
            response = requests.get(url, params=params, headers={"User-Agent": DEFAULT_UA}, timeout=15)
            receipt.update(http_status=response.status_code, raw_sha256=hashlib.sha256(response.content).hexdigest())
            (root / f"{symbol}-{kind}.body").write_bytes(response.content)
            response.raise_for_status()
            payload = response.json()
            if kind == "raw_prices":
                lines = (payload.get("data") or {}).get("klines") or []
                receipt.update(rows=len(lines), first=lines[0].split(",")[0] if lines else None, last=lines[-1].split(",")[0] if lines else None)
                with (root / f"{symbol}-price_candidates.csv").open("w", newline="", encoding="utf-8-sig") as stream:
                    writer = csv.writer(stream)
                    writer.writerow(["date", "raw_open", "raw_close", "raw_high", "raw_low", "volume_native_unit", "turnover", "amplitude", "change_pct", "change", "turnover_pct"])
                    writer.writerows(line.split(",") for line in lines)
                if not lines:
                    raise ValueError("empty price response, not evidence of no trading")
            elif kind == "dividend_terms":
                result = payload.get("result") or {}
                receipt.update(rows=len(result.get("data") or []), pages=result.get("pages"),
                               note="PRETAX_BONUS_RMB为每10股；缺到账日，不转换为现金入账事件")
                if result.get("pages") != 1 or not result.get("data"):
                    raise ValueError("missing or paginated dividend terms; completeness not established")
            else:
                results = (payload.get("chart") or {}).get("result") or []
                events = results[0].get("events", {}) if results else {}
                receipt.update(dividends=len(events.get("dividends", {})), splits=len(events.get("splits", {})))
                if not results:
                    raise ValueError("empty Yahoo chart; no-event inference forbidden")
            receipt["status"] = "candidate_only"
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            receipt.update(status="unavailable", error=f"{type(exc).__name__}: {exc}")
        return receipt

    with ThreadPoolExecutor(max_workers=4) as pool:
        receipts = list(pool.map(fetch, tasks))
    result = dict(schema=1, status="不可评价", through=through, securities=SECURITIES, receipts=receipts,
                  gaps=["分红除权与实际到账日期及币种尚未逐笔核对", "公司行动完整性、历史港股通资格、交易日历和成交限制未认证",
                        "历史结算、整手、其他收费及可执行汇兑证据缺失", "沪深300全收益/恒生国企总回报及人民币汇率序列未认证"],
                  note="原始候选资料，不是合格回测输入；不把空事件列表当成无事件。")
    (root / "data_audit.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result
