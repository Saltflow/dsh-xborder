"""Chart-ready summary data, owned by Python and rendered verbatim by the client.

The client must not derive valuation, dividend or period semantics from raw
forecast rows.  This module exposes a small, versioned contract for the three
core charts (value, operating path, value composition) plus the optional peer
scatter.  Missing data is reported as unavailable with a reason rather than an
empty series.
"""

from __future__ import annotations

import re
from math import isfinite
from typing import Any

from .business import overview
from .cashflow import cash_period
from .models import ReportBundle

SCHEMA_VERSION = 1

# metric key -> (label, scale, percent, historical_note)
_METRICS = {
    "net_income": ("归母净利润", 1e9, False, None),
    "revenue": ("营业收入", 1e9, False, None),
    "eps": ("每股收益", 1, False, None),
    "dps": ("每股分配", 1, False,
            "历史为披露/折算的每股分配，预测为模型分配；两者不是同一口径"),
    "fcf": ("自由现金（模型口径）", 1e9, False,
            "历史为财报现金代理，预测为模型现金；两者不是同一口径"),
    "roe": ("ROE", 1, True, None),
}

_DEFAULT_METRICS = {
    "statement": ("net_income", "revenue"),
    "generic": ("net_income", "revenue"),
    "bank": ("net_income", "roe"),
    "insurance": ("net_income", "roe"),
    "insurance_sotp": ("dps", "eps"),
    "coal": ("dps", "fcf"),
    "mineral_mining": ("fcf", "dps"),
    "oil_gas": ("fcf", "dps"),
    "nuclear": ("fcf", "dps"),
    "nuclear_platform": ("dps", "fcf"),
    "unit_sales": ("fcf",),
    "holding": ("fcf",),
}

_ETF_METRICS = {
    "pe": ("PE", 1, False),
    "pb": ("PB", 1, False),
    "roe": ("ROE", 1, True),
    "eps_index": ("指数 EPS", 1, False),
    "dividend_yield": ("股息率", 1, True),
}


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        return None
    return float(value)


def _value_kind_for(projection, profile: str | None, *, etf: bool = False) -> tuple[str, str]:
    if etf:
        return "etf_pv", "每份可分配利润的折现值"
    if projection.terminal_mode == "finite_explicit_zero":
        return "dividend_pv", "30年每股股息现值（终值0）"
    if projection.cash_flow_basis == "dps":
        return "dividend_pv", "每股分配现值"
    return "equity", "每股股权价值"


def _currency_unit(currency: str, kind: str) -> str:
    if kind == "percent":
        return "%"
    if kind == "share":
        return f"{currency}/股"
    return f"{currency} bn"


def _history_points(history, key: str) -> list[dict[str, Any]]:
    points = []
    for year in history.years:
        value = _finite(history.comparable(year, key))
        if value is None:
            continue
        points.append({
            "period": str(year.year),
            "period_end": year.period_end.isoformat(),
            "value": value,
        })
    return points


def _roe_for_year(projection, index: int, opening_equity: float | None) -> float | None:
    years = projection.years
    if index <= 0 or index > len(years):
        return None
    year = years[index - 1]
    opening = opening_equity if index == 1 else years[index - 2].equity
    if opening is None or not opening:
        return None
    return _finite(year.net_income / opening) if year.net_income is not None else None


def _forecast_points(projection, key: str, opening_equity: float | None = None) -> list[dict[str, Any]]:
    points = []
    for index, year in enumerate(projection.years, 1):
        if key == "roe":
            value = _roe_for_year(projection, index, opening_equity)
        else:
            value = _finite(getattr(year, key, None))
        if value is None:
            continue
        period = cash_period(projection, index)
        points.append({
            "period": str(year.year),
            "year": year.year,
            "period_start": period.get("period_start"),
            "period_end": period.get("period_end"),
            "elapsed_period_days": period.get("elapsed_period_days"),
            "value": value,
        })
    return points


