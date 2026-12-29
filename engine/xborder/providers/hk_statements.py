"""HK F10 original-currency statement layouts, keyed by observed report type."""
import json

from ..cache import DataUnavailable

# Verified against the existing F10 interface, 2026-12-04. 003 covers both
# exchanges and brokers; 004 is the general industrial/commercial layout.
FIELDS = {
    "001": dict(revenue="001003999", net_income="001025002", eps="001027002",
                equity="001009999", cash="001001001"),
    "002": dict(revenue="002003999", net_income="002014002", eps="002027002",
                equity="002009999", cash="002001001"),
    "003": dict(revenue="003001999", net_income="003015002", eps="003027002",
                equity="003025999", cash="003002010"),
    "004": dict(revenue="004001999", net_income="004025002", eps="004027002",
                equity="004030999", cash="004002010"),
}


class Statement(dict):
    def __init__(self, values, evidence, rows=None):
        super().__init__(values)
        self.evidence = evidence
        self.rows = rows or []


def evidence(statements, currency):
    receipts = [getattr(s, "evidence", {}) for s in statements]
    for receipt in receipts:
        if receipt.get("status") == "ok" and receipt.get("currency") != currency:
            raise DataUnavailable(f"港股报表币种冲突：{receipt.get('currency')} != {currency}；未换币或沿用PC金额")
    return receipts


def fields(income, balance):
    prefixes = {key[:3] for key in income if len(key) == 9}
    if len(prefixes) != 1 or next(iter(prefixes)) not in FIELDS:
        raise DataUnavailable(f"港股报表类型未知或冲突：{sorted(prefixes)}")
    template = next(iter(prefixes))
    other = {key[:3] for key in balance if len(key) == 9}
    if other and other != {template}:
        raise DataUnavailable(f"港股三表模板冲突：利润表{template}，资产负债表{sorted(other)}")
    mapping = FIELDS[template]
    return template, mapping, {key: (balance if key in ("cash", "equity") else income).get(code)
                               for key, code in mapping.items()}


def notes(years):
    receipts = []
    for year in years:
        raw = year.sources.get("statement_evidence")
        if raw:
            receipts.append(json.loads(raw))
    return json.dumps(receipts, ensure_ascii=False)


def attach_filing_date(history):
    """HK statement rows lack NOTICE_DATE. Match only an unambiguous annual report."""
    import re
    from datetime import date, datetime
    from urllib.parse import urlsplit

    notes = history.source_notes
    if notes.get("provider") != "eastmoney_hk_statements" or not history.years:
        return
    year = history.latest
    if year.filing_date or not history.current_price_date:
        return
    code = history.company.key.split(".")[0].zfill(5)
    evidence = json.loads(notes.get("share_bridge_evidence") or "{}").get("automatic")
    if not evidence:
        evidence = json.loads(notes.get("current_shares_evidence") or "{}")
    rows = evidence.get("annual_reports", [])
    matches = [r for r in rows if r["code"] == code and "[Annual Report]" in r["category"]
               and re.fullmatch(rf"(?:Annual Report {year.year}|{year.year} Annual Report)",
                                " ".join(r["title"].split()), re.I)]
    if len(matches) != 1:
        return
    notice = matches[0]
    url = urlsplit(notice["url"])
    stamp = datetime.fromisoformat(notice["published_at"])
    if (url.scheme != "https" or url.netloc not in {"www1.hkexnews.hk", "www.hkexnews.hk"}
            or not url.path.startswith("/listedco/listconews/sehk/")
            or not re.fullmatch("[0-9a-f]{64}", notice["listing_sha256"])
            or year.period_end != date(year.year, 12, 31)
            or not year.period_end < stamp.date() <= history.current_price_date):
        return
    year.filing_date = stamp.date()
    year.sources["hkex_annual_report"] = json.dumps(notice, ensure_ascii=False)


def caveat(history):
    raw = history.source_notes.get("hk_statement_evidence")
    if not raw:
        return []
    periods = json.loads(raw)
    latest = periods[-1]
    text = (f"港股三表采用东方财富原币字段（{history.company.financial_currency}），未使用PC换算金额；"
            f"截至{latest['period_end']}，模板{latest['template']}。"
            "财务明细缺项保留不可得。披露日期以已核验记录为准，缺失时不以报告期末代替。"
            "历史股数由归母利润/基本EPS推算，仅作核查；当前分母另取直接披露股数。")
    if history.latest.sources.get("hkex_annual_report"):
        notice = json.loads(history.latest.sources["hkex_annual_report"])
        text += f" 港交所公告目录确认《{notice['title']}》发布于 {notice['published_at']}，采用年报发布日。"
    tracked = set(latest.get("missing", [])) | {"net_income", "equity", "cfo", "capex", "dividends_paid"}
    final_values = {k:getattr(history.latest,k,None) for k in sorted(tracked)}
    missing = [k for k,v in final_values.items() if v is None]
    standards = {s for r in latest["statements"] for s in r.get("accounting_standards", []) if s != "未知"}
    pairings = [r['basis_pairing'] for p in periods for r in p['statements'] if r.get('basis_pairing')]
    if pairings:
        text += ' ' + ' '.join(p['user_text'] for p in pairings)
    elif len(standards) > 1:
        text += " 本期原始报表准则不一致，未提供调节回执；利润/权益配对不可用，不混用准则。"
    if history.source_notes.get('tech_cash_supplement'):
        text+=' 科技补数/资金核查回执另列；是否采用补数以逐年fills为准，不代表整套三表已补齐。'
    core_missing = [key for key in ("net_income", "equity") if key in missing]
    if len(standards) > 1 and not any(r.get('basis_pairing', {}).get('status') == 'reconciled' for r in latest['statements']):
        core_missing.append('同准则利润/权益配对')
    from ..industry import profile_for
    if profile_for(history.company) in ("insurance", "bank") and not history.series("payout"):
        core_missing.append("分红模型所需的披露派息依据")
    if missing:
        text += " 本期不可得：" + "、".join(missing) + "。"
    for row in latest["statements"]:
        if row and row.get("status") != "ok":
            text += f" 原始接口回执 {row['table']}：{row.get('reason') or row['status']}；最终是否缺项以上述当前对象为准。"
    if core_missing:
        text += " 核心字段缺失，已暂停估价：" + "、".join(core_missing) + "；不沿用上一期。"
    from ..payout_bridge import disclose
    return [disclose(history, dict(code="H01", severity="error" if core_missing else "warning",
                 action="pause_valuation" if core_missing else "use_original_currency_statements",
                 status="missing_core" if core_missing else "partial" if missing else "observed", trigger="hk_statement_layout",
                 user_text=text, reason="按实际报表类型映射字段并保持公司财报原币；不混用PC换算值",
                 source="Eastmoney F10 HK INCOME/BALANCE/CASHFLOW 原币报表",
                 as_of=latest["period_end"], original_input=periods, replacement_input=None,
                 final_values=final_values, missing_fields=missing, accounting_pairings=pairings,
                 affected=["三表历史", "增长校准", "每股估值"], policy="字段映射核对 2026-12-04"))]
