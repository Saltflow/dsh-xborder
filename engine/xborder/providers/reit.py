"""On-demand REIT sources. Prefixes are candidates; fund metadata establishes type."""
from __future__ import annotations

import hashlib
import io
import re
from datetime import date, datetime, timezone
from decimal import Decimal

from ..cache import Cache, DataUnavailable
from ..models import Company
from ..reit_data import (ReitData, ReitFund, ReitRights, assign_scopes,
                         decimal_text, period_coverage, restore_quarters)
from .reit_tables import compact, parse_distribution, parse_quarter
from ..reit_errors import ReitError, acquisition_error, pdf_reader

BASE = "https://datacenter-web.eastmoney.com/api/data/v1/get"
BASIC = "RPT_REITS_BS_BASICINFO"
CONTRACT = "RPT_REITS_BS_BASICINFONCLOB"
ANNOUNCEMENTS = "https://api.fund.eastmoney.com/f10/JJGG"


def reit_candidate(raw):
    return bool(re.fullmatch(r"(?:508|180)\d{3}(?:\.(?:SH|SS|SZ))?", raw.strip().upper()))


def provenance(response, params=None):
    import requests
    return {"url": requests.Request("GET", response.url, params=params).prepare().url,
            "retrieved_at": response.retrieved_at, "http_status": response.status,
            "sha256": response.sha256, "from_cache": response.from_cache,
            "stale": response.stale, "refresh_failed": response.refresh_failed}


