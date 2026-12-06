"""Build a conditional replay from sourced history, never from an empty bundle."""
from __future__ import annotations

import bisect
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from .cache import DEFAULT_UA
from .portfolio_data import EVIDENCE, SECURITIES, Ineligible, dates

CGB_URL = "https://yield.chinabond.com.cn/cbweb-pbc-web/pbc/historyQuery"
CSI_URL = "https://www.csindex.com.cn/csindex-home/perf/index-perf"
HSI_URL = "https://www.hsi.com.hk/api/wsit-hsi-ddoc-ea-public-website-proxy/v1/product-data/pub/indexes/metadata/v2"
HK_DIV_URL = "https://datacenter.eastmoney.com/securities/api/data/v1/get"


class Archive:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def get(self, name, url, params):
        body, meta = self.root / f"{name}.body", self.root / f"{name}.json"
        if body.exists() and meta.exists():
            record = json.loads(meta.read_text(encoding="utf-8"))
            if (record.get("status") == 200 and record.get("url") == url and record.get("params") == params
                    and record.get("sha256") == hashlib.sha256(body.read_bytes()).hexdigest()):
                return body.read_text(encoding="utf-8-sig")
        record = dict(url=url, params=params, retrieved_at=datetime.now(timezone.utc).isoformat())
        try:
            response = requests.get(url, params=params, headers={"User-Agent": DEFAULT_UA}, timeout=30)
            body.write_bytes(response.content)
            record.update(status=response.status_code, sha256=hashlib.sha256(response.content).hexdigest())
            response.raise_for_status()
            value = response.content.decode("utf-8-sig")
        except (requests.RequestException, UnicodeError) as exc:
            record["error"] = f"{type(exc).__name__}: {exc}"
            value = None
        meta.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        return value


def iso(value):
    if not value:
        return None
    candidate = str(value)[:10].replace("/", "-")
    try:
        return date.fromisoformat(candidate).isoformat()
    except ValueError:
        return None


def parse_cgb(html):
    """Read the labelled 10 Y column of the government curve, not another curve."""
    soup = BeautifulSoup(html, "html.parser")
    for table in soup.find_all("table"):
        rows = [[c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])] for tr in table.find_all("tr")]
        header = next((r for r in rows if "10 Y" in r and "Date" in r), None)
        if header is None:
            continue
        column = header.index("10 Y")
        output = {}
        for row in rows:
            if len(row) <= column or row[0] != "ChinaBond Government Bond Yield Curve":
                continue
            day = iso(row[1])
            if day and row[column]:
                value = float(row[column]) / 100.
                if not 0 <= value <= .3:
                    raise Ineligible(f"CGB10Y/{day}: invalid percent value")
                output[day] = value
        return output
    raise Ineligible("CGB10Y: missing labelled government 10 Y column")


def raw_prices(payload):
    result = {}
    for text in (payload.get("data") or {}).get("klines") or []:
        cells = text.split(",")
        if len(cells) < 6:
            raise Ineligible("raw daily price row has too few columns")
        day = iso(cells[0])
        if day in result:
            raise Ineligible(f"duplicate price date {day}")
        result[day] = dict(open=float(cells[1]), close=float(cells[2]), high=float(cells[3]), low=float(cells[4]), volume=float(cells[5]))
    return result


def yahoo_fx(payload):
    result = ((payload.get("chart") or {}).get("result") or [{}])[0]
    if result.get("meta", {}).get("symbol") != "HKDCNY=X" or result.get("meta", {}).get("currency") != "CNY":
        raise Ineligible("H/FX: expected HKDCNY=X in CNY per HKD")
    closes = result.get("indicators", {}).get("quote", [{}])[0].get("close", [])
    return {datetime.fromtimestamp(t, timezone.utc).date().isoformat(): float(v)
            for t, v in zip(result.get("timestamp", []), closes) if v is not None and v > 0}