def _etf_operating(bundle: ReportBundle) -> dict[str, Any]:
    metrics = bundle.etf_metrics if isinstance(bundle.etf_metrics, dict) else {}
    rows = metrics.get("annual") if isinstance(metrics.get("annual"), list) else []
    if not rows:
        return {"available": False, "reason": "ETF 没有可用的年度指数历史",
                "metrics": [], "selected": None}
    built = []
    for key, (label, scale, percent) in _ETF_METRICS.items():
        points = []
        for row in rows:
            value = _finite(row.get(key))
            if value is None:
                continue
            period = row.get("year")
            if period is None:
                continue
            points.append({"period": str(period), "year": period, "value": value})
        if points:
            built.append({
                "key": key, "label": label, "scale": scale, "percent": percent,
                "unit": "%" if percent else ("x" if key in ("pe", "pb") else "index"),
                "history_comparable": True, "history_note": None,
                "history": points, "forecast": {},
            })
    if not built:
        return {"available": False, "reason": "ETF 年度历史没有可画指标",
                "metrics": [], "selected": None}
    return {"available": True, "metrics": built, "selected": built[0]["key"],
            "note": "ETF 只展示指数历史；不把指数历史冒充基金净值或公司盈利预测。"}


def _operating(bundle: ReportBundle, profile: str | None) -> dict[str, Any]:
    if bundle.target.company.is_etf:
        return _etf_operating(bundle)
    if not bundle.valuations or "base" not in bundle.valuations:
        return {"available": False, "reason": "没有可用的业务驱动投影",
                "metrics": [], "selected": None}
    currency = bundle.target.company.financial_currency
    keys = _DEFAULT_METRICS.get(profile or "", ())
    opening_equity = bundle.target.latest.equity if bundle.target.years else None
    metrics: list[dict[str, Any]] = []
    for key in keys:
        label, scale, percent, note = _METRICS[key]
        if key == "fcf" and profile == "unit_sales":
            label = "归母可用现金"
        unit_kind = "percent" if percent else ("share" if key in ("dps", "eps") else "money")
        history = _history_points(bundle.target, key)
        if profile == "holding":
            label = "剩余持股净回款减额外注资"
            note = "历史为经营净现金加投资活动已收股息，含已售项目。预测仅计剩余项目。"
            history = [dict(period=str(y.year), period_end=str(y.period_end),
                            value=y.cfo+y.investment_income_cash if y.cfo is not None and y.investment_income_cash is not None else None)
                       for y in bundle.target.years]
        forecast = {
            scenario: _forecast_points(result.projection, key, opening_equity)
            for scenario, result in bundle.valuations.items()
            if scenario in ("low", "base", "high")
        }
        has_forecast = any(points for points in forecast.values())
        if not history and not has_forecast:
            continue
        metrics.append({
            "key": key,
            "label": label,
            "unit": _currency_unit(currency, unit_kind),
            "scale": scale,
            "percent": percent,
            "history_comparable": note is None,
            "history_note": note,
            "history": history,
            "forecast": forecast,
        })
    if not metrics:
        return {
            "available": False,
            "reason": "该模型没有可画出的经营序列（历史与预测均缺）",
            "metrics": [],
            "selected": None,
        }
    selected = next(
        (m["key"] for m in metrics if any(m["forecast"].get(s) for s in ("low", "base", "high"))),
        metrics[0]["key"],
    )
    return {"available": True, "metrics": metrics, "selected": selected,
            "note": "历史与预测分线显示；口径不可比时不会连成一条曲线。"}


