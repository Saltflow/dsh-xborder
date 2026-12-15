"""SG identity only: explicit .SI symbols, source evidence, no peer discovery."""

import calendar
from datetime import datetime
import math
import re

from bs4 import BeautifulSoup

from ..models import Company
from .us import USResolutionError as ResolutionError, _read, classify_us
from .company_profile import company_fields


# Manually maintained temporary supplement, not an industry source or full-market coverage;
# replace it when a reliable SGX industry candidate source is available.
# Every use still resolves its SGX company page and shares the 12-candidate cap.
SG_PEER_CANDIDATES = ("U11.SI",)
SG_INDUSTRY_FAMILIES = {"Banks": "Banks / Banks - Regional",
                        "Banks - Regional": "Banks / Banks - Regional"}


def peer_industry_basis(target_fields, candidate_fields):
    if not target_fields.get("Sector") or target_fields.get("Sector") != candidate_fields.get("Sector"):
        return None
    target, candidate = target_fields.get("Industry"), candidate_fields.get("Industry")
    family = SG_INDUSTRY_FAMILIES.get(target)
    if family and family == SG_INDUSTRY_FAMILIES.get(candidate):
        return f"同族行业：{family}（目标 {target}；候选 {candidate}）"
    if target and target == candidate:
        return f"同细分行业：{target}"
    return None


def normalize_sg(raw: str) -> str:
    value = raw.strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{1,10}\.SI", value):
        raise ResolutionError("invalid_format", "SG 代码必须显式带 .SI 后缀，如 D05.SI；不猜裸代码市场")
    return value


def fiscal_year_end(fiscal):
    parts = re.fullmatch(r"([A-Za-z]+)\s*[-–]\s*([A-Za-z]+)", fiscal or "")
    months = {name: index for index, name in enumerate(calendar.month_name) if name}
    start, end = (months.get(part) for part in parts.groups()) if parts else (None, None)
    if not start or not end or start != end % 12 + 1:
        raise ResolutionError("source_data_missing", f"Fiscal Year 月份范围缺失或无法解析：{fiscal!r}")
    return f"{end:02d}-{calendar.monthrange(2001, end)[1]:02d}"