class ReitProvider:
    def __init__(self, cache: Cache):
        self.cache = cache
        self.sources = []
        self.gaps = []
        self.errors = []

    def get_json(self, url, **kwargs):
        try:
            return self.cache.get_json(url, **kwargs)
        except Exception as exc:
            raise acquisition_error(exc, url) from exc

    def table(self, code, report):
        params = {"reportName": report, "columns": "ALL",
                  "filter": f'(SECURITY_CODE="{code}")', "pageSize": 5, "pageNumber": 1}
        response = self.get_json(BASE, params=params)
        source = provenance(response, params)
        self.sources.append(source)
        payload = response.payload
        rows = (payload.get("result") or {}).get("data") or []
        matching = [r for r in rows if str(r.get("SECURITY_CODE")) == code]
        if payload.get("success") is not True or len(matching) != 1:
            raise DataUnavailable(f"REIT metadata unavailable: {source['url']} {payload!r}")
        return matching[0], source

    def resolve(self, raw):
        code = raw.strip().upper().split(".")[0]
        basic, source = self.table(code, BASIC)
        kind = str(basic.get("SECURITY_TYPE") or "").upper()
        secucode = basic.get("SECUCODE", "")
        if ("REIT" not in kind or secucode not in (code + ".SH", code + ".SZ")
                or not basic.get("SECURITY_NAME")):
            raise DataUnavailable(f"{code}: unknown fund type/identity; not ETF fallback")
        exchange = "SSE" if secucode.endswith(".SH") else "SZSE"
        if "." in raw and raw.upper().split(".")[-1].replace("SS", "SH") != secucode.split(".")[1]:
            raise ValueError("REIT exchange suffix conflicts with source")
        key = secucode.replace(".SH", ".SS")
        return Company(key=key, name=basic["SECURITY_NAME"], name_en="",
                       market="A", exchange=exchange, sector="fund", subsector="reit",
                       financial_currency="CNY", price_currency="CNY", fiscal_year_end="12-31",
                       yahoo=key, eastmoney=secucode, description="Source-identified REIT",
                       instrument_type="reit", identity_metadata={"reit_basic": basic, "source": source})

    def pdf(self, url, limit):
        """Cache only the bounded extracted pages with raw PDF hash; no full-report text."""
        key = self.cache._key(url, {"pages": limit, "parser": "reit-tables-1"})
        cached = self.cache._read(key)
        if cached and (self.cache.offline or (not self.cache.force and self.cache._is_fresh(cached[1]))):
            payload, meta = cached
            source = {**payload["source"], "from_cache": True,
                      "stale": not self.cache._is_fresh(meta)}
            self.sources.append(source)
            return payload["pages"], source
        if self.cache.offline:
            raise DataUnavailable(f"offline REIT PDF cache miss: {url}")
        PdfReader = pdf_reader()  # Check before downloading any PDF; never turn this into a sample gap.
        try:
            response = self.cache.session.get(url, timeout=30)
            response.raise_for_status()
            if not response.content.startswith(b"%PDF"):
                raise ReitError("parse_failed", f"来源未返回 PDF：{url}", url=url)
            reader = PdfReader(io.BytesIO(response.content))
            pages = [reader.pages[i].extract_text() for i in range(min(limit, len(reader.pages)))]
        except Exception as exc:
            raise acquisition_error(exc, url) from exc
        source = {"url": url, "retrieved_at": datetime.now(timezone.utc).isoformat(),
                  "http_status": response.status_code, "sha256": hashlib.sha256(response.content).hexdigest(),
                  "from_cache": False, "stale": False, "pages_checked": len(pages)}
        self.cache._write(key, url, {"pages": limit, "parser": "reit-tables-1"}, {"pages": pages, "source": source})
        self.sources.append(source)
        return pages, source

    def announcements(self, code, quarter_limit=5):
        rows = []
        # Bounded, code-filtered scan; stop once the requested quarterly evidence is present.
        for page in range(1, 4):
            params = {"fundcode": code, "pageIndex": page, "pageSize": 30, "type": 0}
            response = self.get_json(ANNOUNCEMENTS, params=params,
                                          headers={"Referer": "https://fundf10.eastmoney.com/"})
            self.sources.append(provenance(response, params))
            payload = response.payload
            if payload.get("ErrCode") != 0:
                raise ReitError("source_unavailable", f"公告接口返回失败：{payload!r}", url=ANNOUNCEMENTS)
            batch = payload.get("Data") or []
            rows.extend(r for r in batch if r.get("FUNDCODE") == code)
            quarter_count = sum(bool(re.search(r"20\d{2}年第\s*[1-4]\s*季度报告$", r.get("TITLE", ""))) for r in rows)
            if len(batch) < 30 or quarter_count >= quarter_limit:
                break
        return sorted(rows, key=lambda r: (r["PUBLISHDATE"], r["ID"]), reverse=True)

    def quote(self, company):
        params = {"secid": ("1." if company.exchange == "SSE" else "0.") + company.key[:6],
                  "fields": "f43,f57,f58,f86", "fltt": 2}
        response = self.get_json("https://push2.eastmoney.com/api/qt/stock/get", params=params)
        source = provenance(response, params)
        self.sources.append(source)
        row = response.payload.get("data") or {}
        price = decimal_text(row.get("f43"))
        stamp = row.get("f86")
        valid = str(row.get("f57")) == company.key[:6] and price is not None and Decimal(price) > 0 and isinstance(stamp, (int, float)) and stamp > 0
        return {"price": price if valid else None, "currency": "CNY",
                "timestamp": datetime.fromtimestamp(stamp, timezone.utc).isoformat() if valid else None,
                "status": "observed_quote_not_trade_validation" if valid else "unavailable",
                "source": source}

    def load(self, company, as_of=None, quarter_limit=5):
        as_of = as_of or date.today().isoformat()
        code = company.key[:6]
        basic, basic_source = self.table(code, BASIC)
        contract, contract_source = self.table(code, CONTRACT)
        founded = str(basic.get("FOUND_DATE") or "")[:10]
        if not founded:
            raise DataUnavailable("REIT founding date missing")
        try:
            quote = self.quote(company)
        except (DataUnavailable, ValueError) as exc:
            quote = {"price": None, "timestamp": None, "currency": "CNY", "status": "unavailable"}
            self.gaps.append(f"quote: {exc}")
            self.errors.append(acquisition_error(exc, "quote").to_dict())
        notices = [r for r in self.announcements(code, quarter_limit) if r["PUBLISHDATE"][:10] <= as_of]
        periods, distributions, events = [], [], []
        selected_quarters = [r for r in notices if re.search(r"20\d{2}年第\s*[1-4]\s*季度报告$", r["TITLE"])][:quarter_limit]
        selected_distributions = [r for r in notices if "收益分配" in r["TITLE"] and "公告" in r["TITLE"]][:1]
        if not selected_quarters:
            raise ReitError("no_reports", f"{code}：定向公告列表中没有截至 {as_of} 的季度报告；不代表全历史无报告",
                            url=ANNOUNCEMENTS)
        quarter_errors = []
        for notice in selected_quarters + selected_distributions:
            url = "https://pdf.dfcfw.com/pdf/H2_" + notice["ID"] + "_1.pdf"
            try:
                quarter = notice in selected_quarters
                pages, source = self.pdf(url, 8 if quarter else 3)
                notice = {**notice, "source": source}
                if quarter:
                    period, changes = parse_quarter(pages, notice, founded)
                    if period.available is None and period.ytd_available is None:
                        raise ReitError("parse_failed", f"{period.end} 缺可解析字段 available/ytd_available", url=url)
                    periods.append(period)
                    events.extend(changes)
                else:
                    distributions.append(parse_distribution(pages, notice, as_of))
            except Exception as exc:  # retain a partial record, never invent source fields
                error = acquisition_error(exc, url)
                if error.code == "dependency_missing":
                    raise error
                self.errors.append(error.to_dict())
                if quarter:
                    quarter_errors.append(error)
                self.gaps.append(str(error))
        if not periods and quarter_errors:
            error = next((e for e in quarter_errors if e.code == "source_unavailable"), quarter_errors[0])
            raise ReitError(error.code, error.message, errors=self.errors)
        events = list({(e["kind"], e["date"]): e for e in events}.values())
        periods = assign_scopes(sorted(periods, key=lambda p: p.end), events)
        if any("资产并表日尚未核实" in gap for p in periods for gap in p.gaps):
            for p in periods:
                p.asset_scope = "unverified"
        periods = restore_quarters(periods)
        shares = decimal_text(basic.get("TOTAL_SHARE"))
        expansion = decimal_text(basic.get("TOTAL_SHARE_KM"))
        exact = Decimal(shares) + Decimal(expansion or "0") if shares else None
        rounded = decimal_text(basic.get("NEW_SHARE"))
        latest = periods[-1] if periods else None
        # NEW_SHARE is rounded in hundred-million units; it is a check, never the numerator.
        valid = exact is not None and exact > 0 and exact == exact.to_integral_value()
        if rounded is not None and exact is not None:
            valid = valid and abs(exact - Decimal(rounded) * 100000000) <= 500000
        if latest and latest.shares is not None and exact != latest.shares:
            valid = False
            self.gaps.append("精确份额来源冲突：基础资料初始+扩募与最新季报不同")
        if not valid:
            self.gaps.append("当前精确份额未核实；未使用NEW_SHARE舍入值")
        fund = ReitFund(code, basic["SECURITY_NAME"], company.exchange, founded,
                        str(basic.get("LISTING_DATE") or "")[:10] or None,
                        basic.get("DURATION_EXPIRE"), int(exact) if valid else None,
                        latest.end if latest else founded,
                        "TOTAL_SHARE + TOTAL_SHARE_KM；季报交叉核对（如有），非NEW_SHARE",
                        quote, basic_source)
        raw_terms = str(contract.get("OTHER_INVEST_STRATEGY") or "")
        terms = [s.strip() for s in re.split(r"(?<=[。；])", raw_terms)
                 if re.search("土地|期限|寿命|无偿|受让|续期|经营权", s)]
        rights = ReitRights(str(basic.get("ITEM_NAME") or "").split(","),
                            basic.get("ITEM_TYPE"), terms, str(contract.get("NOTICE_DATE") or "")[:10] or None,
                            {**contract_source, "field": "OTHER_INVEST_STRATEGY",
                             "contract_term_summary": contract.get("CONTRACT_EXPIRE_EXPLAIN")})
        gaps = [*self.gaps, *(g for p in periods for g in p.gaps)]
        if not periods:
            gaps.append("无完整季度：尚无可用的成立后季度表；不填充预测")
        if not distributions:
            gaps.append("本次定向公告列表未取得可解析的收益分配公告，不等于全历史无分派")
        return ReitData(fund, periods, distributions, rights, events,
                        {**period_coverage(periods), "errors": self.errors}, gaps, self.sources, as_of)