def _valuation(bundle: ReportBundle) -> dict[str, Any]:
    company = bundle.target.company
    grid = sorted(float(rate) for rate in bundle.hurdles["grid"])
    scenarios: dict[str, Any] = {}
    for scenario, result in (bundle.valuations or {}).items():
        if scenario not in ("low", "base", "high"):
            continue
        kind, label = _value_kind_for(result.projection, (bundle.driver_model or {}).get("profile"), etf=company.is_etf)
        values = {}
        for rate in grid:
            quote = _finite(result.hurdle_prices_quote.get(rate))
            values[str(rate)] = {
                "quote": quote,
                "financial": _finite(result.hurdle_prices.get(rate)),
                "status": "ok" if quote is not None else "unavailable",
                "reason": None if quote is not None else (
                    result.projection.bridge.get("valuation_gap") or "该折现率下没有产生可用现值"),
            }
        scenarios[scenario] = {
            "label": result.label,
            "value_kind": kind,
            "value_label": label,
            "values": values,
        }
    available = bool(scenarios) and any(
        point["quote"] is not None for scenario in scenarios.values()
        for point in scenario["values"].values()
    )
    default_rate = float(bundle.hurdles["buy"])
    base_scenario = scenarios.get("base")
    default_available = (
        base_scenario["values"].get(str(default_rate), {}).get("quote") is not None
        if base_scenario is not None else False
    )
    reason = None
    if not available:
        driver = bundle.driver_model or {}
        reason = (driver.get("valuation_error")
                  or driver.get("reason")
                  or next((item for item in (bundle.model_failure or []) if item), None)
                  or "没有可用的情景现值")
    return {
        "available": available,
        "currency": company.price_currency,
        "financial_currency": company.financial_currency,
        "current_price": _finite(bundle.target.current_price),
        "price_date": bundle.target.current_price_date.isoformat() if bundle.target.current_price is not None else None,
        "rates": grid,
        "default_rate": default_rate,
        "default_available": default_available,
        "scenarios": scenarios,
        "reason": reason,
    }


def _sources(bundle: ReportBundle, profile: str | None) -> list[str]:
    """Only expose sources actually used by the selected, dated model inputs."""

    found: list[str] = []
    url_pattern = re.compile(r"https?://[^\s'\"<>）)；;，]+")

    def add(value):
        if isinstance(value, str):
            for url in url_pattern.findall(value):
                url = url.rstrip(".,;:)]}")
                if url not in found:
                    found.append(url)
        elif isinstance(value, dict):
            for item in value.values():
                add(item)
        elif isinstance(value, list):
            for item in value:
                add(item)

    base = (bundle.valuations or {}).get("base")
    bridge = base.projection.bridge if base is not None else {}
    if profile == "coal":
        add(bridge.get("coal_reserve_inputs"))
    elif profile == "mineral_mining":
        add(bridge.get("mineral_reserve_inputs"))
    elif profile == "oil_gas":
        add((bridge.get("oil_reserves") or {}).get("sources"))
    elif profile == "unit_sales":
        facts = (bundle.industry or {}).get("tier2", {}).get("unit_sales_facts") or {}
        selected_years = {
            str(year.year) for year in bundle.target.years
            if year.filing_date and year.filing_date <= bundle.target.current_price_date
        }
        for year, item in facts.items():
            if str(year) in selected_years and isinstance(item, dict):
                add(item.get("source"))
    elif profile in ("nuclear", "nuclear_platform"):
        tier2 = (bundle.industry or {}).get("tier2") or {}
        add(tier2.get("units") or tier2.get("projects"))
    elif profile in ("holding", "insurance_sotp"):
        card = (bundle.workbench or {}).get("business")
        if isinstance(card, dict):
            add(card.get("sources"))
    return found


