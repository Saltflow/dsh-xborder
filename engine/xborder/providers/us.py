"""On-demand US issuer/security identification; no peer or report discovery."""

import re
from datetime import date

from bs4 import BeautifulSoup
from requests import HTTPError

from ..cache import Cache, DataUnavailable, sec_contact_note
from ..models import Company

SEC_LIST = "https://www.sec.gov/files/company_tickers_exchange.json"
SEC_SUBMISSIONS = "https://data.sec.gov/submissions/CIK{cik}.json"


class USResolutionError(ValueError):
    def __init__(self, code: str, message: str, identity: dict | None = None):
        self.code = code
        self.identity = identity or {}
        super().__init__(f"[{code}] {message}")


def normalize_us(raw: str) -> str:
    value = raw.strip().upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9]{0,9}(?:[.-][A-Z0-9]{1,4})?", value):
        raise USResolutionError("invalid_format", "美股代码格式错误；示例 AAPL、BRK.B、BRK-B")
    if value.endswith((".SI", ".HK", ".T", ".SS", ".SH", ".SZ", ".BJ")):
        raise USResolutionError("invalid_format", "该后缀不是美股代码")
    return value.replace(".", "-")


def is_us_input(raw: str) -> bool:
    value = raw.strip().upper()
    return bool(re.match(r"[A-Z]", value)) and not value.endswith(
        (".SI", ".HK", ".T", ".SS", ".SH", ".SZ", ".BJ"))


def classify_us(sic: str, description: str, sector: str, industry: str) -> dict:
    """SIC divisions are primary evidence; never map tickers to models."""
    code = int(sic) if re.fullmatch(r"\d{4}", sic) else 0
    division = code // 100
    sector_key, leaf, basis = "generic", description, ""
    unknown = {"", "unknown", "n/a", "other", "not classified", "unclassified"}
    if 1 <= division <= 89 and description.strip().casefold() not in unknown and code not in (6770, 6799):
        basis = f"SEC SIC {sic}: {description}"
        if division == 60:
            sector_key, leaf = "financial", "bank"
        elif division == 63:
            sector_key, leaf = "financial", "insurance"
        elif 60 <= division <= 67:
            sector_key = "financial"
        elif division in (12, 13, 49):
            sector_key = "energy"
            leaf = {12: "coal", 13: "oil_gas"}.get(division, description)
        elif division in (20, 21, 23, 25, 31) or 52 <= division <= 59:
            sector_key = "consumer"
    elif industry.strip().casefold() not in unknown:
        categories = {
            "financials": "financial", "energy": "energy", "utilities": "energy",
            "consumer staples": "consumer", "consumer discretionary": "consumer",
            "technology": "generic", "healthcare": "generic", "industrials": "generic",
            "basic materials": "generic", "materials": "generic", "real estate": "generic",
            "communication services": "generic",
        }
        if sector.casefold() in categories:
            sector_key, leaf = categories[sector.casefold()], industry
            basis = f"StockAnalysis Sector/Industry: {sector} / {industry}（SEC SIC 不足）"
    if not basis:
        raise USResolutionError("industry_unknown", "行业无法识别：SEC SIC 与公司行业资料不足")
    # No source-backed operating KPI is loaded by this identity-only resolver.
    return dict(sector=sector_key, subsector=leaf, profile="generic", basis=basis,
                supplemental_sector=sector, supplemental_industry=industry,
                proxy_note="已识别行业；仅适用现有财务代理，未验证专用经营模型/KPI；模型必需字段仍须通过原有门槛")


