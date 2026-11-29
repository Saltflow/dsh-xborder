"""Read-only technology presentation; reuse the existing projection and DCF."""
from copy import deepcopy
from math import isfinite

from .util import fmt_price

GROWTH_LIMITS = dict(assumed_max=1., implied_min=0., implied_max=5.)
GROWTH_MESSAGE = "模型无法为该增速提供可解释价格"
REQUIRED_DATA = ["出货量与ASP", "产能与客户结构", "或行业可比正常期资料"]


def apply_growth_guard(model):
    if model.get("profile") != "tech_cycle":
        return
    reverse = model.get("reverse_dcf") or {}
    assumed, implied = reverse.get("assumed_g1"), reverse.get("implied_g1")
    triggers = []
    if assumed is not None and assumed > GROWTH_LIMITS["assumed_max"]:
        triggers.append("假设g1 > 100%")
    if implied is not None and (implied < GROWTH_LIMITS["implied_min"] or implied > GROWTH_LIMITS["implied_max"]):
        triggers.append("隐含g1 < 0 或 > 500%")
    if triggers:
        model["growth_guard"] = dict(triggers=triggers, limits=GROWTH_LIMITS.copy(),
                                    required_data=REQUIRED_DATA, calculation_reason=model.get("reason"))
        model.update(status="growth_unmodelled", reason=GROWTH_MESSAGE,
                     projections={}, warnings=[GROWTH_MESSAGE])


def outputs(history, model):
    from .tech_cycle import project
    from .valuation import price_for_hurdle
    implied = dict(model.get("reverse_dcf") or {})
    if model.get("status") == "growth_unmodelled":
        def pct(value):
            return f"{value:.2%}" if value is not None else "未求得"
        implied.update(judgment=GROWTH_MESSAGE, required_data=REQUIRED_DATA,
                       conclusion=f"现价隐含 g1 = {pct(implied.get('implied_g1'))}（模型假设 {pct(implied.get('assumed_g1'))}）；{GROWTH_MESSAGE}")
        return dict(tech_implied_growth=implied, price_range=dict(status="growth_unmodelled", reason=GROWTH_MESSAGE))
    delta = implied.get("delta_pp")
    implied["judgment"] = ("市场预期与你的假设基本一致" if abs(delta) < 5 else
                            "市场预期高于你的假设" if delta > 0 else "市场预期低于你的假设"
                            ) if implied.get("status") == "ok" and delta is not None else "隐含增长不可用：" + str(implied.get("reason") or "缺资料")
    currency = history.company.price_currency
    band = dict(status="unavailable", hurdle=.07, variable="g1", perturbation=.2,
                fixed="g2及其余参数固定；不是统计置信区间", currency=currency,
                low=None, base=None, high=None, contains_current=None, paths=[])
    if model.get("status") == "ok":
        raw = model["inputs"]["base"]
        for factor in (.8, 1., 1.2):
            candidate = deepcopy(raw)
            candidate["g1"]["value"] *= factor
            row = dict(factor=factor, g1=candidate["g1"]["value"], price=None, price_fin=None, reason=None)
            try:
                value = price_for_hurdle(project(history, "base", candidate), .07)
                fx = history.fx_current
                if value is None or not isfinite(value) or not fx or not isfinite(fx) or fx <= 0:
                    raise ValueError("7%对应价或汇率不可用")
                row.update(price_fin=value, price=value/fx)
            except (ValueError, TypeError, OverflowError) as error:
                row["reason"] = str(error)
            band["paths"].append(row)
        prices = [r["price"] for r in band["paths"]]
        band["base"] = prices[1]
        if all(p is not None for p in prices):
            lo, hi = min(prices), max(prices)
            current = history.current_price
            band.update(status="ok", low=lo, high=hi,
                        contains_current=lo <= current <= hi if current is not None and isfinite(current) else None)
        else:
            band["reason"] = "部分路径不可计算；不构造完整区间"
    else:
        band["reason"] = model.get("reason") or "主路径不可用"
    def pct(value):
        return f"{value:.2%}" if value is not None else "—"
    band["display"] = f"{fmt_price(band['low'], currency)}–{fmt_price(band['high'], currency)}" if band["status"] == "ok" else "—（区间不可用）"
    implied["conclusion"] = (f"现价隐含 g1 = {pct(implied.get('implied_g1'))}（模型假设 {pct(implied.get('assumed_g1'))}）；"
                             f"7% 要求下对应价区间 {band['display']}（假设 ±20%）")
    return dict(tech_implied_growth=implied, price_range=band)


def discipline_rows(model, current, currency):
    implied, band = model["tech_implied_growth"], model["price_range"]
    values = " / ".join(fmt_price(band[k], currency) for k in ("low", "base", "high"))
    return [["当前价", fmt_price(current, currency)], ["7%对应价区间（g1±20%）", band["display"]],
            ["7%对应价：低 / 基准 / 高", values], ["判断", implied["judgment"]],
            ["区间口径", band.get("reason") or band["fixed"]],
            ["单点值仅作参考", fmt_price(band["base"], currency)]]


def unmodelled_report(bundle):
    model, target = bundle.driver_model, bundle.target
    guard = model["growth_guard"]
    lines = [f"# 科技增长超出可解释范围｜{target.company.name}（{target.company.key}）", "",
             "**状态：growth_unmodelled（增长路径尚未建模）**", "",
             model["tech_implied_growth"]["conclusion"], "",
             f"当前行情：{fmt_price(target.current_price, target.company.price_currency)}（{target.current_price_date}）；仅作市场参考。", "",
             "触发条件：" + "；".join(guard["triggers"]), "",
             "需要补充：" + "、".join(guard["required_data"]) + "。", "",
             "隐含g1仅为原模型固定g2及其余参数的首期反解，作为诊断保留，不构成可定价结论。"]
    if guard.get("calculation_reason"):
        lines += ["", "原计算缺口：" + guard["calculation_reason"]]
    lines += ["", "## 参数来源", ""]
    for key in ("g1", "g2", "gN", "marginN", "cfo_ratio", "capex_ratio"):
        item = model.get("inputs", {}).get("base", {}).get(key, {})
        lines.append(f"- {key}：{item.get('value')}；{item.get('source', '缺资料')}")
    return "\n".join(lines)
