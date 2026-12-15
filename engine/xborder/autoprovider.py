"""Automatic A-share provisioning for tickers outside the curated universe.

The curated universe is a quality shortcut, not a coverage limit.  For an
unknown A-share code this module fetches the Eastmoney company profile,
classifies the industry into an existing valuation model, and discovers peers
from the company's most specific industry board.  If the industry is outside
the three specialised models, a transparent generic operating model is used.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from .cache import Cache, DataUnavailable
from .config import Settings
from .identity import known_company
from .mineral import resource_activity
from .models import Company
from .providers.etf import EtfProvider
from .providers.us import is_us_input, resolve_us
from .universe import etf_listing_key, is_a_share_etf_code

logger = logging.getLogger(__name__)

EM_BASE = "https://datacenter.eastmoney.com/securities/api/data/v1/get"
PUSH_BASE = "https://push2.eastmoney.com/api/qt/clist/get"
PROFILE_REPORT = "RPT_F10_BASIC_ORGINFO"
BOARD_REPORT = "RPT_F10_CORETHEME_BOARDTYPE"
HK_PROFILE_REPORT = "RPT_HKF10_INFO_ORGPROFILE"
HK_MAIN_REPORT = "RPT_HKF10_FN_GMAININDICATOR"
PUSH_BATCH = "https://push2.eastmoney.com/api/qt/ulist.np/get"
FINANCIAL_TAGS = ("银行", "保险", "证券", "多元金融", "金融服务")
ENERGY_TAGS = ("煤炭", "石油", "天然气", "电力", "公用事业", "燃气", "能源", "油服", "核电", "水电", "风电", "光伏")
CONSUMER_TAGS = ("食品", "饮料", "白酒", "啤酒", "消费", "零售", "家用", "纺织", "服装", "农牧", "餐饮", "旅游", "酒店", "教育", "传媒")
GENERIC_PREFIXES = ("电力设备",)


def _to_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _normalize_a_share(raw: str) -> tuple[str, str, str]:
    """Return ``(code, secucode, exchange)`` for an A-share input."""

    value = raw.strip().upper()
    if value.endswith((".SH", ".SS")):
        code = value.rsplit(".", 1)[0]
        suffix = "SH"
    elif value.endswith(".SZ"):
        code = value.rsplit(".", 1)[0]
        suffix = "SZ"
    elif re.fullmatch(r"\d{6}", value):
        code = value
        suffix = "SH" if code.startswith(("6", "9")) else "SZ" if code.startswith(("0", "3")) else ""
    else:
        raise ValueError(
            f"{raw!r} 不是可自动识别的 A 股代码；目前自动覆盖 A 股，"
            "港股/美股/新加坡/日本请使用内置代码。"
        )
    if not re.fullmatch(r"\d{6}", code) or not suffix:
        raise ValueError(f"{raw!r} 不是有效的 A 股代码")
    return code, f"{code}.{suffix}", "SSE" if suffix == "SH" else "SZSE"


def _normalize_hk(raw: str) -> tuple[str, str, str]:
    """Return ``(code5, key, yahoo)`` for a Hong Kong input.

    Internally the curated universe uses four-digit keys such as ``0883.HK``;
    Eastmoney wants the five-digit form (``00883``) and Yahoo the four-digit
    form (``0883.HK``).
    """

    value = raw.strip().upper()
    if value.endswith(".HK"):
        bare = value[:-3]
    elif re.fullmatch(r"\d{4,5}", value):
        bare = value
    else:
        raise ValueError(f"{raw!r} 不是可自动识别的港股代码")
    if not re.fullmatch(r"\d{4,5}", bare):
        raise ValueError(f"{raw!r} 不是有效的港股代码")
    code5 = bare.zfill(5)
    code4 = code5.lstrip("0").zfill(4)
    return code5, f"{code4}.HK", f"{code4}.HK"


def _is_hk_input(raw: str) -> bool:
    value = raw.strip().upper()
    return value.endswith(".HK") or bool(re.fullmatch(r"\d{4,5}", value))


def _classify(industry: str) -> tuple[str, str]:
    text = industry or ""
    leaf = text.split("-")[-1]
    activity = resource_activity(leaf)
    if activity in ("mineral_mining", "resource_downstream"):
        return "generic", leaf
    if "电力设备" in text or text.startswith(GENERIC_PREFIXES):
        return "generic", text.split("-")[-1] or "other"
    if any(tag in text for tag in FINANCIAL_TAGS):
        return "financial", text.split("-")[-1] or "financial"
    if any(tag in text for tag in ENERGY_TAGS):
        return "energy", text.split("-")[-1] or "energy"
    if any(tag in text for tag in CONSUMER_TAGS):
        return "consumer", text.split("-")[-1] or "consumer"
    return "generic", text.split("-")[-1] or "other"


class AutoProvisioner:
    def __init__(self, cache: Cache):
        self.cache = cache

    def _profile(self, secucode: str) -> dict[str, Any]:
        params = {
            "reportName": PROFILE_REPORT,
            "columns": "ALL",
            "filter": f'(SECUCODE="{secucode}")',
            "pageNumber": 1,
            "pageSize": 10,
            "source": "HSF10",
            "client": "PC",
        }
        response = self.cache.get_json(EM_BASE, params=params)
        payload = response.payload
        result = payload.get("result") if isinstance(payload, dict) else None
        rows = result.get("data") if isinstance(result, dict) else None
        if not rows:
            raise ValueError(
                f"没有找到 {secucode} 的 A 股公司资料；请检查代码，或稍后重试。"
            )
        return rows[0]

    def _industry_board(self, secucode: str) -> str | None:
        params = {
            "reportName": BOARD_REPORT,
            "columns": "ALL",
            "filter": f'(SECUCODE="{secucode}")',
            "pageNumber": 1,
            "pageSize": 100,
            "source": "HSF10",
            "client": "PC",
        }
        try:
            response = self.cache.get_json(EM_BASE, params=params)
        except DataUnavailable:
            return None
        payload = response.payload
        result = payload.get("result") if isinstance(payload, dict) else None
        rows = result.get("data") if isinstance(result, dict) else None
        if not rows:
            return None
        ranked = []
        for row in rows:
            level = _to_float(row.get("BOARD_LEVEL"))
            code = row.get("NEW_BOARD_CODE")
            if level is not None and code:
                ranked.append((level, str(code)))
        if not ranked:
            return None
        return max(ranked, key=lambda item: item[0])[1]

    def _a_industry_rows(self, industry: str) -> list[dict[str, Any]]:
        """A-share fallback when the industry-board quote endpoint is down."""

        rows: list[dict[str, Any]] = []
        for page in range(1, 3):
            params = {
                "reportName": PROFILE_REPORT,
                "columns": "SECUCODE,SECURITY_CODE,SECURITY_NAME_ABBR,ORG_NAME_EN,EM2016,INDUSTRYCSRC1",
                "filter": f'(EM2016="{industry}")',
                "pageNumber": page,
                "pageSize": 100,
                "source": "HSF10",
                "client": "PC",
            }
            try:
                response = self.cache.get_json(EM_BASE, params=params)
            except DataUnavailable:
                break
            payload = response.payload
            result = payload.get("result") if isinstance(payload, dict) else None
            batch = result.get("data") if isinstance(result, dict) else None
            if not batch:
                break
            rows.extend(batch)
            if len(batch) < 100:
                break
        return rows

    def _a_quotes(self, codes: list[str]) -> dict[str, dict[str, Any]]:
        quotes: dict[str, dict[str, Any]] = {}
        for start in range(0, len(codes), 50):
            chunk = codes[start : start + 50]
            secids = ",".join(
                f"{'1' if code.startswith(('6', '9')) else '0'}.{code}"
                for code in chunk
            )
            try:
                response = self.cache.get_json(
                    PUSH_BATCH,
                    params={"secids": secids, "fields": "f12,f14,f20,f21"},
                )
            except DataUnavailable:
                continue
            payload = response.payload
            data = payload.get("data") if isinstance(payload, dict) else None
            for row in (data or {}).get("diff") or []:
                if isinstance(row, dict) and row.get("f12"):
                    quotes[str(row["f12"])] = row
        return quotes

    def _board_members(self, board_code: str) -> list[dict[str, Any]]:
        params = {
            "pn": 1,
            "pz": 60,
            "po": 1,
            "np": 1,
            "fltt": 2,
            "invt": 2,
            "fid": "f20",
            "fs": f"b:{board_code}",
            "fields": "f12,f14,f20,f21,f9,f23,f115",
        }
        try:
            response = self.cache.get_json(
                PUSH_BASE, params=params, headers={"Referer": "https://quote.eastmoney.com/"}
            )
        except DataUnavailable:
            return []
        payload = response.payload
        data = payload.get("data") if isinstance(payload, dict) else None
        rows = data.get("diff") if isinstance(data, dict) else None
        return [row for row in rows or [] if isinstance(row, dict)]

    def _peer_company(self, row: dict[str, Any], target: Company) -> Company | None:
        code = str(row.get("f12") or "")
        if not re.fullmatch(r"\d{6}", code) or code == target.key.split(".")[0]:
            return None
        suffix = ".SS" if code.startswith(("6", "9")) else ".SZ"
        name = str(row.get("f14") or code)
        return Company(
            key=f"{code}{suffix}",
            name=name,
            name_en=name,
            market="A",
            exchange="SSE" if suffix == ".SS" else "SZSE",
            sector=target.sector,
            subsector=target.subsector,
            financial_currency="CNY",
            price_currency="CNY",
            fiscal_year_end="12-31",
            yahoo=f"{code}{suffix}",
            eastmoney=f"{code}.{'SH' if suffix == '.SS' else 'SZ'}",
            description=f"自动识别的同行业公司（{target.subsector}）",
            business_tags=target.business_tags,
        )

    def _hk_profile(self, code5: str) -> dict[str, Any]:
        params = {
            "reportName": HK_PROFILE_REPORT,
            "columns": "ALL",
            "filter": f'(SECURITY_CODE="{code5}")',
            "pageNumber": 1,
            "pageSize": 5,
            "source": "F10",
            "client": "PC",
        }
        response = self.cache.get_json(EM_BASE, params=params)
        payload = response.payload
        result = payload.get("result") if isinstance(payload, dict) else None
        rows = result.get("data") if isinstance(result, dict) else None
        if not rows:
            raise ValueError(f"没有找到 {code5}.HK 的港股公司资料；请检查代码。")
        return rows[0]

    def _hk_currency(self, code5: str) -> str:
        params = {
            "reportName": HK_MAIN_REPORT,
            "columns": "SECURITY_CODE,REPORT_DATE,CURRENCY,CURRENCY_ABBR",
            "filter": f'(SECURITY_CODE="{code5}")',
            "pageNumber": 1,
            "pageSize": 5,
            "sortColumns": "REPORT_DATE",
            "sortTypes": -1,
            "source": "F10",
            "client": "PC",
        }
        try:
            response = self.cache.get_json(EM_BASE, params=params)
            payload = response.payload
            result = payload.get("result") if isinstance(payload, dict) else None
            rows = result.get("data") if isinstance(result, dict) else None
            if rows:
                abbr = str(rows[0].get("CURRENCY_ABBR") or "").upper()
                if abbr:
                    return abbr
                return {
                    "人民币": "CNY",
                    "港元": "HKD",
                    "美元": "USD",
                    "新加坡元": "SGD",
                    "日元": "JPY",
                }.get(str(rows[0].get("CURRENCY") or ""), "")
        except DataUnavailable:
            pass
        # Banks often have no GMAININDICATOR rows; read the statement currency.
        try:
            response = self.cache.get_json(
                EM_BASE,
                params={
                    "reportName": "RPT_HKF10_FN_INCOME",
                    "columns": "CURRENCY_CODE,CURRENCY",
                    "filter": f'(SECURITY_CODE="{code5}")(REPORT_DATE=\'2025-12-31\')',
                    "pageNumber": 1,
                    "pageSize": 5,
                    "source": "F10",
                    "client": "PC",
                },
            )
            payload = response.payload
            result = payload.get("result") if isinstance(payload, dict) else None
            rows = result.get("data") if isinstance(result, dict) else None
            if rows:
                abbr = str(rows[0].get("CURRENCY_CODE") or "").upper()
                if abbr:
                    return abbr
        except DataUnavailable:
            pass
        # Both currency lookups failed: do not guess HKD.  An unknown reporting
        # currency must stay unknown so the pipeline can suspend FX valuation
        # instead of pricing CNY/USD statements as if they were HKD.
        return ""

    def _hk_industry_rows(self, industry_type: str, belong_industry: str) -> list[dict[str, Any]]:
        filters = []
        if industry_type:
            filters.append(f'(INDUSTRY_TYPE="{industry_type}")')
        if belong_industry:
            filters.append(f'(BELONG_INDUSTRY="{belong_industry}")')
        for filt in filters:
            rows: list[dict[str, Any]] = []
            for page in range(1, 4):
                params = {
                    "reportName": HK_PROFILE_REPORT,
                    "columns": "SECURITY_CODE,SECURITY_NAME_ABBR,ORG_EN_ABBR,BELONG_INDUSTRY,INDUSTRY_TYPE,MAIN_BUSINESS,CURRENCY,YEAR_SETTLE_DAY",
                    "filter": filt,
                    "pageNumber": page,
                    "pageSize": 100,
                    "source": "F10",
                    "client": "PC",
                }
                try:
                    response = self.cache.get_json(EM_BASE, params=params)
                except DataUnavailable:
                    break
                payload = response.payload
                result = payload.get("result") if isinstance(payload, dict) else None
                batch = result.get("data") if isinstance(result, dict) else None
                if not batch:
                    break
                rows.extend(batch)
                if len(batch) < 100:
                    break
            if rows:
                return rows
        return []

    def _hk_quotes(self, codes: list[str]) -> dict[str, dict[str, Any]]:
        quotes: dict[str, dict[str, Any]] = {}
        for start in range(0, len(codes), 50):
            chunk = codes[start : start + 50]
            params = {
                "secids": ",".join(f"116.{code}" for code in chunk),
                "fields": "f12,f14,f20,f21,f9,f23",
            }
            try:
                response = self.cache.get_json(PUSH_BATCH, params=params)
            except DataUnavailable:
                continue
            payload = response.payload
            data = payload.get("data") if isinstance(payload, dict) else None
            rows = data.get("diff") if isinstance(data, dict) else None
            for row in rows or []:
                if isinstance(row, dict) and row.get("f12"):
                    quotes[str(row["f12"])] = row
        return quotes

    def _provision_hk(self, raw: str) -> tuple[Company, list[Company]]:
        code5, key, yahoo = _normalize_hk(raw)
        profile = self._hk_profile(code5)
        industry_type = str(profile.get("INDUSTRY_TYPE") or "")
        belong = str(profile.get("BELONG_INDUSTRY") or "")
        sector, subsector = _classify(industry_type or belong)
        currency = self._hk_currency(code5)
        fy_end = str(profile.get("YEAR_SETTLE_DAY") or "12-31")
        name = str(profile.get("SECURITY_NAME_ABBR") or code5)
        description = str(profile.get("MAIN_BUSINESS") or industry_type or "港股公司")
        company = Company(
            key=key,
            name=name,
            name_en=str(profile.get("ORG_EN_ABBR") or name),
            market="HK",
            exchange="HKEX",
            sector=sector,
            subsector=subsector,
            financial_currency=currency,
            price_currency="HKD",
            fiscal_year_end=fy_end,
            yahoo=yahoo,
            eastmoney=f"{code5}.HK",
            description=f"{description[:260]}（自动识别；业务描述待人工复核）",
            business_tags=tuple(
                part for part in re.split(r"[-/]", industry_type or belong) if part
            ),
        )
        peers: list[Company] = []
        seen: set[str] = set()
        target_cap = 0.0

        def add_peer_rows(candidate_rows: list[dict[str, Any]]) -> None:
            nonlocal target_cap
            codes = [
                str(row.get("SECURITY_CODE") or "").zfill(5)
                for row in candidate_rows
            ]
            quotes = self._hk_quotes([code for code in codes if code])
            if not target_cap:
                target_cap = _to_float((quotes.get(code5) or {}).get("f20")) or 0
            ranked = sorted(
                (
                    (
                        row,
                        quotes.get(
                            str(row.get("SECURITY_CODE") or "").zfill(5), {}
                        ),
                    )
                    for row in candidate_rows
                ),
                key=lambda item: _to_float(item[1].get("f20")) or 0,
                reverse=True,
            )
            for row, quote in ranked:
                peer_code5 = str(row.get("SECURITY_CODE") or "").zfill(5)
                if not re.fullmatch(r"\d{5}", peer_code5) or peer_code5 == code5:
                    continue
                # 8xxxx are RMB trading counters (e.g. 80700.HK), not independent
                # companies; 4xxxx/6xxxx/9xxxx are notes/structured products
                # (e.g. 40694 GUOREN N2606), not operating insurers.
                if peer_code5.startswith(("4", "6", "8", "9")):
                    continue
                peer_key = f"{peer_code5.lstrip('0').zfill(4)}.HK"
                if peer_key in seen:
                    continue
                peer_name = str(
                    row.get("SECURITY_NAME_ABBR") or quote.get("f14") or peer_code5
                )
                if re.search(r"[（(](旧|新)[)）]", peer_name):
                    continue
                peer_cap = _to_float(quote.get("f20")) or 0
                # Drop micro-caps that happen to share a broad industry label.
                if target_cap and peer_cap and peer_cap < target_cap * 0.01:
                    continue
                peer_currency = self._hk_currency(peer_code5)
                # Cross-currency peers are allowed: PE/PB/ROE are ratios and
                # the repository converts HKD prices to each peer's reporting
                # currency.  AIA (1299.HK) reports in USD, so dropping it
                # because PICC reports in CNY would exclude the most relevant
                # pan-Asian insurer.
                peer_subsector = (
                    _classify(
                        str(
                            row.get("INDUSTRY_TYPE")
                            or row.get("BELONG_INDUSTRY")
                            or ""
                        )
                    )[1]
                    or subsector
                )
                peers.append(
                    Company(
                        key=peer_key,
                        name=peer_name,
                        name_en=str(row.get("ORG_EN_ABBR") or peer_name),
                        market="HK",
                        exchange="HKEX",
                        sector=sector,
                        subsector=peer_subsector,
                        financial_currency=peer_currency,
                        price_currency="HKD",
                        fiscal_year_end=str(row.get("YEAR_SETTLE_DAY") or "12-31"),
                        yahoo=peer_key,
                        eastmoney=f"{peer_code5}.HK",
                        description=(
                            f"自动识别的同行业港股公司（{peer_subsector}；"
                            f"财报币种 {peer_currency}）"
                        ),
                        business_tags=company.business_tags,
                    )
                )
                seen.add(peer_key)
                if len(peers) >= 5:
                    return

        add_peer_rows(self._hk_industry_rows(industry_type, belong))
        # The most specific industry label can be too narrow: P&C insurers
        # (01339) have only 02328 as a same-label peer.  Fall back one level to
        # the broader insurance group so life/health insurers are comparable.
        if len(peers) < 3 and belong:
            add_peer_rows(self._hk_industry_rows("", belong))
        logger.info(
            "auto-provisioned %s (%s) sector=%s peers=%s",
            company.key,
            industry_type or belong,
            sector,
            [peer.key for peer in peers],
        )
        return company, peers

    def provision(self, raw: str) -> tuple[Company, list[Company]]:
        from .providers.overseas_etf import FUNDS, resolve
        if raw.strip().upper() in FUNDS:
            return resolve(raw, self.cache), []
        from .providers.reit import ReitProvider, reit_candidate
        if reit_candidate(raw):
            return ReitProvider(self.cache).resolve(raw), []
        if raw.strip().upper().endswith(".SI"):
            from .providers.sg import resolve_sg
            company = resolve_sg(raw, self.cache)
            metadata = company.identity_metadata
            if company.is_financial and re.match(r"^Banks?(?:$| - )", metadata["company_page"].get("Industry", "")):
                metadata["classification"].update(profile="bank",
                    proxy_note="SG 银行按来源行业进入既有银行模型；NIM 等关键 KPI 缺失时停止估值，不套工业财务路径")
                metadata["source_notes"]["industry_proxy"] = metadata["classification"]["proxy_note"]
            return company, []
        if is_us_input(raw):
            return resolve_us(raw, self.cache), []
        if is_a_share_etf_code(raw):
            return self._provision_etf(raw)
        if _is_hk_input(raw):
            return self._provision_hk(raw)
        return self._provision_a(raw)

    def _provision_etf(self, raw: str) -> tuple[Company, list[Company]]:
        key = etf_listing_key(raw)
        from .providers.etf_holdings import FUNDS, company
        if key in FUNDS:
            return company(key), []
        if key == "518660.SS":
            from .providers.gold_etf import company as gold_company
            return gold_company(), []
        code = key.split(".")[0]
        exchange = "SSE" if key.endswith(".SS") else "SZSE"
        try:
            profile = EtfProvider(self.cache).fund_profile(code)
        except DataUnavailable as exc:
            raise ValueError(
                f"{code} 未获取到 ETF 基金资料；请检查代码或稍后重试。"
            ) from exc
        name = str(profile.get("SHORTNAME") or profile.get("FCODE") or code)
        fund_type = str(profile.get("FTYPE") or "")
        index_code = str(profile.get("INDEXCODE") or "").strip()
        index_name = str(
            profile.get("INDEXNAME")
            or profile.get("TRACKINDEXNAME")
            or profile.get("BENCH")
            or ""
        ).strip()
        if "ETF" not in name.upper() and "指数" not in fund_type:
            raise ValueError(f"{code} 不是 ETF/指数基金（{name}，{fund_type}）")
        if not index_code and not index_name:
            raise ValueError(f"{code} 未披露跟踪指数，无法做成分股聚合估值")
        company = Company(
            key=key,
            name=name,
            name_en=name,
            market="A",
            exchange=exchange,
            sector="fund",
            subsector="index_etf",
            financial_currency="CNY",
            price_currency="CNY",
            fiscal_year_end="12-31",
            yahoo=key,
            eastmoney=f"{code}.{'SH' if exchange == 'SSE' else 'SZ'}",
            description=(
                f"ETF，跟踪 {index_name or index_code}（{index_code}）；"
                "估值按指数成分股 PE/PB 聚合，不使用企业财务模型（自动识别）"
            ),
            business_tags=("etf", index_name or index_code),
            instrument_type="etf",
        )
        return company, []

    def _provision_a(self, raw: str) -> tuple[Company, list[Company]]:
        code, secucode, exchange = _normalize_a_share(raw)
        profile = self._profile(secucode)
        industry = str(profile.get("EM2016") or profile.get("INDUSTRYCSRC1") or "")
        sector, subsector = _classify(industry)
        name = str(profile.get("SECURITY_NAME_ABBR") or profile.get("ORG_NAME") or code)
        company = Company(
            key=f"{code}{'.SS' if exchange == 'SSE' else '.SZ'}",
            name=name,
            name_en=str(profile.get("ORG_NAME_EN") or name),
            market="A",
            exchange=exchange,
            sector=sector,
            subsector=subsector,
            financial_currency="CNY",
            price_currency="CNY",
            fiscal_year_end="12-31",
            yahoo=f"{code}{'.SS' if exchange == 'SSE' else '.SZ'}",
            eastmoney=secucode.replace(".SH", ".SH").replace(".SZ", ".SZ"),
            dual_listing=(profile["STR_CODEH"] if re.fullmatch(r"\d{5}\.HK", str(profile.get("STR_CODEH") or "")) else None),
            description=str(profile.get("MAIN_BUSINESS") or profile.get("MAINBUSINESS")
                            or industry or "行业未分类")[:320],
            business_tags=tuple(part for part in re.split(r"[-/]", industry) if part),
        )
        from dataclasses import replace
        from .tech_cycle import applies
        if applies(company, {"profile": "generic"}) and sector == "generic":
            from .tech_business import classify
            from .identity import identity_payload
            company = replace(company, identity_metadata={**identity_payload(company),
                "operating_model": classify({k: profile.get(k) for k in ("ORG_PROFILE", "MAIN_BUSINESS", "MAINBUSINESS")})})
        board_code = self._industry_board(secucode)
        peers: list[Company] = []
        if board_code:
            members = self._board_members(board_code)
            members.sort(key=lambda row: _to_float(row.get("f20")) or 0, reverse=True)
            for row in members:
                peer = self._peer_company(row, company)
                if peer is not None and peer.key != company.key:
                    peers.append(peer)
                if len(peers) >= 5:
                    break
        # The industry-board quote endpoint is sometimes rate-limited (502).
        # Fall back to the F10 industry classification, which is a separate
        # data-center endpoint and still gives a comparable A-share universe.
        if len(peers) < 3 and industry:
            rows = self._a_industry_rows(industry)
            codes = [str(row.get("SECURITY_CODE") or "") for row in rows]
            quotes = self._a_quotes([code for code in codes if code])
            target_cap = _to_float((quotes.get(code) or {}).get("f20")) or 0
            ranked = sorted(
                (
                    (row, quotes.get(str(row.get("SECURITY_CODE") or ""), {}))
                    for row in rows
                ),
                key=lambda item: _to_float(item[1].get("f20")) or 0,
                reverse=True,
            )
            existing = {peer.key for peer in peers}
            for row, quote in ranked:
                peer_code = str(row.get("SECURITY_CODE") or "")
                if not re.fullmatch(r"\d{6}", peer_code) or peer_code == code:
                    continue
                peer_key = f"{peer_code}{'.SS' if peer_code.startswith(('6', '9')) else '.SZ'}"
                if peer_key in existing:
                    continue
                peer_cap = _to_float(quote.get("f20")) or 0
                if target_cap and peer_cap and peer_cap < target_cap * 0.01:
                    continue
                peer = Company(
                    key=peer_key,
                    name=str(row.get("SECURITY_NAME_ABBR") or peer_code),
                    name_en=str(row.get("ORG_NAME_EN") or row.get("SECURITY_NAME_ABBR") or peer_code),
                    market="A",
                    exchange="SSE" if peer_key.endswith(".SS") else "SZSE",
                    sector=company.sector,
                    subsector=company.subsector,
                    financial_currency="CNY",
                    price_currency="CNY",
                    fiscal_year_end="12-31",
                    yahoo=peer_key,
                    eastmoney=f"{peer_code}.{'SH' if peer_key.endswith('.SS') else 'SZ'}",
                    description=f"自动识别的同行业 A 股公司（{company.subsector}）",
                    business_tags=company.business_tags,
                )
                peers.append(peer)
                existing.add(peer_key)
                if len(peers) >= 5:
                    break
        logger.info(
            "auto-provisioned %s (%s) sector=%s peers=%s",
            company.key,
            industry,
            sector,
            [peer.key for peer in peers],
        )
        return company, peers


def resolve_target(raw: str, settings: Settings) -> tuple[Company, list[Company]]:
    """Resolve a curated security or discover A/H/US identity on demand."""

    from .providers.us_close import requested
    if requested(raw):
        from dataclasses import replace
        from .providers.us import resolve_us, USResolutionError
        from .universe import resolve_company

        verified = resolve_us(raw, Cache(offline=settings.offline, force=settings.force_refresh))
        curated = resolve_company(raw)
        if curated is None:
            return verified, []
        if (curated.market != "US" or curated.is_etf or curated.is_reit
                or curated.sec_ticker != verified.sec_ticker or curated.yahoo != verified.yahoo
                or curated.exchange.upper() != verified.exchange.upper()
                or curated.financial_currency != verified.financial_currency
                or curated.price_currency != verified.price_currency):
            raise USResolutionError("us_listing", "预设证券资料与公开来源不一致")
        return replace(curated, identity_metadata=verified.identity_metadata,
                       fiscal_year_end=verified.fiscal_year_end), []

    try:
        company = known_company(raw)
        if company is not None:
            return company, []
        from .industry import curated_company_entry
        from .universe import resolve_company

        entry = curated_company_entry(raw)
        if entry and entry.get("financial_currency"):
            company = resolve_company(raw)
            if company is not None:
                return company, []
        raise ValueError("company discovery required")
    except ValueError:
        cache = Cache(offline=settings.offline, force=settings.force_refresh)
        return AutoProvisioner(cache).provision(raw)