def collect_aux(output, through):
    archive = Archive(Path(output) / "sources")
    jobs = []
    for year in range(2006, int(through[:4]) + 1):
        jobs.append((f"cgb-{year}", CGB_URL, dict(startDate=f"{year}-01-01", endDate=min(f"{year}-12-31", through), gjqx=0, qxId="ycqx", locale="en_US")))
    for symbol, spec in SECURITIES.items():
        if spec["market"] == "H":
            jobs.append((f"div-{symbol}", HK_DIV_URL, dict(reportName="RPT_HKF10_MAIN_DIVBASIC", columns="ALL", filter=f'(SECUCODE="{symbol}.HK")', pageSize=500, pageNumber=1)))
    jobs += [
        ("fx", "https://query1.finance.yahoo.com/v8/finance/chart/HKDCNY=X", dict(period1=1417392000, period2=int(datetime.combine(date.fromisoformat(through) + timedelta(days=1), datetime.min.time(), timezone.utc).timestamp()), interval="1d")),
        ("a-tri", CSI_URL, dict(indexCode="H00300", startDate="20150101", endDate=through.replace("-", ""))),
        ("h-tri", HSI_URL, dict(data="valueHistoryPub", indexCodes="10072.00", language="en-hk")),
        ("h-index-name", HSI_URL, dict(data="allIndexes", language="en-hk")),
    ]
    for market, code in (("A", "1.000001"), ("H", "100.HSI")):
        jobs.append((f"calendar-{market}", "https://push2his.eastmoney.com/api/qt/stock/kline/get", dict(secid=code, klt=101, fqt=0, beg="20150101", end=through.replace("-", ""), lmt=10000, fields1="f1,f2,f3,f4,f5,f6", fields2="f51,f52,f53,f54,f55,f56")))
    with ThreadPoolExecutor(max_workers=4) as pool:
        values = list(pool.map(lambda job: archive.get(*job), jobs))
    output = {}
    for job, value in zip(jobs, values):
        if value is not None:
            output[job[0]] = value if job[0].startswith("cgb-") else json.loads(value)
    return output


def evidence(gaps, market, symbol, field, detail, day=None, level="assumed"):
    item = dict(market=market, symbol=symbol, field=field, level=level, detail=detail)
    if day:
        item["date"] = day
    gaps.append(item)


def advance(day, sessions, count):
    index = bisect.bisect_left(sessions, day)
    if index >= len(sessions):
        raise Ineligible(f"{day}: settlement calendar exhausted")
    if sessions[index] != day:
        count = max(0, count - 1)
    index += count
    if index >= len(sessions):
        # Only terminal receivables may fall beyond the fetched history.
        candidate = date.fromisoformat(sessions[-1])
        remaining = index - len(sessions) + 1
        while remaining:
            candidate += timedelta(days=1)
            remaining -= candidate.weekday() < 5
        return candidate.isoformat()
    return sessions[index]


def payment_date(event, market, sessions, gaps, symbol):
    """Source date first. H ex+20 sessions is a scenario, NOT the T+2 rule."""
    for key in ("pay_date", "DIVIDEND_DATE", "PAY_DATE", "CASH_DIVIDEND_DATE"):
        supplied = iso(event.get(key))
        if supplied:
            if supplied < event["date"]:
                raise Ineligible(f"{market}/{symbol}/dividend: payment before ex-date")
            return supplied
    lag = 0 if market == "A" else 20
    day = advance(event["date"], sessions, lag)
    evidence(gaps, market, symbol, "dividend_payment", f"缺到账日；推定除权日+{lag}个本地交易日（H股并非统一派息规则）", event["date"])
    return day


