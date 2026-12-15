"""Independent, source-only listing age and annual sample adequacy."""
import calendar
from datetime import date, datetime
from math import isfinite


def ipo_date_value(value):
    for fmt in ("%Y-%m-%d", "%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(str(value), fmt).date()
        except ValueError:
            pass
    return None


def history_status(company, years=None, as_of=None):
    today = as_of or date.today()
    metadata = company.identity_metadata
    ipo = ipo_date_value(metadata.get("ipo_date"))
    if ipo and ipo > today:
        ipo = None
    recent = None
    listing_note = "上市日期未知；未用最早财报、申报或行情日期代替"
    if ipo:
        anniversary = date(ipo.year + 3, ipo.month,
                           min(ipo.day, calendar.monthrange(ipo.year + 3, ipo.month)[1]))
        recent = today < anniversary
        listing_note = "次新：所选证券上市未满 3 周年" if recent else "所选证券上市已满 3 周年"
    result = dict(ipo_date=ipo.isoformat() if ipo else None, is_recent_listing=recent,
                  listing_age_note=listing_note, history_years_available=None,
                  history_insufficient=None, history_tier=None, history_note="身份查询未加载年度财务，年数未判定",
                  history_as_of=today.isoformat(), ipo_date_source=metadata.get("source_notes", {}).get("ipo_date")
                  or (metadata.get("source_notes", {}).get("identity_sources") if ipo else None))
    if years is None:
        return result
    # Providers emit annual rows, not quarters/TTM. Keep incomplete rows visible,
    # but require paired revenue and income to count a complete comparable year.
    complete = sorted({row.year for row in years if row.period_end <= today and
                       all(v is not None and isfinite(v) for v in (row.revenue, row.net_income))})
    count = len(complete)
    tier, note = ("7+", "沿用现有窗口") if count >= 7 else (
        ("5-6", "历史不足：历史缩短，按实际窗口计算") if count >= 5 else
        ("3-4", "历史不足：低置信度；仅计算有效样本支持的指标，估值仍需通过既有模型必需字段门槛") if count >= 3 else
        ("<3", "历史不足：完整可比年度少于 3 年，专用模型历史窗口不足；估值是否降级及所用假设见当前报告，保留已有财务"))
    result.update(history_years_available=count, history_insufficient=count < 7,
                  history_tier=tier, history_note=note, comparable_years=complete,
                  history_count_basis="当前历史窗口内，具有收入与净利润且已结束的独立完整年度；不要求盈利，不以缺失行补数")
    return result


def history_status_text(status):
    return (f"上市日期：{status['ipo_date'] or '未知'}；{status['listing_age_note']}；"
            f"实际可比年度：{status['history_years_available']} 年；分档 {status['history_tier']}；{status['history_note']}")
