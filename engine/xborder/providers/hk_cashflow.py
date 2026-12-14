"""Original-currency, single-period HK cash flows; payments never imply DPS."""
import re
from datetime import date
from math import isfinite

from .hk_statements import Statement

TABLE = "RPT_CUSTOM_HKSK_APPFN_CASHFLOW"
VERSION = "hk-original-cashflow-1 / 2026-12-09"
FIELDS = {"003999": "cfo", "005002": "received_dividends", "005005": "capex", "007004": "dividends_paid", "007008": "buybacks"}


def parse(payload, code, period, source, *, interim=False):
    receipt = dict(source, table=TABLE, period_end=period, parser_version=VERSION,
                   status="rejected", complete=False, fields={}, currency=None,
                   scope="合并现金流；现金支付不是普通股DPS，不用于推导payout")
    payload = payload if isinstance(payload, dict) else {}
    result = payload.get("result") if isinstance(payload.get("result"), dict) else {}
    outer = result.get("data") or []
    rows = []
    try:
        if payload.get("success") is not True or not isinstance(outer, list) or len(outer) != 1 or not isinstance(outer[0], dict) or result.get("pages") != 1 or result.get("count") != 1:
            raise ValueError("单证券单期现金流缺失或分页不完整")
        if str(outer[0].get("REPORT_DATE"))[:10] != period:
            raise ValueError("现金流外层报告期冲突")
        rows = outer[0].get("VALUE_LIST") or []
        if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
            raise ValueError("现金流VALUE_LIST结构无效")
        if not rows or "011999" not in {r.get("STD_ITEM_CODE") for r in rows}:
            raise ValueError("现金流内层缺期末现金项目，无法排除截断")
        if any(r.get("SECURITY_CODE") != code or r.get("SECUCODE") != code + ".HK"
               or str(r.get("STD_REPORT_DATE"))[:10] != period
               or (date.fromisoformat(period) - date.fromisoformat(str(r.get("START_DATE"))[:10])).days not in ((180, 181, 182, 183) if interim else (364, 365))
               or r.get("REPORT_TYPE") != ("中报" if interim else "年报") for r in rows):
            raise ValueError("证券身份、期间或报告类型冲突")
        currencies = {r.get("CURRENCY_ABBR") for r in rows}
        standards = {r.get("ACCOUNT_STANDARD") for r in rows}
        if len(currencies) != 1 or not all(currencies) or len(standards) != 1 or not all(standards):
            raise ValueError("原币或会计准则缺失/冲突")
        receipt.update(currency=next(iter(currencies)), accounting_standard=next(iter(standards)), complete=True)
        values = {}
        for normalized, field in FIELDS.items():
            codes = {"005005", "005007"} if field == "capex" else {normalized}
            candidates = [r for r in rows if r.get("STD_ITEM_CODE") in codes]
            matching = []
            for r in candidates:
                name = str(r.get("ORIG_ITEM_NAME") or "")
                if field == "cfo":
                    valid = bool(re.search("经营|經營|營運|营运", name) and "净" in name.replace("淨", "净"))
                elif field == "received_dividends":
                    valid = bool(re.search("收.*(股息|股利|分红|分紅)", name) and not re.search("支付|已付", name))
                elif field == "capex":
                    valid = bool(re.search("资本支出|資本開支|资本开支|固定资产|固定資產|厂房|廠房|设备|設備", name)
                                 and re.search("支出|開支|购|購|取得|付款", name))
                elif field == "dividends_paid":
                    valid = bool(re.search("股息|股利|分红|分紅", name))
                else:
                    valid = bool(re.search("回购|购回|購回|回購", name) and re.search("股份|股票|股权|股權|股本", name))
                if valid:
                    matching.append(r)
            reason = "未列示；未认定为零或不适用" if not candidates else "科目归属不明、重复或存在多个候选；未相加"
            if len(matching) == 1 and len([r for r in candidates if r.get("STD_ITEM_CODE") == matching[0]["STD_ITEM_CODE"]]) == 1:
                r = matching[0]
                value = r.get("AMOUNT")
                if isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value) and (field == "cfo" or (value >= 0 if field == "received_dividends" else value <= 0)):
                    values[normalized] = value if field == "cfo" else abs(value)
                    receipt["fields"][field] = dict(status="observed", value=values[normalized], raw_record=r,
                        excluded_candidates=[x for x in candidates if x is not r])
                    continue
                reason = "金额无效或现金支出方向冲突"
            receipt["fields"][field] = dict(status="unlisted" if not candidates else "rejected", reason=reason, raw_records=candidates)
        receipt.update(status="ok", reason="逐期原币现金流；按原科目名选择资本支出，未合并不同资产科目")
        return Statement(values, receipt, rows)
    except (ValueError, TypeError, KeyError) as error:
        receipt["reason"] = str(error)
        return Statement({}, receipt, rows)


def qualify(cashflow, income, currency):
    """Do not mix a new cash series with an incompatible income basis."""
    if not isinstance(cashflow, Statement):
        return Statement({}, dict(status="rejected", table=TABLE, fields={}, currency=None,
            reason="现金流缺少来源/原币/准则回执；未采用无证据字段"))
    e = cashflow.evidence
    standards = {r.get("ACCOUNT_STANDARD") for r in getattr(income, "rows", [])}
    if e.get("status") == "ok" and (e.get("currency") != currency or not standards
            or standards != {e.get("accounting_standard")}):
        e.update(status="rejected", reason="现金流与利润表币种/准则缺失或冲突；该期字段未采用",
                 rejected_values=dict(cashflow))
        cashflow.clear()
    return cashflow