def normalize_actions(raw, aux, calendars, gaps):
    actions = []
    for symbol, spec in SECURITIES.items():
        market = spec["market"]
        rows = (raw[symbol]["terms"] if market == "A" else (aux.get(f"div-{symbol}", {}).get("result") or {}).get("data", []))
        if not rows:
            raise Ineligible(f"{market}/{symbol}/dividend: missing structured distribution history")
        for index, item in enumerate(rows):
            day = iso(item.get("EX_DIVIDEND_DATE"))
            if not day or day < "2015-01-01" or day > calendars[market][-1]:
                continue
            source = "RPT_SHAREBONUS_DET" if market == "A" else "RPT_HKF10_MAIN_DIVBASIC"
            record = iso(item.get("EQUITY_RECORD_DATE"))
            known = iso(item.get("NOTICE_DATE")) or iso(item.get("PLAN_NOTICE_DATE"))
            if not known or known >= day:
                known = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
                evidence(gaps, market, symbol, "announcement_time", "公告时点不明；仅重建被动公司行动，不作选股信号", day)
            event = dict(id=f"{symbol}-{day}-{index}", symbol=symbol, date=day, known_at=known,
                         source=source, basis="pre_event_share", kind="dividend", currency="CNY" if market == "A" else "HKD")
            if market == "A":
                amount = float(item.get("PRETAX_BONUS_RMB") or 0) / 10
                bonus = float(item.get("BONUS_RATIO") or 0) / 10
                factor = 1 + float(item.get("BONUS_IT_RATIO") or ((item.get("BONUS_RATIO") or 0) + (item.get("IT_RATIO") or 0))) / 10
                event.update(amount=amount, tax_amount=amount + bonus, record_date=record or advance(day, calendars[market], -1))
                if factor != 1:
                    actions.append({**event, "id": event["id"] + "-shares", "kind": "split", "factor": factor})
                if not amount and not bonus:
                    continue
            else:
                plan = item.get("PLAN_EXPLAIN") or ""
                match = re.search(r"港[币元]\s*([0-9]+(?:\.[0-9]+)?)", plan)
                if not match:
                    raise Ineligible(f"H/{symbol}/{day}: no HKD dividend amount in source plan")
                event.update(amount=float(match.group(1)), record_date=advance(day, calendars[market], 1))
                if "计算值" in plan:
                    evidence(gaps, market, symbol, "dividend_amount", "采用来源标为计算值的港币派息额，非独立确认到账金额", day)
            event["pay_date"] = payment_date({**item, **event}, market, calendars[market], gaps, symbol)
            actions.append(event)
    return sorted(actions, key=lambda e: (e["date"], e["id"]))


def fees(symbol, day):
    market = SECURITIES[symbol]["market"]
    if market == "H":
        rate = .000027 + (.00005 if day < "2023-01-01" else .0000565) + (0 if day < "2022-01-01" else .0000015)
        return dict(other_buy_rate=rate, other_sell_rate=rate, clearing_rate=.00002 if day < "2025-06-30" else .000042,
                    clearing_min=2 if day < "2025-06-30" else 0, clearing_max=100 if day < "2025-06-30" else None)
    per_share = .0003 if symbol.startswith("6") and day < "2015-08-01" else 0.
    rate = 0. if per_share else (.0000255 if day < "2015-08-01" else (.00002 if day < "2022-04-29" else .00001))
    return dict(other_buy_rate=rate, other_sell_rate=rate, fee_per_share=per_share)