def _composition(bundle: ReportBundle, profile: str | None) -> dict[str, Any]:
    card = (bundle.workbench or {}).get("business")
    if not isinstance(card, dict):
        card = overview(bundle, profile) if profile else None
    if not isinstance(card, dict):
        return {"available": False, "reason": "该模型没有可加的业务分项；请查看经营路径和报告"}
    parts = card.get("parts")
    if not isinstance(parts, list) or not parts:
        return {"available": False, "reason": "该模型没有可加的业务分项；请查看经营路径和报告"}
    scenario = "base"
    unit = card.get("financial_currency") or bundle.target.company.financial_currency
    rate = _finite(card.get("hurdle"))
    valuation = (bundle.valuations or {}).get(scenario)
    main_value = None
    if valuation is not None and rate is not None:
        main_value = _finite(valuation.hurdle_prices.get(rate))
    rows = []
    for part in parts:
        value = _finite((part.get("values") or {}).get(scenario))
        if value is None:
            return {"available": False, "reason": "业务分项在基准情景下不完整"}
        rows.append({"key": part.get("label") or "part", "label": part.get("label") or "分项",
                     "basis": part.get("basis"), "value": value})
    total = sum(row["value"] for row in rows)
    card_total = _finite((card.get("prices") or {}).get(scenario))
    if not isfinite(total):
        return {"available": False, "reason": "业务分项合计超出可计算范围"}
    if main_value is None:
        return {
            "available": True, "scenario": scenario, "rate": rate, "currency": unit,
            "parts": rows, "total": total, "reported_total": None, "card_total": card_total,
            "difference": None, "reconciled": None,
            "note": "缺少同情景、同利率的主估值参照；分项合计只能与业务卡自身的总额比较。",
        }
    if not isfinite(main_value):
        return {"available": False, "reason": "主估值参照不是有限数值"}
    difference = total - main_value
    tolerance = max(1.0, abs(total)) * 1e-6
    if not isfinite(difference) or not isfinite(tolerance):
        return {"available": False, "reason": "分项与主值的差额超出可计算范围"}
    reconciled = abs(difference) <= tolerance
    return {
        "available": True,
        "scenario": scenario,
        "rate": rate,
        "currency": unit,
        "parts": rows,
        "total": total,
        "reported_total": main_value,
        "card_total": card_total,
        "difference": difference,
        "tolerance": tolerance,
        "reconciled": reconciled,
        "note": None if reconciled else "分项合计与主估值不一致；请以报告表格为准，不把差额伪装成其他分项。",
    }


def _semantics(valuation: dict[str, Any], company) -> dict[str, Any]:
    if not valuation.get("available"):
        return {"value_kind": "unavailable", "label": "不可估值", "comparable": False}
    if company.is_etf:
        return {"value_kind": "etf_pv", "label": "每份可分配利润的折现值", "comparable": True}
    scenarios = list((valuation.get("scenarios") or {}).values())
    if not scenarios:
        return {"value_kind": "unavailable", "label": "不可估值", "comparable": False}
    kinds = {scenario["value_kind"] for scenario in scenarios}
    labels = {scenario["value_label"] for scenario in scenarios}
    if len(kinds) > 1 or len(labels) > 1:
        return {"value_kind": "mixed", "label": "情景口径不一致，不能直接比较", "comparable": False}
    return {
        "value_kind": scenarios[0]["value_kind"],
        "label": scenarios[0]["value_label"],
        "comparable": True,
    }


def build_charts(bundle: ReportBundle) -> dict[str, Any]:
    """Return the chart contract for one calculated bundle."""

    driver = bundle.driver_model or {}
    profile = driver.get("profile")
    company = bundle.target.company
    result_id = None
    if isinstance(bundle.workbench, dict):
        result_id = bundle.workbench.get("result_id")
    valuation = _valuation(bundle)
    operating = _operating(bundle, profile)
    composition = _composition(bundle, profile)
    years = bundle.target.years
    return {
        "schema_version": SCHEMA_VERSION,
        "result_id": result_id,
        "model": profile,
        "valuation_basis": bundle.valuation_basis,
        "windows": {
            "forecast_years": (len(bundle.valuations["base"].projection.years)
                               if profile == "insurance_sotp" and "base" in bundle.valuations else bundle.forecast_years),
            "history_years": len(years),
            "first_fiscal": years[0].year if years else None,
            "last_fiscal": years[-1].year if years else None,
            "valuation_date": bundle.target.current_price_date.isoformat(),
        },
        "semantics": _semantics(valuation, company),
        "valuation": valuation,
        "operating": operating,
        "composition": composition,
        "sources": _sources(bundle, profile),
        "notes": [
            "图表数据由 Python 生成；客户端只格式化与绘制，不推算估值、股息或期间。",
            *(["显式期 30 年、终值 0、期后账面不计"] if profile == "insurance_sotp" else []),
            "不可用项必须显示原因，不用空序列或零代替。",
        ],
        "currency": {
            "price": company.price_currency,
            "financial": company.financial_currency,
        },
    }
