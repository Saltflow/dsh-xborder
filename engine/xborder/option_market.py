"""Closed-session ETF options. No stale-on-error, no quote/settlement substitution."""
import json
import math
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import date, datetime, timedelta, timezone

import requests
from bs4 import BeautifulSoup

from .ah_quotes import KLINE, session_cutoff
from .cache import Cache
from .config import CACHE_DIR

SSE = "https://query.sse.com.cn/commonQuery.do?sqlId=SSE_ZQPZ_YSP_"
SINA = "https://stock.finance.sina.com.cn/futures/api/jsonp_v2.php//StockOptionDaylineService.getSymbolInfo?symbol=CON_OP_"
SHIBOR = "https://www.chinamoney.com.cn/ags/ms/cm-u-bk-shibor/ShiborHis"
DIV = "https://fundf10.eastmoney.com/fhsp_{}.html"
SYMBOLS = {"588000": "sh588000", "510300": "sh510300", "510500": "sh510500", "159915": "sz159915"}
LISTINGS = {
    "510300": ("2019-12-23", "https://www.sse.com.cn/lawandrules/sselawsrules2025/option/c/c_20250611_10781547.shtml"),
    "510500": ("2022-09-19", "https://www.sse.com.cn/aboutus/mediacenter/hotandd/c/c_20220916_5709074.shtml"),
    "159915": ("2022-09-19", "https://www.szse.cn/disclosure/notice/general/t20220916_595887.html"),
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def positive(value):
    n = float(value)
    require(math.isfinite(n) and n > 0, f"行情或条款数值无效 {value}")
    return n


def sessions(start, end):
    if end.year == 2027:
        from .option_sessions import published
        prior = sessions(start, date(2026, 12, 31)) if start.year < 2027 else []
        return prior + list(published(max(start, date(2027, 1, 1)), end))
    import exchange_calendars as ec
    cal = ec.get_calendar("XSHG", start=date(start.year - 1, 1, 1), end=date(end.year, 12, 31))
    last = min(end, cal.last_session.date())
    return [d.date().isoformat() for d in cal.sessions_in_range(start, last)] if start <= last else []


class MissingQuote(ValueError):
    """Only a known candidate with no daily print can be excluded."""


class Market:
    def __init__(self, symbol, refresh=False):
        from .option_sessions import cutoff
        require(symbol in SYMBOLS, "不支持的 ETF 期权标的")
        self.shanghai = SYMBOLS[symbol].startswith("sh")
        self.symbol = symbol
        self.today, self.cutoff = cutoff(datetime.now(timezone.utc), session_cutoff)
        self.cache = Cache(CACHE_DIR / "etf_options", force=refresh)
        self.receipts, self.history, self.events, self.unavailable = {}, {}, {}, {}
        self.verifications = {}
        self.expiry_checks = {}
        self.pool = ThreadPoolExecutor(3)
        budget = os.getenv("XBORDER_OPTION_SECONDS")
        self.deadline = time.monotonic()+float(budget) if budget else None

    def fetch(self, url, referer, parse=json.loads, *, live=False):
        key = self.cache._key(url, {"format": "events-v2"} if url == DIV.format(self.symbol) else {})
        cached = None if live else self.cache._read(key)
        now = datetime.now(timezone.utc)
        if cached and not live and not self.cache.force:
            payload, meta = cached
            stamp = datetime.fromisoformat(meta["retrieved_at"])
            if self.cutoff <= stamp <= now and meta["url"] == url:
                self.receipts[url] = dict(at=stamp.isoformat(), cache=True, sha256=meta["sha256"])
                return payload
        require(referer not in self.unavailable, self.unavailable.get(referer))
        for attempt in range(2):
            if self.deadline is not None and time.monotonic() >= self.deadline:
                raise ValueError("本次面板取数时间不足，可利用已核实缓存重试或缩短回测区间")
            try:
                response = requests.get(url, headers={"Referer": referer}, timeout=(5, 12))
                response.raise_for_status()
                payload = parse(response.content)
                require(payload, "来源返回空数据")
                break
            except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as exc:
                if getattr(getattr(exc, "response", None), "status_code", None) == 429 or (
                        attempt and isinstance(exc, requests.ConnectionError)):
                    self.unavailable[referer] = f"{referer} 连接失败或限流，本轮暂停该来源 · {type(exc).__name__}"
                    raise ValueError(f"取数失败 {url} · {exc}") from exc
                if attempt:
                    raise ValueError(f"取数失败 {url} · {exc}") from exc
                time.sleep(0.6)
        at = datetime.now(timezone.utc).isoformat()
        if live:
            import hashlib
            digest = hashlib.sha256(response.content).hexdigest()
        else:
            digest = self.cache._write(key, url, {}, payload, retrieved_at=at)
        self.receipts[url] = dict(at=at, cache=False, sha256=digest)
        return payload

    def spot(self, start, end):
        # Keep each unadjusted request under the vendor's 900-session limit.
        boundary = date.fromisoformat(end)
        split = boundary.replace(year=boundary.year-3, day=28 if end.endswith("02-29") else boundary.day)
        if start < split.isoformat():
            early = self.spot(start, (split-timedelta(days=1)).isoformat())
            late = self.spot(split.isoformat(), end)
            require(not early.keys() & late.keys(), "ETF 分段行情重复")
            return {**early, **late}
        ticker = SYMBOLS[self.symbol]
        # Shared raw daily endpoint. Dividends are already added once in history().
        data = self.fetch(f"{KLINE}?param={ticker},day,{start},{end},900,", "https://gu.qq.com/")
        bars = data["data"][ticker]["day"]
        values = {r[0]: positive(r[2]) for r in bars if positive(r[5])}
        require(bars and len(bars) == len(values) and start <= min(values) <= max(values) <= end,
                "ETF 日线缺失、重复或区间冲突")
        return values

    def dividends(self, start, end):
        def read(raw):
            soup = BeautifulSoup(raw.decode(), "html.parser")
            require(self.symbol in soup.get_text(), "分红标的冲突")
            tables = [t for t in soup.select("table") if "除息日" in t.text or "拆分折算日" in t.text]
            require(len(tables) == 2 and "每10份分红" in tables[0].text, "分红表口径未知")
            splits = re.findall(r"\d{4}-\d\d-\d\d", tables[1].text)
            rows = [r.get_text(" ", strip=True) for r in tables[0].select("tr")[1:]]
            if rows == ["暂无分红信息!"]:
                return {"events": {}, "splits": splits}
            events = {}
            for row in rows:
                match = re.search(r"\d{4}-\d\d-\d\d (\d{4}-\d\d-\d\d) 每10份派现金([\d.]+)元", row)
                require(match and match[1] not in events, "分红事件缺失或冲突")
                events[match[1]] = positive(match[2]) / 10
            require(events, "分红表为空")
            return {"events": events, "splits": splits}
        record = self.fetch(DIV.format(self.symbol), "https://fund.eastmoney.com/", read)
        self.splits = record["splits"]
        require(not any(start < d <= end for d in record["splits"]), "持有期间存在份额折算，暂停回测")
        return record["events"]

    def rate(self, day):
        data = self.fetch(f"{SHIBOR}?startDate={day}&endDate={day}", "https://www.chinamoney.com.cn/chinese/llshibor/")
        rows = data["records"]
        require(len(rows) == 1 and rows[0]["showDateCN"] == day, "Shibor 日期不符")
        return positive(rows[0]["1M"]) / 100

    def bars(self, code):
        def read(raw):
            text = raw.decode()
            rows = json.loads(text[text.index("["):text.rindex("]") + 1])
            unique = {r["d"]: r for r in rows}
            require(rows and all(unique[r["d"]] == r for r in rows), "期权日线缺失或同日冲突")
            require(list(unique) == sorted(unique), "期权日线乱序")
            return {r["d"]: [r["o"], r["c"], r["v"]] for r in rows}
        if code not in self.history:
            self.history[code] = self.fetch(SINA + code, "https://finance.sina.com.cn/", read)
        return self.history[code]

    def sz_rows(self, catalog, params, tab, expected):
        def page(i):
            url = ("https://www.szse.cn/api/report/ShowReport/data?SHOWTYPE=JSON&CATALOGID="
                   f"option_{catalog}&{params}&PAGENO={i}&TABKEY=tab{tab}")
            result = self.fetch(url, "https://www.szse.cn/")[0]
            meta = result["metadata"]
            require(meta["name"] == expected and int(meta["pageno"]) == i, "深交所分页或表名错误")
            if catalog == "hyfxzb":
                require(meta["subname"] == params.split("=")[1], "深交所合约日期错误")
            return meta, result["data"]
        meta, rows = page(1)
        rows = list(rows)
        require(0 <= int(meta["pagecount"]) <= 120, "深交所分页范围异常")
        for _, batch in self.pool.map(page, range(2, int(meta["pagecount"]) + 1)):
            rows.extend(batch)
        require(len(rows) == int(meta["recordcount"]) and
                all(int(r["rowid"]) == i for i, r in enumerate(rows, 1)), "深交所合约清单不完整")
        return rows

    def ids(self, day, *, inventory=False):
        if self.shanghai:
            url = SSE + "GGQQZSXT_YSHQ_QQFXZB_DATE_L&trade_date=" + day.replace("-", "")
            rows = self.fetch(url, "https://www.sse.com.cn/")["result"]
            require(rows and all(r["TRADE_DATE"] == day for r in rows), f"{day} 沪市清单日期缺失或冲突")
            codes = [(r["SECURITY_ID"], r["CONTRACT_ID"]) for r in rows]
            if inventory:
                require(len(dict(codes)) == len(rows) and all(re.fullmatch(
                    r"\d{6}[CP]\d{4}[A-Z]\d{5,6}[A-Z]?", name) for _, name in codes)
                    and {"510050", "510300"} <= {name[:6] for _, name in codes},
                    "沪市清单不完整，无法判断挂牌状态")
        else:
            rows = self.sz_rows("hyfxzb", "txtSearchDate=" + day, 1, "合约风险指标")
            codes = [(r["hybm"], r["hydm"]) for r in rows]
        found = [(code, name) for code, name in codes if name.startswith(self.symbol)]
        if inventory and not found:
            return {}
        require(found and len(found) == len(dict(found)) == len(set(n for _, n in found)),
                f"{day} 合约身份缺失或重复")
        for code, name in found:
            prefix = "1" if self.shanghai else "9"
            require(re.fullmatch(prefix+r"\d{7}", code) and re.fullmatch(r"\d{6}[CP]\d{4}[A-Z]\d{5,6}[A-Z]?", name),
                    f"{day} 合约编码不明 {name}")
        return dict(found)

    def changes(self, day, adjustment=False):
        key = (day, adjustment)
        if key not in self.events:
            if self.shanghai:
                kind = "HYTZ" if adjustment else "HYXG"
                url = SSE + f"OPTZSXT_ADJUST_INFO_{kind}_SEARCH_L&securityCode={self.symbol}&adjustDate=" + day.replace("-", "")
                rows = self.fetch(url, "https://www.sse.com.cn/")["result"]
                types = {r["SECURITY_ID"]: r["CALL_OR_PUT"] for r in rows}
                entries = [(r["SECURITY_ID"], r["CONTRACT_ID"], r["START_DATE"], r["EXPIRE_DATE"],
                            r["CONTRACT_UNIT"], r["EXERCISE_PRICE"], r["ADJUST_DATE"]) for r in rows]
            else:
                rows = self.sz_rows("hybg", f"txtKsrq={day}&txtZzrq={day}", 3 if adjustment else 1,
                                    "合约调整" if adjustment else "合约挂牌")
                types = {r["hybm"]: r["hylx"] for r in rows} if not adjustment else {}
                entries = [(r["hybm"], r["hydm"], None if adjustment else day, r["dqrq"],
                            r["hydw"], r["xqjg"], r["jyrq"]) for r in rows]
            book = {}
            for code, name, listed, expiry, unit, strike, effective in entries:
                if not name.startswith(self.symbol):
                    continue
                expiry = date.fromisoformat(expiry).isoformat()
                kind = "认购" if name[6] == "C" else "认沽"
                if not adjustment:
                    require(kind == types[code], f"合约方向冲突 {code}")
                    require(int(name[12:]) == round(positive(strike)*1000), f"行权价冲突 {code}")
                require(code not in book and date.fromisoformat(effective).isoformat() == day
                        and name[7:11] == expiry[2:4] + expiry[5:7] and positive(unit).is_integer()
                        and name[6] in "CP", f"合约条款冲突 {code} {day}")
                book[code] = dict(code=code, name=name, side=name[6], strike=positive(strike),
                                  listed=date.fromisoformat(listed).isoformat() if listed else None,
                                  expiry=expiry, unit=int(unit), effective=day)
            if adjustment and self.shanghai:
                for row in rows:
                    if row["SECURITY_ID"] in book:
                        book[row["SECURITY_ID"]]["original_name"] = row.get("ORG_CONTRACT_ID")
            self.events[key] = book
        return self.events[key]

    def adjust(self, leg, day):
        new = self.changes(day, True).get(leg["code"])
        require(new and new["side"] == leg["side"] and new["unit"] != leg["unit"],
                f"{day} 缺少可信调整记录 {leg['code']}")
        if new["expiry"] != leg["expiry"]:
            # SSE can roll a holiday expiry after listing. Require the dated
            # adjustment itself, an exact prior contract and the next open day.
            old, revised = leg["expiry"], new["expiry"]
            require(self.shanghai and new.get("original_name") == leg["name"]
                    and day <= old < revised and old[:7] == revised[:7]
                    and sessions(date.fromisoformat(old), date.fromisoformat(revised)) == [revised],
                    f"{day} 合约到期日冲突 {leg['code']} {old} → {revised}")
            self.expiry_checks[leg["code"]] = dict(day=day, original=old, revised=revised,
                                                    source="上交所合约调整记录和交易日历")
        return {**leg, **new, "listed": leg["listed"]}

    def verify_listing(self, code, first, codes):
        """Separate first observed trade from first listing, using dated exchange evidence."""
        day = date.fromisoformat(first)
        previous = sessions(day-timedelta(days=18), day)[:-1]
        require(previous, f"{code} 首日前交易日不明")
        listed_name = self.ids(first).get(code)
        require(listed_name, f"{code} 首根日线与交易所清单冲突 {first}")
        prior = self.ids(previous[-1])
        source = "交易所挂牌记录"
        leg = None
        if code in prior:
            for d in reversed(previous):
                leg = self.changes(d).get(code)
                if leg:
                    require(leg["name"] == listed_name, f"{code} 首个成交日合约身份冲突")
                    break
        elif self.shanghai and listed_name[11] == "M" and listed_name == codes[code]:
            # The official standard series identifies both the strike and the delivery month.
            same = {k for k, v in prior.items() if v[7:12] == listed_name[7:12] and codes.get(k) == v}
            peers = []
            for k in sorted(same):
                if k not in self.history:
                    continue
                d = min(self.history[k])
                row = self.changes(d).get(k) if d < first else None
                if row and row["name"] == prior[k]:
                    peers.append(row)
            terms = {(x["expiry"], x["unit"]) for x in peers}
            require(len(terms) == 1 and {x["side"] for x in peers} == {"C", "P"},
                    f"{code} 标准合约到期日、单位缺乏同系列双向挂牌证据")
            expiry, unit = terms.pop()
            source = f"上交所 {previous[-1]} 与 {first} 逐日清单、标准交易代码及同期购沽挂牌记录"
            leg = dict(code=code, name=listed_name, side=listed_name[6], strike=positive(listed_name[12:])/1000,
                       listed=first, expiry=expiry, unit=unit, effective=first, verified_with=[x["code"] for x in peers])
        require(leg and leg["listed"] <= first, f"{code} 交易所挂牌证据不足，首根日线 {first}")
        self.verifications[code] = dict(first_bar=first, listed=leg["listed"], source=source,
                                        reason="首根日线当天未检索到挂牌条目", terms=leg)
        return leg

    def terms(self, day, code, name, dividends, codes=None):
        bars = self.bars(code)
        first = min(bars)
        require(first <= day, f"{code} 缺历史挂牌信息")
        leg = self.changes(first).get(code)
        if not leg and codes:
            leg = self.verify_listing(code, first, codes)
        require(leg and leg["listed"] <= first, f"{code} 挂牌日期与日线不一致 {first}")
        for ex in sorted(dividends):
            if leg["listed"] < ex <= day:
                leg = self.adjust(leg, ex)
        require(leg["name"] == name and day <= leg["expiry"] and leg["strike"] > 0,
                f"{day} 合约身份变化未核实 {code}")
        return leg

    def quote(self, day, code, opening=False):
        bar = self.bars(code).get(day)
        if bar is None:
            raise MissingQuote(f"{day} 无日线 {code}")
        volume = float(bar[2])
        require(volume >= 0 and volume.is_integer(), f"{day} 成交量错误 {code}")
        if not volume:
            raise MissingQuote(f"{day} 无成交 {code}")
        return positive(bar[0 if opening else 1]), int(volume)

    def chain(self, day, dividends, window=None):
        codes = self.ids(day)
        # Preselect expiry months; the exchange record determines actual eligibility.
        if window:
            start, end = (date.fromisoformat(day) + timedelta(days=n) for n in window)
            # Fourth Wednesday or later. Avoid downloading the next month's contracts prematurely.
            def possible(month):
                first = date(2000 + int(month[:2]), int(month[2:]), 1)
                earliest = first + timedelta(days=21 + (2-first.weekday()) % 7)
                return first.year*12+first.month >= start.year*12+start.month and earliest <= end
            codes = {k: v for k, v in codes.items() if possible(v[7:11])}
        futures = {c: self.pool.submit(self.bars, c) for c in codes}
        wait(futures.values())
        legs, gaps, excluded = [], [], []
        for code, name in codes.items():
            try:
                futures[code].result()
                leg = self.terms(day, code, name, dividends, codes)
                if window and not start.isoformat() <= leg["expiry"] <= end.isoformat():
                    continue
                try:
                    close, volume = self.quote(day, code)
                except MissingQuote as exc:
                    if not window:
                        raise
                    excluded.append(dict(day=day, code=code, expiry=leg["expiry"], reason=str(exc)))
                    continue
                legs.append(dict(leg, close=close, volume=volume))
            except (ValueError, KeyError, TypeError, IndexError) as exc:
                gaps.append(f"{code} · {exc}")
        if excluded and (not legs or min(x["expiry"] for x in excluded) < min(x["expiry"] for x in legs)):
            gaps.append(f"{day} 最近到期月全部缺报价，停止筛选")
        return sorted(legs, key=lambda r: (r["expiry"], r["strike"], r["side"])), gaps, excluded