def merge_calendars(prices, calendars, fx, actions, start, end, gaps, max_stale=60):
    """Calendar-day cash ledger; execution and stale counters use the session union.

Only past observations are carried. A stale/missing bar can never be traded.
No-price sessions have explicit diagnostics rather than fabricated zero prices.
"""
    sessions = {m: sorted(set(v)) for m, v in calendars.items()}
    union = sorted(set(sessions["A"]) | set(sessions["H"]))
    fx_days = sorted(fx)
    last, last_day, stale, past_volume = {}, {}, {}, {}
    for symbol, history in prices.items():
        earlier = sorted(d for d in history if d < start)
        last[symbol] = dict(history[earlier[-1]]) if earlier else None
        last_day[symbol] = earlier[-1] if earlier else None
        stale[symbol] = 0
        past_volume[symbol] = [history[d]["volume"] for d in earlier[-20:]]
    rows = []
    for day in dates(start, end):
        is_session = day in calendars["A"] or day in calendars["H"]
        fx_index = bisect.bisect_left(fx_days, day) - 1  # daily fixing usable next day
        fx_day = fx_days[fx_index] if fx_index >= 0 else None
        fx_value = fx[fx_day] if fx_day else None
        fx_age = (date.fromisoformat(day) - date.fromisoformat(fx_day)).days if fx_day else None
        fx_sessions = bisect.bisect_right(union, day) - bisect.bisect_right(union, fx_day) if fx_day else max_stale + 1
        quotes = {}
        observed = 0
        for symbol, history in prices.items():
            spec, fresh = SECURITIES[symbol], history.get(day)
            market = spec["market"]
            if fresh:
                last[symbol], last_day[symbol], stale[symbol] = dict(fresh), day, 0
                observed += 1
            elif is_session:
                stale[symbol] += 1
            value = last[symbol]
            current_actions = [e for e in actions if e["date"] == day and e["symbol"] == symbol]
            if not fresh and value and current_actions:
                # Ex-adjust the carried price basis, otherwise a split doubles NAV.
                cash = sum(e["amount"] for e in current_actions if e["kind"] == "dividend")
                factor = 1.
                for e in current_actions:
                    if e["kind"] == "split":
                        factor *= e["factor"]
                value["close"] = max(0., (value["close"] - cash) / factor)
                evidence(gaps, market, symbol, "carry_corporate_action", "无新报价；上一收盘按已知除权/拆股调整口径", day, "carried")
            state = "open" if fresh else ("closed" if day not in calendars[market] else "stale")
            age = (date.fromisoformat(day) - date.fromisoformat(last_day[symbol])).days if last_day[symbol] else None
            if is_session and not fresh:
                evidence(gaps, market, symbol, "price_carry", f"{state}; last={last_day[symbol]}; stale_sessions={stale[symbol]}", day, "carried")
            if is_session and (value is None or stale[symbol] > max_stale):
                evidence(gaps, market, symbol, "price", f"无历史估值或陈旧超过N={max_stale}；last={last_day[symbol]}", day, "unavailable")
            rate = 1. if market == "A" else fx_value
            tradeable = bool(fresh and fresh["volume"] > 0 and fresh["high"] != fresh["low"])
            # Connect closed when mainland market closed; do not execute just because HK quotes update.
            if market == "H":
                tradeable = tradeable and day in calendars["A"]
            q = dict(state=state, open=fresh["open"] if fresh else None, close=value["close"] if value else None,
                     fx=rate, fx_buy=rate * (1.001 if market == "H" else 1) if rate else None,
                     fx_sell=rate * (.999 if market == "H" else 1) if rate else None,
                     fx_asof=day if market == "A" else fx_day, fx_stale_days=0 if market == "A" else fx_age,
                     fx_stale_sessions=0 if market == "A" else fx_sessions,
                     lot=spec["lot"],
                     buyable=tradeable, sellable=tradeable, eligible=True,
                     volume=fresh["volume"] if fresh else 0.,
                     adv20=sum(past_volume[symbol][-20:]) / len(past_volume[symbol][-20:]) if past_volume[symbol] else 0.,
                     price_asof=last_day[symbol], stale_days=age, stale_sessions=stale[symbol], **fees(symbol, day))
            if state == "open":
                q.update(sell_settle=day if market == "A" else advance(day, sessions[market], 2),
                         buy_sellable=advance(day, sessions[market], 1) if market == "A" else day)
            if fresh:
                past_volume[symbol].append(fresh["volume"])
            quotes[symbol] = q
        if is_session and observed == 0:
            evidence(gaps, "A/H", "ALL", "prices", "并集开市日全部证券无新价格", day, "unavailable")
        if is_session and fx_age and fx_age > 1:
            evidence(gaps, "H", "HKDCNY", "fx_carry", f"沿用{fx_day}；{fx_age}日/{fx_sessions}并集交易日", day, "carried")
        rows.append(dict(date=day, union_open=is_session, observed_quotes=observed,
                         withdrawable=day in calendars["A"], quotes=quotes))
    return rows


