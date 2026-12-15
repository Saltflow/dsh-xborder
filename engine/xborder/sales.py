"""Seven-year operating assumptions shared by research and offline comparison."""
from copy import copy
from datetime import date
from math import isfinite
from statistics import median

# XB-20261215 approved research policy. Sales increments and margins use
# historical quartiles. Excess incremental sales fade to zero over the horizon.
POLICY = "营业额增量 v1（2026-12-15 研究假设）"
QUANTILES = {"low": 0.25, "base": 0.50, "high": 0.75}
N = 7


def path(start, margin, delta, mature, g=0.0, target=None):
    """Annual rates consumed by statement_path. A target replaces the first increment."""
    if not all(isfinite(x) for x in (start, margin, delta, mature, g)) or start <= 0 or g <= -1:
        raise ValueError("收入起点或路径输入无效")
    weights = [(N - i - 1) / (N - 1) for i in range(N)]
    extra = delta - start * g
    if target is not None:
        if not isfinite(target) or target <= 0:
            raise ValueError("目标收入须为正")
        scale = sum(w * (1 + g) ** (N - i - 1) for i, w in enumerate(weights))
        extra = (target - start * (1 + g) ** N) / scale
    sales, rates = start, []
    for weight in weights:
        increment = sales * g + weight * extra
        if sales + increment <= 0:
            raise ValueError("收入路径降至零或以下，须另给经营假设")
        rates.append(increment / sales)
        sales += increment
    # Flat margin at the last two observations keeps the transition continuous.
    margins = [margin + (mature - margin) * i / (N - 1) for i in range(1, N)] + [mature]
    margins[-2] = mature
    return rates, margins


def apply_interim(t, evidence):
    """Attach a verified YTD pair to the restored copy only, never to the source."""
    now, then, receipt = evidence["pair"]
    if (evidence["symbol"] != t.company.key or evidence["currency"] != t.company.financial_currency
            or evidence["annual_end"] != t.latest.period_end.isoformat() or not receipt.get("sha256")):
        raise ValueError("中期证据与证券、财报币或年度不符")
    if t.ttm_revenue is not None or t.ttm_net_income is not None:
        raise ValueError("已有滚动资料，不用外部配对覆盖")
    # 52/53-week SEC comparatives in one 10-Q can end in different months.
    matched_filing = now.get("accession") and now["accession"] == then.get("accession")
    if not then["end"] < evidence["annual_end"] < now["end"] or (
        date.fromisoformat(now["end"]).year - date.fromisoformat(then["end"]).year != 1
        or (not matched_filing and now["end"][5:7] != then["end"][5:7])
    ):
        raise ValueError("中期配对时序错误")
    for x in now, then:
        if not x["end"] <= x["notice"] <= t.current_price_date.isoformat():
            raise ValueError("中期披露日期不合格")
        if not all(isfinite(x[key]) for key in ("revenue", "profit")):
            raise ValueError("中期配对缺失")
    t.ttm_revenue = t.latest.revenue + now["revenue"] - then["revenue"]
    t.ttm_net_income = t.latest.net_income + now["profit"] - then["profit"]
    t.source_notes.update(ttm_period_end=now["end"], ttm_notice_date=now["notice"],
                          ttm_components=f"{evidence['annual_end']} + {now['end']} − {then['end']}", ttm_basis="全年加本期累计减上年同期",
                          sales_evidence=evidence)


def inputs(t, assumptions):
    from .drivers import _quantile
    rev, ni = t.ttm_revenue, t.ttm_net_income
    stamp = t.source_notes.get("ttm_period_end")
    if None in (rev, ni) or rev <= 0 or not stamp or not (
        t.latest.period_end.isoformat() <= stamp <= t.current_price_date.isoformat()
    ):
        raise ValueError("缺少报价日前可用的同期间滚动收入和归母利润")
    margin = ni / rev
    history = t.years
    if any(y.currency != t.company.financial_currency or y.period_end > t.current_price_date
           or (y.filing_date and y.filing_date > t.current_price_date) for y in history):
        raise ValueError("历史币种或可用日期冲突")
    if assumptions.diagnostics.get("history_comparable") is False:
        # Keep the existing event policy (recent vs flat) once, never pool pre-break data.
        fixed = {s: (rev * assumptions.scenario(s)["revenue_growth"], margin,
                     assumptions.scenario(s)["reinvestment_roe"]) for s in QUANTILES}
        return fixed, "口径变化，旧年度不参与分位数。把近期或零增速换成首年收入增量，之后逐年收敛。净利率沿用滚动值，ROE沿用事件口径。"
    if len(history) < 3 or any(b.year != a.year + 1 for a, b in zip(history, history[1:])):
        raise ValueError("缺少连续可比年度")
    if t.parent_roe_unavailable or any(None in (y.revenue, y.net_income, y.roe) or y.revenue <= 0 for y in history):
        raise ValueError("历史收入、归母利润或ROE有缺口")
    changes = [b.revenue - a.revenue for a, b in zip(history, history[1:])]
    margins = [y.net_income / y.revenue for y in history]
    roe = median(y.roe for y in history)
    return {s: (_quantile(changes, p), _quantile(margins, p), roe)
            for s, p in QUANTILES.items()}, "可比年度新增营业额和净利率取P25、中位、P75。再投资回报采用历史ROE中位数。"


def activate(target, panel, assumptions, years):
    """Only called for new automatic research. Freeze defaults in the panel."""
    from .drivers import SUPPORTED
    from .providers.sales_interim import paired
    from .tech_cycle import applies

    if (years != N or panel["profile"] in SUPPORTED or applies(target.company, panel)
            or (panel["profile"] == "baijiu" and panel.get("tier2", {}).get("unit_sales_facts"))):
        return
    t = copy(target)
    t.source_notes = dict(target.source_notes)
    try:
        if t.ttm_revenue is None and t.ttm_net_income is None:
            apply_interim(t, paired(t))
        anchors, method = inputs(t, assumptions)
        defaults = {}
        for name, (delta, margin, roe) in anchors.items():
            if not isfinite(roe) or roe <= 0:
                raise ValueError("历史再投资回报率不可用")
            growth, margins = path(t.ttm_revenue, t.ttm_net_income / t.ttm_revenue, delta, margin)
            defaults[name] = dict(revenue_growth=growth, net_margin=margins,
                                  perpetual_growth=0., reinvestment_roe=roe)
    except (ValueError, TypeError, KeyError, OverflowError) as error:
        basis = "成对滚动数据" if target.ttm_revenue is not None and target.ttm_net_income is not None else "完整年度"
        panel["sales_path"] = dict(status="unavailable", policy=POLICY, reason=str(error),
            as_of=str(target.current_price_date), replacement=basis,
            message=f"营业额增量法缺项（{error}）。保留原财务代理，起点取{basis}，价格未使用增量法。")
        return
    target.ttm_revenue, target.ttm_net_income = t.ttm_revenue, t.ttm_net_income
    target.source_notes.update(t.source_notes)
    panel["sales_path"] = dict(status="ok", defaults=defaults, policy=POLICY,
        as_of=t.source_notes["ttm_period_end"], message=method +
        "默认首年营业额增量逐年等额收敛至第七年为零，净利率第六年达到设定值，期后零增长。修改后以逐年参数为准。")