def _profile(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    fields = {}
    labels = {"Ticker Symbol", "Exchange", "CIK Code", "Stock Type", "Share Class",
              "Sector", "Industry", "Reporting Currency", "Fiscal Year"}
    for row in soup.select("table tr"):
        cells = row.find_all(["td", "th"])
        if len(cells) == 2 and cells[0].get_text(" ", strip=True) in labels:
            fields[cells[0].get_text(" ", strip=True)] = cells[1].get_text(" ", strip=True)
            label = cells[0].get_text(" ", strip=True)
            if label in {"Industry", "Sector"}:
                link = cells[1].find("a", href=True)
                if link and re.fullmatch(rf"/stocks/{label.lower()}/[a-z0-9-]+/", link["href"]):
                    fields[label + " URL"] = "https://stockanalysis.com" + link["href"]
    # This public page explicitly separates quotation and reporting currencies.
    currencies = set(re.findall(r'curr:\s*\{[^}]*?\bprice:\s*"([A-Z]{3})"', html))
    currencies.update(re.findall(r"Currency is ([A-Z]{3})", soup.get_text(" ", strip=True)))
    fields["Quote Currency"] = next(iter(currencies)) if len(currencies) == 1 else ""
    return fields


def _read(cache: Cache, url: str, identity: dict, *, text: bool = False):
    try:
        response = cache.get_text(url) if text else cache.get_json(url, sec=True)
    except DataUnavailable as exc:
        cause = exc.__cause__
        if text and isinstance(cause, HTTPError) and cause.response is not None and cause.response.status_code == 404:
            raise USResolutionError("profile_not_found",
                                    f"该来源无此证券页面，不代表证券不存在：HTTP 404 {url}", identity) from exc
        raise USResolutionError("source_unavailable", f"来源暂不可用（不代表证券不存在）：{exc}", identity) from exc
    identity.setdefault("sources", []).append(dict(
        url=url, retrieved_at=response.retrieved_at, from_cache=response.from_cache,
        stale=response.stale, refresh_failed=response.refresh_failed,
        status=response.status, sha256=response.sha256))
    return response.payload


def resolve_us(raw: str, cache: Cache) -> Company:
    ticker = normalize_us(raw)
    identity = dict(input_ticker=raw.strip(), listing={"ticker": ticker},
                    source_notes={"sec_contact": sec_contact_note()})

    def fail(code: str, message: str):
        raise USResolutionError(code, message, identity)

    payload = _read(cache, SEC_LIST, identity)
    if not isinstance(payload, dict) or payload.get("fields") != ["cik", "name", "ticker", "exchange"]:
        fail("source_invalid", "SEC 证券名单结构异常，不能判断代码是否存在")
    rows = payload.get("data")
    if not isinstance(rows, list) or not rows or any(not isinstance(r, list) or len(r) != 4 for r in rows):
        fail("source_invalid", "SEC 证券名单为空或格式异常，不能判断代码是否存在")
    matches = [r for r in rows if str(r[2]).upper() == ticker]
    if not matches:
        fail("ticker_not_found", f"SEC 名单内未找到 {ticker}；可能未覆盖该证券，不等于证券不存在")
    if len(matches) != 1 or not str(matches[0][0]).isdigit():
        fail("source_conflict", "SEC 名单身份不唯一或 CIK 无效")
    cik, name, _, exchange = matches[0]
    cik = str(cik).zfill(10)
    identity.update(cik=cik, issuer_id=f"sec:{cik}", canonical_name=name)
    identity["listing"]["exchange"] = exchange
    if str(exchange).upper() == "OTC":
        fail("unsupported_security", f"{ticker} 属于 OTC 市场，本轮不支持")
    if not exchange:
        fail("security_type_unknown", "SEC 未披露所选证券交易所，不能确认支持范围")
    if str(exchange).upper() not in {"NYSE", "NASDAQ", "CBOE", "TXSE"}:
        fail("unsupported_security", f"所选交易所 {exchange} 未纳入本轮美股支持范围")
    submission_url = SEC_SUBMISSIONS.format(cik=cik)
    submission = _read(cache, submission_url, identity)
    if not isinstance(submission, dict) or str(submission.get("cik", "")).zfill(10) != cik:
        fail("source_conflict", "SEC submissions 与所选证券 CIK 不一致")
    tickers, exchanges = submission.get("tickers"), submission.get("exchanges")
    if not isinstance(tickers, list) or not isinstance(exchanges, list) or len(tickers) != len(exchanges):
        fail("source_invalid", "SEC submissions 的证券/交易所列表异常")
    if (ticker, exchange) not in list(zip(tickers, exchanges)):
        fail("source_conflict", "SEC 两份来源的所选证券/交易所不一致")
    identity.update(canonical_name=submission.get("name") or name, listings=tickers,
                    sec={k: submission.get(k) for k in
                         ("sic", "sicDescription", "fiscalYearEnd", "exchanges", "entityType", "tickers")})
    sic = str(submission.get("sic") or "")
    if sic == "6770" or str(submission.get("entityType", "")).lower() == "blank check":
        fail("unsupported_security", "识别为 SPAC/空白支票公司，本轮不支持")
    from .us_close import requested, server_fields
    day = requested(ticker)
    if day:
        fields = server_fields(cache, identity, submission, day)
        evidence = identity["us_close"]
        profile_url = evidence["directory"] + " ; " + evidence["facts"]
        identity["company_page"] = {}
    else:
        profile_url = f"https://stockanalysis.com/stocks/{ticker.lower()}/company/"
        try:
            html = _read(cache, profile_url, identity, text=True)
        except USResolutionError as exc:
            if exc.code != "profile_not_found" or "-" not in ticker:
                raise
            identity["source_notes"]["profile_path"] = f"{profile_url} 返回 HTTP 404，尝试点号股类路径"
            profile_url = f"https://stockanalysis.com/stocks/{ticker.lower().replace('-', '.')}/company/"
            html = _read(cache, profile_url, identity, text=True)
        fields = _profile(html)
        identity["company_page"] = fields
    try:
        profile_ticker = normalize_us(fields.get("Ticker Symbol", ""))
    except USResolutionError:
        fail("source_invalid", "公司页缺少有效证券代码，未将页面当作成功资料")
    if profile_ticker != ticker or fields.get("CIK Code", "").zfill(10) != cik:
        fail("source_conflict", "公司页证券/CIK 与 SEC 不一致，禁止混用股类或发行人")
    if fields.get("Exchange", "").casefold() != str(exchange).casefold():
        fail("source_conflict", "公司页与 SEC 的所选证券交易所不一致")
    listing = identity["listing"]
    listing.update(stock_type=fields.get("Stock Type") or None, share_class=fields.get("Share Class"),
                   quote_currency=fields.get("Quote Currency") or None)
    stock_type = fields.get("Stock Type", "")
    if fields.get("Industry", "").casefold() == "shell companies":
        fail("unsupported_security", "公司页识别为 Shell Companies，本轮不支持")
    if stock_type and stock_type.casefold() not in ("common stock", "ordinary shares", "common shares"):
        fail("unsupported_security", f"所选证券类型为 {stock_type}，本轮仅支持普通股")
    try:
        classification = classify_us(sic, str(submission.get("sicDescription") or ""),
                                     fields.get("Sector", ""), fields.get("Industry", ""))
    except USResolutionError as exc:
        fail(exc.code, str(exc))
    identity["classification"] = classification
    if not stock_type:
        note = "来源未披露证券类型，按普通股继续"
        listing["security_type_note"] = note
        identity["source_notes"]["security_type_note"] = note
    financial_currency = fields.get("Reporting Currency", "")
    if not re.fullmatch(r"[A-Z]{3}", financial_currency) or not listing["quote_currency"]:
        fail("source_data_missing", "报价/报告币种缺失或冲突，未按交易所猜测币种")
    year_end = str(submission.get("fiscalYearEnd") or "")
    try:
        if not re.fullmatch(r"\d{4}", year_end):
            raise ValueError("invalid year end")
        date(2000, int(year_end[:2]), int(year_end[2:]))
    except ValueError:
        fail("source_data_missing", "SEC 财年结束日缺失或无效，未默认12月31日")
    identity["source_notes"].update(
        identity_sources=f"{SEC_LIST} ; {submission_url} ; {profile_url}",
        industry_basis=classification["basis"], industry_proxy=classification["proxy_note"])
    if day:
        identity["ipo_date"] = None
        identity["source_notes"]["ipo_date"] = "未使用 StockAnalysis 公司页，上市日期未知"
    else:
        # IPO display only: retain the established identity/classification parser.
        from .company_profile import company_fields
        from ..history_status import ipo_date_value
        ipo_fields, parsing = company_fields(html)
        ipo = ipo_date_value(ipo_fields.get("IPO Date"))
        if ipo_fields.get("Ticker Symbol", "").upper().replace(".", "-") != ticker:
            ipo = None
        identity["ipo_date"] = ipo.isoformat() if ipo else None
        identity["source_notes"]["ipo_date"] = (
            f"{profile_url} ; StockAnalysis profile.ipoDate/IPO Date ; "
            + (parsing.get("fallback_reason") or "内嵌公司资料")
            + ("" if ipo else "；上市日期未知，来源未取得有效 IPO 日期"))
    return Company(
        key=ticker, name=identity["canonical_name"], name_en=identity["canonical_name"],
        market="US", exchange=exchange, sector=classification["sector"],
        subsector=classification["subsector"], financial_currency=financial_currency,
        price_currency=listing["quote_currency"], fiscal_year_end=year_end[:2] + "-" + year_end[2:],
        yahoo=ticker, sec_ticker=ticker, description=classification["basis"],
        identity_metadata=identity)