def build_bundle(raw_directory, output, through="2026-11-27", max_stale=60):
    raw_directory, output = Path(raw_directory).resolve(), Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    aux = collect_aux(output, through)
    raw, prices, gaps = {}, {}, []
    receipt = json.loads((raw_directory / "data_audit.json").read_text(encoding="utf-8"))
    for symbol, spec in SECURITIES.items():
        path = raw_directory / f"{symbol}-raw_prices.body"
        proof = next(r for r in receipt["receipts"] if r["symbol"] == symbol and r["kind"] == "raw_prices")
        if hashlib.sha256(path.read_bytes()).hexdigest() != proof["raw_sha256"]:
            raise Ineligible(f"{spec['market']}/{symbol}/prices: original response hash mismatch")
        prices[symbol] = raw_prices(json.loads(path.read_text(encoding="utf-8")))
        if not prices[symbol]:
            raise Ineligible(f"{spec['market']}/{symbol}/prices: no raw prices")
        # Eastmoney A volume is hands; HK volume is shares. Preserve native originals.
        for quote in prices[symbol].values():
            quote["volume"] *= 100 if spec["market"] == "A" else 1
        term_path = raw_directory / f"{symbol}-dividend_terms.body"
        if term_path.exists():
            proof = next(r for r in receipt["receipts"] if r["symbol"] == symbol and r["kind"] == "dividend_terms")
            if hashlib.sha256(term_path.read_bytes()).hexdigest() != proof["raw_sha256"]:
                raise Ineligible(f"{spec['market']}/{symbol}/dividend: original response hash mismatch")
        raw[symbol] = dict(terms=(json.loads(term_path.read_text(encoding="utf-8")).get("result") or {}).get("data", []) if term_path.exists() else [])
        evidence(gaps, spec["market"], symbol, "execution", "原始日线开盘成交；5%日量上限；单价全天不变不成交；未验证盘中排队或碎股价")
        evidence(gaps, spec["market"], symbol, "actions_scope", "使用结构化分红/送转史；未记录其他外部强制事件的条件场景，不证明真实世界零事件")
    calendars = {}
    for market in ("A", "H"):
        index = raw_prices(aux.get(f"calendar-{market}", {}))
        if not index:
            raise Ineligible(f"{market}/calendar: missing observed broad-index trading dates")
        calendars[market] = set(index) | {d for s, history in prices.items() if SECURITIES[s]["market"] == market for d in history}
        evidence(gaps, market, "ALL", "calendar", "交易日历由本地指数及证券历史观测日期重建；非官方逐日交易安排档案")
    actions = normalize_actions(raw, aux, {m: sorted(v) for m, v in calendars.items()}, gaps)
    fx = yahoo_fx(aux.get("fx", {}))
    evidence(gaps, "H", "ALL", "fx_execution", "采用HKDCNY日频收盘，延后一日可用；无历史券商结算汇率，兑换点差每次10BP")
    evidence(gaps, "A/H", "ALL", "settlement", "A股卖款当日可交易，证券次交易日可卖；H股卖款T+2；提款用A股开市日代理")
    evidence(gaps, "A/H", "ALL", "terminal_settlement", "资料终点以后的交收日仅按工作日外推；窗口内不提前入账")
    evidence(gaps, "A", "ALL", "bonus_shares", "送转股于除权日入账；未独立还原红股可交易日和碎股分配；不足整手继续持有")
    evidence(gaps, "H", "ALL", "connect", "按A/H共同开市日交易，假设窗口内名单资格持续；未还原节前额外关闭、额度与组合费")
    evidence(gaps, "A/H", "ALL", "fees_lots", "0.1%摩擦另加已列法定费用；手数使用组合配置，未独立核对历史手数变更和券商附加费")
    start = max(min(v) for v in prices.values())
    days = merge_calendars(prices, calendars, fx, actions, start, through, gaps, max_stale)
    coverage = {s: {field: dict(status="conditional", source="raw response receipts + evidence_gaps.csv", **{"from": start}, through=through) for field in EVIDENCE} for s in SECURITIES}
    rates = {}
    for key, html in aux.items():
        if key.startswith("cgb-"):
            rates.update(parse_cgb(html))
    if rates:
        evidence(gaps, "CNY", "CGB10Y", "publication", "中债日终公布值下一日可用；缺失日仅沿用此前值", level="carried")
    bundle = dict(schema=1, price_basis="unadjusted", allow_assumptions=True, max_stale_sessions=max_stale,
                  days=days, actions=actions, coverage=coverage, evidence_gaps=gaps,
                  target=dict(source=CGB_URL, rates=rates), source_directory=str(output / "sources"))
    a = {r["tradeDate"][:4] + "-" + r["tradeDate"][4:6] + "-" + r["tradeDate"][6:8]: float(r["close"]) for r in aux.get("a-tri", {}).get("data", []) if r.get("close")}
    hdata = aux.get("h-tri", {}).get("data", [])
    h = {r["date"]: float(r["close"]) for block in hdata if block.get("indexCode") == "10072.00" and "Gross Total Return" in block.get("indexName", "") for r in block.get("valueHistory", [])}
    h_symbol = next((s for s, spec in SECURITIES.items() if spec["market"] == "H"), None)
    if a and h and h_symbol:
        begin = max(min(a), min(h), start)
        rows, last_a, last_h = [], None, None
        for row in days:
            day = row["date"]
            last_a, last_h = a.get(day, last_a), h.get(day, last_h)
            if day >= begin and last_a and last_h:
                rows.append(dict(date=day, a_tri=last_a, h_tri=last_h, h_fx=row["quotes"][h_symbol]["fx"]))
        bundle["benchmark"] = dict(basis="gross_total_return", source=[CSI_URL, HSI_URL], **{"from": begin}, through=through, days=rows)
    evidence(gaps, "A", "H00300", "benchmark", f"官方全收益覆盖{min(a) if a else None}至{max(a) if a else None}", level="observed" if a else "unavailable")
    evidence(gaps, "H", "10072.00", "benchmark", f"官方HSCEI Gross TRI公开接口覆盖{min(h) if h else None}至{max(h) if h else None}；不能用价格指数或ETF代替缺失段", level="unavailable" if not h or min(h) > "2015-07-01" else "observed")
    (output / "normalized_bundle.json").write_text(json.dumps(bundle, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    return bundle


def target_comparison(bundle, start, end):
    rates = bundle.get("target", {}).get("rates", {})
    observed = sorted(rates)
    if not observed or start <= observed[0]:
        raise Ineligible(f"CNY/CGB10Y: 无{start}之前可用的官方10年国债值")
    rows = [r for r in bundle["days"] if start <= r["date"] <= end]
    target, previous_day, previous_rate = 1., None, None
    curve = []
    sessions = [r["date"] for r in bundle["days"] if r.get("union_open", any(q.get("state") == "open" for q in r["quotes"].values()))]
    for row in rows:
        day = row["date"]
        index = bisect.bisect_left(observed, day) - 1
        source_day = observed[index]  # same-day 17:30 release cannot inform that day's trade
        stale = bisect.bisect_right(sessions, day) - bisect.bisect_right(sessions, source_day)
        if stale > bundle.get("max_stale_sessions", 60):
            raise Ineligible(f"CNY/CGB10Y/{day}: last={source_day}，超过陈旧阈值")
        hurdle = rates[source_day] + .04
        if previous_day:
            elapsed = (date.fromisoformat(day) - date.fromisoformat(previous_day)).days
            target *= (1 + previous_rate) ** (elapsed / 365.25)
        curve.append(dict(date=day, target_nav=target, target_rate=hurdle, target_source_date=source_day,
                          target_stale_days=(date.fromisoformat(day) - date.fromisoformat(source_day)).days))
        previous_day, previous_rate = day, hurdle
    years = (date.fromisoformat(end) - date.fromisoformat(start)).days / 365.25
    return dict(target_cagr=target ** (1 / years) - 1, target_source=bundle["target"]["source"],
                target_first=observed[0], target_last=observed[-1]), curve
