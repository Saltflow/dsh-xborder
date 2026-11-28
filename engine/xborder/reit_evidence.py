"""Calculation-only supplements; the accepted data command remains unchanged."""
from __future__ import annotations

import re
from .reit_adjustments import sourced_classifications, adjustment_coverage
from .reit_data import current_report_source
from .reit_errors import ReitError, acquisition_error

from .providers.reit_tables import compact, section


def accounting_change(text, source):
    """Only affirmative current-period disclosures in the already-read pages."""
    for sentence in re.split(r"[。；]", text):
        if (re.search(r"(?:本报告期|本期|报告期间).*会计(?:政策|估计|口径).*(?:变更|变动|变化)", sentence)
                and not re.search(r"未|没有|不存在|无重大|无会计|不涉及|不适用|可能|将|若|假设", sentence)):
            return {"reason": sentence, "source": source}
    return None


def valuation_evidence(provider, data):
    """Read only the already-targeted quarterly distribution/adjustment tables."""
    records = []
    for period in data.periods:
        report_source = current_report_source(period.source)
        raw = report_source.get("raw_actual_table", "")
        match = re.search(r"本期(-?[\d,]+(?:\.\d+)?)\s+(-?[\d,]+(?:\.\d+)?)", raw)
        available = report_source.get("raw_available_table", "")
        unit = re.search(r"本期(-?[\d,]+(?:\.\d+)?)\s+(-?[\d,]+(?:\.\d+)?)", available)
        item = {"start": period.start, "end": period.end,
                "actual_per_unit_reported": match.group(2).replace(",", "") if match else None,
                "available_per_unit_reported": unit.group(2).replace(",", "") if unit else None,
                "source": period.source, "current_report_source": report_source,
                "bridge": None, "normalization_gaps": []}
        if period.actual_distributed == "0":
            item["actual_per_unit_reported"] = "0"
        try:
            if not report_source.get("url"):
                raise ValueError("current_report_source.url 缺失")
            pages, source = provider.pdf(report_source["url"], 8)
            item["accounting_change"] = accounting_change(compact("\n".join(pages)), source)
            bridge = section(compact("\n".join(pages)), "3.3.3", "3.3.4")
            item["bridge"] = bridge
            item["bridge_source"] = source
            item["adjustment_items"] = sourced_classifications(data.fund.code, item, data.as_of)
            item["adjustment_coverage"] = adjustment_coverage(item["adjustment_items"])
            if any(row["excludes_ratio"] for row in item["adjustment_items"]):
                item["normalization_gaps"].append("含已分类非经常调整项，不能把总可供分配全当可重复经营现金")
            if any(row["unclassified_adjustment"] for row in item["adjustment_items"]):
                item["normalization_gaps"].append("未分类调整行保留原桥净额，不按期初现金扣除；经常性待核")
            if not bridge:
                item["normalization_gaps"].append(
                    f"{period.start}至{period.end} 缺字段 bridge（当前报告3.3.3调整桥）：{report_source['url']}")
        except Exception as exc:
            if isinstance(exc, ReitError) and exc.code == "dependency_missing":
                raise
            item["error"] = acquisition_error(exc, report_source.get("url", "current_report_source.url")).to_dict()
            item["normalization_gaps"].append(
                f"{period.start}至{period.end} 缺字段 bridge；adjustment table unavailable: {exc}")
        records.append(item)
    return {"periods": records, "historical_payment_coverage": None,
            "note": "季度实派按报告观测区间展示；尚未证明截至估值日的完整12个月支付流水"}