def resolve_sg(raw, cache):
    ticker = normalize_sg(raw)
    if ticker == "C38U.SI":
        from .sg_reit import company
        return company()
    symbol = ticker[:-3]
    url = f"https://stockanalysis.com/quote/sgx/{symbol}/company/"
    identity = dict(input_ticker=raw.strip(), market="SG", listing={"ticker": ticker}, source_notes={})

    def fail(code, reason):
        raise ResolutionError(code, reason, identity)

    html = _read(cache, url, identity, text=True)
    soup = BeautifulSoup(html, "html.parser")
    fields, parsing = company_fields(html)
    identity["profile_parsing"] = parsing
    identity["source_notes"]["profile_parsing"] = parsing["fallback_reason"] or "内嵌 details/profile 主解析，表格补充缺项"
    for label in ("ISIN", "Stock Type", "Share Class"):
        fields[label] = fields.get(label) or None
    identity["company_page"] = fields
    identity.update(isin=fields["ISIN"], sic=str(fields.get("SIC Code") or "") or None,
                    ipo_date=None, ipo_price=None)
    for key, label in (("ipo_date", "IPO Date"), ("ipo_price", "IPO Price")):
        value = fields.get(label)
        if value not in (None, "", "N/A", "—", "-"):
            try:
                if key == "ipo_date":
                    for fmt in ("%Y-%m-%d", "%b %d, %Y", "%B %d, %Y"):
                        try:
                            parsed = datetime.strptime(value, fmt).date().isoformat()
                            break
                        except ValueError:
                            continue
                    else:
                        raise ValueError("invalid IPO date")
                else:
                    parsed = float(str(value).replace(",", "").lstrip("$"))
                if key == "ipo_price" and (not math.isfinite(parsed) or parsed < 0):
                    raise ValueError("invalid IPO price")
                identity[key] = parsed
            except (ValueError, TypeError):
                identity["source_notes"][key] = f"来源值无法解析，保留空值：{value!r}"
    for key in ("isin", "sic", "ipo_date", "ipo_price"):
        if identity[key] is None:
            identity["source_notes"].setdefault(key, f"来源未披露 {key}（当前成功解析字段中未取得），保留空值")
    if parsing.get("table_conflicts"):
        fail("source_conflict", f"内嵌数据与表格身份/币种字段冲突：{parsing['table_conflicts']}")
    listing = identity["listing"]
    listing.update(exchange=fields.get("Exchange"), isin=fields["ISIN"],
                   stock_type=fields["Stock Type"] or None, share_class=fields["Share Class"], quote_currency=None)
    if str(fields.get("Ticker Symbol", "")).upper() not in {symbol, ticker}:
        fail("source_conflict", "公司页 Ticker Symbol 与所选 .SI 证券不一致或缺失")
    if str(fields.get("Exchange", "")).casefold() not in {"singapore exchange", "sgx", "sgx-st"}:
        fail("source_conflict", "公司页 Exchange 与 SGX 不一致或缺失")
    listing["exchange"] = "SGX"
    heading = soup.find("h1")
    name = fields.get("Company Name") or re.sub(r"\s+Company Description$", "", heading.get_text(" ", strip=True) if heading else "")
    if not name:
        fail("source_data_missing", "公司页缺少公司名称")
    identity.update(canonical_name=name, listings=[ticker], issuer_id=None)
    identity["source_notes"].update(identity_sources=url,
        issuer_identity="来源未提供独立发行人标识；ISIN 仅为证券标识，未建立跨股类关联")
    if fields["ISIN"] and not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", fields["ISIN"]):
        fail("source_conflict", "来源 ISIN 格式异常")
    stock_type = (fields["Stock Type"] or "").casefold()
    industry = fields.get("Industry", "")
    share_class = fields["Share Class"] or ""
    if identity["sic"] == "6770" or (stock_type and stock_type not in {"common stock", "common shares", "ordinary shares"}) or re.search(
            r"\breit\b|\breits\b|business trust|\bunits?\b|preferred|depositary|warrant", industry + " " + share_class, re.I) or re.search(
            r"\b(?:trust|reit|etf)$", name, re.I):
        fail("unsupported_security", "来源明确标注非普通股、信托或 REIT，本轮不支持")
    if not stock_type:
        note = "来源未披露证券类型，按普通股继续"
        listing["security_type_note"] = note
        identity["source_notes"]["security_type_note"] = note
    try:
        sic = identity["sic"] or ""
        classification = classify_us(sic, f"SIC {sic}" if sic else "", fields.get("Sector", ""), industry)
    except ResolutionError:
        fail("industry_unknown", "SG 公司页 SIC 与 Sector / Industry 均无法识别")
    sic_basis = f"StockAnalysis SIC {sic}" if classification["basis"].startswith("SEC SIC") else "无可用 SIC，文本映射"
    if classification["subsector"] == f"SIC {sic}" and industry.casefold() not in {"", "unknown", "n/a", "other", "not classified", "unclassified"}:
        classification["subsector"] = industry
    classification["basis"] = f"{sic_basis}；Sector/Industry: {fields.get('Sector')} / {industry}"
    identity["classification"] = classification
    identity["source_notes"].update(industry_basis=classification["basis"], industry_proxy=classification["proxy_note"])
    fiscal = fields.get("Fiscal Year", "")
    try:
        year_end = fiscal_year_end(fiscal)
    except ResolutionError as exc:
        fail(exc.code, str(exc))
    identity["fiscal_year_end"] = year_end
    identity["source_notes"]["fiscal_year_end"] = f"来源 Fiscal Year={fiscal}；按结束月末表达，未独立核验具体结账日"
    report_currency = fields.get("Reporting Currency", "")
    identity["financial_currency"] = report_currency or None
    text = soup.get_text(" ", strip=True)
    currency_evidence = dict(
        currency_is=sorted(set(re.findall(r"Currency is ([A-Z]{3})\b", text))),
        price_in=sorted(set(re.findall(r"Price in ([A-Z]{3})\b", text))),
        embedded_price=sorted(set(re.findall(r'curr:\s*\{[^}]*?\bprice:\s*"([A-Z]{3})"', html))),
        embedded_financial=sorted(set(re.findall(r'curr:\s*\{[^}]*?\bfinancial:\s*"([A-Z]{3})"', html))))
    identity["currency_evidence"] = currency_evidence
    quote = set(currency_evidence["currency_is"] + currency_evidence["price_in"] + currency_evidence["embedded_price"])
    if len(quote) > 1:
        identity["source_notes"]["currency_conflict"] = f"报价币种证据冲突：{currency_evidence}；未选择第一项"
        fail("source_conflict", "报价币种证据冲突；报价留空，报告币种单独保留")
    if not quote or not re.fullmatch(r"[A-Z]{3}", report_currency):
        fail("source_data_missing", "缺少明确报价币种或报告币种；未按 SG 市场默认 SGD")
    if any(value != report_currency for value in currency_evidence["embedded_financial"]):
        fail("source_conflict", "Reporting Currency 与嵌入 financial 币种不一致")
    listing["quote_currency"] = next(iter(quote))
    return Company(key=ticker, name=name, name_en=name, market="SG", exchange="SGX",
        sector=classification["sector"], subsector=classification["subsector"],
        price_currency=listing["quote_currency"], financial_currency=report_currency,
        fiscal_year_end=year_end, yahoo=ticker,
        stockanalysis=f"https://stockanalysis.com/quote/sgx/{symbol}/financials/",
        description=classification["basis"], identity_metadata=identity)
