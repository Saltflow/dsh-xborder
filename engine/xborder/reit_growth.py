"""Observed recurring DPU trend; no security-specific or assumed growth rate."""
import math
from dataclasses import replace
from datetime import date, timedelta
from statistics import median
from .reit_adjustments import adjustment_items, adjustment_coverage, CONFIDENCE_DOWNGRADE

from .reit_data import (MIN_TREND_RATIOS, BASELINE_TREND_RATIOS,
                        MEDIUM_TREND_RATIOS, ANNUAL_TREND_OUTLIER_LIMIT)

QUARTERS_PER_YEAR = 4  # Calendar identity, not an empirical multiplier.


def estimate_growth(data, evidence):
    from .reit_assumptions import cash_reference
    periods = sorted((p for p in data.periods if p.end <= data.as_of and p.disclosed <= data.as_of),
                     key=lambda p: (p.start, p.end))
    breaks = [b for b in data.breakpoints if b["kind"] in ("fundraising", "asset_consolidation")
              and b["date"] <= data.as_of]
    cutoff = max((b["date"] for b in breaks), default=None)
    details = {p["end"]: p for p in evidence.get("periods", [])}
    latest = periods[-1] if periods else None
    observations, ratios, excluded = [], [], []
    for p in periods:
        reason, adjustment, dpu = None, None, None
        detail = details.get(p.end, {})
        structural = []
        items = adjustment_items(detail)
        opening = sum(float(item["amount"]) for item in items if item["category"] == "opening_cash" and item.get("amount") is not None)
        structural.extend(f"{item['category']}（{item['category_label']}）：{item.get('amount')}；{item.get('classification_basis')}"
                          for item in items if item["excludes_ratio"])
        if detail.get("accounting_change"):
            structural.append("该季度披露会计口径变更")
        if cutoff and p.start < cutoff:
            reason = "扩募/并表断点前或跨断点季度"
        elif p.asset_scope in ("mixed", "unverified") or p.asset_scope != latest.asset_scope:
            reason = "资产范围不可比"
        elif not p.shares or p.shares <= 0 or p.shares != latest.shares:
            reason = "份额口径缺失或与最新季度不同"
        elif not p.complete_quarter or p.basis != "single_quarter" or p.available is None:
            reason = "缺完整单季可供分配"
        elif not detail.get("bridge"):
            reason = "；".join(["缺经常性调整桥，未假定一次性调增为零",
                               *detail.get("normalization_gaps", [])])
        else:
            _, cash, _ = cash_reference(replace(data, periods=[p]), {"periods": [detail]})
            adjustment = cash["adjustments"][0]
            dpu = adjustment["adjusted"] / p.shares
            if dpu <= 0:
                reason = "调整后DPU非正：负值不可比，零值不用于几何环比"
        observations.append({"start": p.start, "end": p.end, "shares": p.shares,
            "asset_scope": p.asset_scope, "adjusted_dpu": dpu, "adjustment": adjustment,
            "raw_available": p.available, "opening_cash_adjustment": opening,
            "adjustment_items": items,
            "adjustment_coverage": adjustment_coverage(items),
            "unclassified_adjustment": any(item["unclassified_adjustment"] for item in items),
            "normalization_note": "分类结果统一驱动现金归一化及环比筛选；未分类金额保留原桥净额并降置信度",
            "structural_reasons": structural, "accounting_change": detail.get("accounting_change"),
            "accounting_basis": detail.get("accounting_basis"),
            "excluded_reason": reason, "source": p.source, "bridge_source": detail.get("bridge_source")})
    for previous, current in zip(observations, observations[1:]):
        row = {"from": previous["end"], "to": current["end"], "period_start": previous["start"]}
        structural = [*previous["structural_reasons"], *current["structural_reasons"]]
        if ((previous["shares"] and current["shares"] and previous["shares"] != current["shares"])
                or ("unverified" not in (previous["asset_scope"], current["asset_scope"])
                    and previous["asset_scope"] != current["asset_scope"])):
            structural.append("相邻季度份额或资产范围变化")
        if any(previous["start"] < b["date"] <= current["end"] for b in breaks):
            structural.append("相邻季度涉及扩募/并表断点")
        if (previous["accounting_basis"] and current["accounting_basis"]
                and previous["accounting_basis"] != current["accounting_basis"]):
            structural.append("相邻季度会计口径不同")
        structural = list(dict.fromkeys(structural))
        reason = previous["excluded_reason"] or current["excluded_reason"]
        if date.fromisoformat(previous["end"]) + timedelta(days=1) != date.fromisoformat(current["start"]):
            reason = "季度不连续，未跨缺口计算环比"
        reasons = [*structural, *([reason] if reason else [])]
        ratio = (current["adjusted_dpu"] / previous["adjusted_dpu"] - 1
                 if previous["adjusted_dpu"] and current["adjusted_dpu"] is not None
                 and previous["adjusted_dpu"] > 0 and current["adjusted_dpu"] > 0 else None)
        row.update(ratio=ratio, structural=bool(structural), structural_reasons=structural,
                   unclassified_adjustment=previous["unclassified_adjustment"] or current["unclassified_adjustment"],
                   reason="；".join(reasons) or None, usable=not reasons)
        ratios.append(row)
        if reasons:
            excluded.append(row)
    usable = [r for r in ratios if r["usable"]]
    n = len(usable)
    base_confidence = "medium" if n >= MEDIUM_TREND_RATIOS else "low"
    downgrade = any(r["unclassified_adjustment"] for r in usable)
    unresolved = [{"period_end": row["end"], **item} for row in observations
                  for item in row["adjustment_items"] if item["unclassified_adjustment"]]
    sufficient = n >= MIN_TREND_RATIOS
    log_mean = math.fsum(math.log1p(r["ratio"]) for r in usable) / n if sufficient else None
    median_quarter = median(r["ratio"] for r in usable) if sufficient else None
    median_annual = (1 + median_quarter) ** QUARTERS_PER_YEAR - 1 if sufficient else None
    geometric_annual = math.expm1(QUARTERS_PER_YEAR * log_mean) if sufficient else None
    outlier = sufficient and abs(median_annual) > ANNUAL_TREND_OUTLIER_LIMIT
    baseline_reason = (f"样本不足：{n} 个有效环比，至少需要 {MIN_TREND_RATIOS} 个" if not sufficient else
                       f"outlier：年化趋势超过±{ANNUAL_TREND_OUTLIER_LIMIT:.0%}，仅展示，禁止自动作基准" if outlier else
                       f"仅展示：至少 {BASELINE_TREND_RATIOS} 个有效环比才允许作基准" if n < BASELINE_TREND_RATIOS else None)
    return {"status": "outlier" if outlier else "estimated" if sufficient else "insufficient", "estimated": True,
        "growth_value": median_annual, "median_annualized": median_annual,
        "geometric_annualized": geometric_annual,
        "annualized_difference": median_annual - geometric_annual if sufficient else None,
        "quarterly_median": median_quarter,
        "quarterly_geometric_mean": math.expm1(log_mean) if sufficient else None,
        "outlier": outlier, "usable_for_baseline": n >= BASELINE_TREND_RATIOS and not outlier,
        "baseline_block_reason": baseline_reason,
        "sample_size": n, "dispersion": {"min": min((r["ratio"] for r in usable), default=None),
                                         "max": max((r["ratio"] for r in usable), default=None)},
        "confidence": CONFIDENCE_DOWNGRADE[base_confidence] if downgrade else base_confidence,
        "base_confidence": base_confidence, "confidence_downgraded": downgrade,
        "confidence_reason": "可用环比含未拆分调整项，保留样本但置信度降一档" if downgrade else None,
        "unclassified_adjustments": unresolved,
        "period_start": usable[0]["period_start"] if usable else None,
        "period_end": usable[-1]["to"] if usable else None,
        "method": "exclude structural pairs; growth=(1+median(usable_adjacent_ratios))^4-1; geometric mean is diagnostic only",
        "thresholds": {"minimum_ratios": MIN_TREND_RATIOS, "baseline_ratios": BASELINE_TREND_RATIOS,
                       "medium_ratios": MEDIUM_TREND_RATIOS, "annual_outlier_limit": ANNUAL_TREND_OUTLIER_LIMIT},
        "reason": None if sufficient else baseline_reason,
        "breakpoints": breaks, "cutoff": cutoff, "observations": observations,
        "ratios": ratios, "excluded_ratios": excluded,
        "sources": [r["source"] for r in observations],
        "limitations": "未去季节性，不保证预测准确；完整可比季报增多后估计通常更稳，仍可能受结构变化影响"}
