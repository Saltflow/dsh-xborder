"""Narrow deterministic extraction of REIT disclosure tables; no model extraction."""
from __future__ import annotations

import calendar
import re
from datetime import date
from decimal import Decimal

from ..reit_data import ReitDistribution, ReitPeriod, decimal_text, distribution_status

DAY = r"(\d{4})年(\d{1,2})月(\d{1,2})日"
NUMBER = r"(-?[\d,]+(?:\.\d+)?)"


def compact(text):
    separated = re.sub(r"(?<=[\d.])\s+(?=[\d.-])", "§", text)
    return re.sub(r"\s+", "", separated).replace("§", " ")


def day(match):
    return date(*(int(x) for x in match.groups())).isoformat() if match else None


def section(text, first, last):
    match = re.search(re.escape(first) + r"(.*?)" + re.escape(last), text, re.S)
    return match.group(1) if match else ""


def amount(text, label):
    match = re.search(re.escape(label) + NUMBER, text)
    return decimal_text(match.group(1)) if match else None


def parse_quarter(pages, announcement, founded):
    text = compact("\n".join(pages))
    title = compact(announcement["TITLE"])
    header = re.search(r"(\d{4})年第([1-4])季度报告", title)
    if not header or not re.search(header.group(0), text[:900]):
        raise ValueError("quarter title does not match PDF")
    code = announcement["FUNDCODE"]
    if not re.search(r"(?:基金(?:主|交易)?代码|基金代码|公募REITs代码)" + code, text):
        raise ValueError("quarter PDF security code not verified")
    year, quarter = map(int, header.groups())
    month = quarter * 3
    nominal_start = date(year, month - 2, 1).isoformat()
    end = date(year, month, calendar.monthrange(year, month)[1]).isoformat()
    start = max(nominal_start, founded)
    available = section(text, "3.3.1", "3.3.2")
    actual = section(text, "3.3.2", "3.3.3")
    if not available or "人民币元" not in available:
        raise ValueError("CNY distribution table missing or unsupported units")
    shares = amount(text, "报告期末基金份额总额")
    if shares is not None and Decimal(shares) != Decimal(shares).to_integral_value():
        raise ValueError("fractional report shares")
    current, cumulative = amount(available, "本期"), amount(available, "本年累计")
    no_actual = actual.startswith("本报告期的实际分配金额无。") or "本报告期及本年累计无实际分配金额" in actual
    paid = "0" if no_actual else amount(actual, "本期")
    ytd_paid = "0" if no_actual else amount(actual, "本年累计")
    ytd_start = max(f"{year}-01-01", founded)
    transition = re.search(DAY + r"[）)]?起至" + DAY + r"期间", available)
    if transition:
        ytd_start = date(*map(int, transition.groups()[:3])).isoformat()
    source = {**announcement["source"], "table": "3.3.1/3.3.2",
              "pages_checked": len(pages), "raw_available_table": available,
              "raw_actual_table": actual}
    gaps = []
    if current is None or cumulative is None:
        gaps.append("可供分配单季/累计字段未解析；留空")
    if paid is None or ytd_paid is None:
        gaps.append("实际分配字段未解析；不把缺失当零")
    row = ReitPeriod(start, end, "single_quarter", current, paid, ytd_start,
                     cumulative, ytd_paid, int(Decimal(shares)) if shares else None,
                     announcement["PUBLISHDATE"][:10], source,
                     start == nominal_start, gaps=gaps)
    expansion = section(text, "2.3", "2.4")
    events = []
    for match in re.finditer(r"(\d{4}-\d{2}-\d{2}).{0,80}?已完成扩募", expansion):
        events.append({"date": match.group(1), "kind": "fundraising", "source": announcement["source"]})
    listed = re.search(r"扩募份额上市时间为" + DAY, expansion)
    if listed:
        events.append({"date": day(listed), "kind": "new_units_listed", "source": announcement["source"]})
    consolidation = re.search(DAY + r"[（(]股权交割日[）)]", text)
    if consolidation:
        events.append({"date": day(consolidation), "kind": "asset_consolidation", "source": announcement["source"]})
    if "已完成扩募" in expansion and not consolidation:
        row.gaps.append("有扩募记录，资产并表日尚未核实")
        row.asset_scope = "unverified"
    return row, events


def parse_distribution(pages, announcement, as_of):
    text = compact("\n".join(pages))
    if not re.search(r"公募REITs代码" + announcement["FUNDCODE"], text):
        raise ValueError("distribution PDF security code not verified")
    announced = day(re.search(r"公告送出日期[：:]?" + DAY, text))
    if announced != announcement["PUBLISHDATE"][:10]:
        raise ValueError("announcement date mismatch")
    record = day(re.search(r"权益登记日" + DAY, text))
    ex = section(text, "除息日", "现金红利发放日")
    pay = section(text, "现金红利发放日", "分红对象")
    def channel_date(part, channel):
        return day(re.search(DAY + r"[（(]" + channel + r"[）)]", part))
    plan = re.search(r"本次公募REITs分红方案[（(]单位[：:]元/(\d+)份公募REITs份额[）)]" + NUMBER, text)
    per_unit = decimal_text(Decimal(plan.group(2).replace(",", "")) / Decimal(plan.group(1))) if plan and int(plan.group(1)) > 0 else None
    exchange_date = channel_date(pay, "场内")
    return ReitDistribution(announced, record, channel_date(ex, "场内"),
                            channel_date(ex, "场外"), exchange_date,
                            channel_date(pay, "场外"), per_unit,
                            distribution_status(exchange_date, as_of),
                            {**announcement["source"], "raw_dates": ex + pay,
                             "raw_plan": plan.group(0) if plan else None})
