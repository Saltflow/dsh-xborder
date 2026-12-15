"""On-demand portfolio comparison over the exact projections already priced by XBorder."""
from collections import defaultdict
from dataclasses import asdict
from datetime import date
from math import fsum, isclose, isfinite

from .cashflow import cash_flow_value, discount_year, valuation_years
from .fx import fixed_rate
from .identity import issuer_key, normalize_listing
from .model_specs import SCENARIOS, version
from .models import Projection, ProjectionYear
from .valuation import price_for_hurdle
from .workbench import digest

LABELS = {"low": "悲观", "base": "基准", "high": "乐观"}
# 52 bisections match the fraction bits of a Python float. This controls
# numerical resolution only, never a price or a default business assumption.
BISECTIONS = 52
POLICY = ("按各快照报价和固定汇率折算人民币，同一折现率重算每条经营路径。"
          "隐含折现率令组合现值等于投入，不是个股收益率加权平均或实际年回报。"
          "调权用连续比例，不含税费、最小手数或交易执行。")


def compact(path):
    """Only keep discounting inputs, never company statements or peer histories."""
    keys = ("profile", "coal_reserves", "oil_reserves", "terminal_year", "opening_cash_per_share", "next_cash_per_share")
    fields = asdict(path)
    bridge = {key: fields["bridge"][key] for key in keys if key in fields["bridge"]}
    bridge["cash_flow_schedule"] = [
        {"discount_years": discount_year(path, t)} for t, _ in enumerate(valuation_years(path), 1)]
    return dict(fields, bridge=bridge)


def unavailable(bundle):
    h = bundle.target
    if h.company.is_etf or bundle.quality.get("reference"):
        return "该结果是基金或参考区间，不能与股票三情景现金流合并。"
    if not bundle.workbench or not h.current_price or h.current_price <= 0 or set(bundle.valuations) != set(SCENARIOS):
        return "缺少报价或可复算的三情景现金流，请核对单股报告。"
    if any(v.projection.bridge.get("valuation_gap") for v in bundle.valuations.values()):
        return "组合需要三组可定价情景。单股其余情景仍可在研报查看。"
    if bundle.quality.get("grade") in ("C", "D"):
        return "资料不足，仅供参考，组合未采用该标的。"
    fx = fixed_rate(h.company.price_currency, h.company.financial_currency)
    if not fx or not h.fx_current or not isclose(h.fx_current, fx):
        return "快照汇率与固定汇率表不一致，请重新研究该证券。"
    return None


def freeze(bundle):
    """Carry the actual model outputs. No price interpolation or growth proxy."""
    work = bundle.workbench
    if unavailable(bundle) or not work.get("recipe"):
        return None
    h, model = bundle.target, work["recipe"]["model_id"]
    c = h.company
    business = {"oil_gas": "油气", "coal": "煤炭", "nuclear": "核电", "nuclear_platform": "核电", "bank": "银行"}
    risk = business.get(model) or {"baijiu": "白酒"}.get(c.subsector) or c.subsector or c.sector
    data = dict(code=normalize_listing(c.key), name=c.name, issuer=issuer_key(c), exposure=risk,
                currency=c.price_currency, financial=c.financial_currency, quote=h.current_price,
                date=str(h.current_price_date), profile=model, version=version(),
                result=work["result_id"], grade=bundle.quality.get("grade"),
                notes=[n["user_text"] for n in bundle.caveats if n.get("user_text")],
                paths={s: compact(v.projection) for s, v in bundle.valuations.items()},
                checks=work["prices"])
    data["model_label"] = bundle.driver_model.get("profile_label") or model
    return dict(data=data, digest=digest(data))


def number(x, label, *, positive=False):
    if type(x) not in (int, float) or not isfinite(x) or x < 0 or (positive and not x):
        raise ValueError(f"{label}须为有限{'正数' if positive else '非负数'}")
    return x


def read_position(item, hurdle):
    leg = item["leg"]
    d = leg["data"]
    if digest(d) != leg["digest"] or d["version"] != version():
        raise ValueError("快照已修改或模型版本已变化，请重新计算该标的")
    date.fromisoformat(d["date"])
    fx, convert = (fixed_rate(d[k], "CNY") for k in ("currency", "financial"))
    if not fx or not convert:
        raise ValueError("缺固定汇率")
    price = number(d["quote"], "报价", positive=True) * fx
    if ("shares" in item) == ("amount" in item):
        raise ValueError("持股数和人民币市值须二选一")
    amount = (number(item["shares"], "股数") * price if "shares" in item
              else number(item["amount"], "人民币市值"))
    group = item.get("group", d["exposure"])
    if not isinstance(group, str) or not group.strip():
        raise ValueError("请填写共同风险来源")
    p, values = {}, {}
    for s in SCENARIOS:
        args = dict(d["paths"][s])
        for field in ("years", "cash_flow_tail"):
            args[field] = [ProjectionYear(**y) for y in args[field]]
        path = p[s] = Projection(**args)
        if not d["checks"][s] or path.scenario != s:
            raise ValueError("缺原始对照价或情景冲突")
        for r, expected in d["checks"][s].items():
            value = price_for_hurdle(path, float(r))
            if value is None or not isclose(value * convert, expected * fx):
                raise ValueError("与单股估值或固定汇率不一致")
        value = price_for_hurdle(path, hurdle)
        if value is None:
            raise ValueError(f"{LABELS[s]}情景在 {hurdle:g} 折现率下不适用")
        values[s] = value * convert
    row = {k: v for k, v in d.items() if k not in ("paths", "checks")}
    row.update(group=group.strip(), price=price, fx=fx, amount=amount,
               basis=p["base"].cash_flow_basis, values=values)
    return row, p, convert / price


def capped(rows, limits, objective):
    """Exact linear allocation for nested caps: listing ⊂ issuer ⊂ one exposure.
    An exchange from a lower-ranked funded name to a higher-ranked one is always
    feasible until a containing cap fills. Ties prefer existing weight then code.
    """
    if objective not in SCENARIOS or not isinstance(limits, dict) or not limits:
        raise ValueError("优化须选择一个情景，并明确设置至少一个权重约束")
    if set(limits) - {"issuer", "group"}:
        raise ValueError("只支持发行人和风险组上限")
    for key, cap in limits.items():
        if number(cap, key, positive=True) > 1:
            raise ValueError("上限不得超过 100%")
    available = {k: defaultdict(lambda cap=v: cap) for k, v in limits.items()}
    left = 1.0
    for r in sorted(rows, key=lambda r: (-r["values"][objective] / r["price"], -r["weight"], r["code"])):
        x = min([left] + [pool[r[key]] for key, pool in available.items()])
        left -= x
        for key, pool in available.items():
            pool[r[key]] -= x
        r["target"] = x
    if left > 1e-10:  # Floating-point summation tolerance, never a position haircut.
        raise ValueError(f"约束下还有 {left:.2%} 无法分配，请调整上限或候选范围")


def implied(positions, weights, scenario, hurdle):
    """Solve total marked-to-model value = total cost on a single increasing-rate branch."""
    active = [(paths[scenario], factor*w) for (_, paths, factor), w in zip(positions, weights) if w]
    for path, _ in active:
        coal = path.bridge.get("coal_reserves") or {}
        tails = [(d.get("coal_tail") or {}) for d in (coal.get("deposits") or [coal])]
        if (any(cash_flow_value(path, y) < 0 for y in valuation_years(path))
                or any((mine.get("coal_cash_per_tonne") or 0) < 0
                       for t in tails for mine in t.get("mines", [t]))
                or (path.reserve_tail_cash_flow or 0) < 0
                or path.bridge.get("oil_reserves", {}).get("other_exit_value", 0) < 0
                or coal.get("noncoal_tail_value", 0) < 0
                or (coal.get("noncoal_tail_mode") == "continue" and coal["rows"][-1]["noncoal_cash"] < 0)):
            return None, "含负现金流，无法保证只有一个解"
    def gap(r):
        parts = []
        for path, factor in active:
            value = price_for_hurdle(path, r)
            if value is None:
                return None
            parts.append(value * factor)
        return fsum(parts) - 1
    lo, hi = 0., max(1., hurdle)
    # Search non-negative rates only. Start just above the largest model singularity.
    if gap(lo) is None:
        bad, good = lo, hurdle
        for _ in range(BISECTIONS):
            mid = (bad + good) / 2
            if gap(mid) is None:
                bad = mid
            else:
                good = mid
        lo = good
    a, b = gap(lo), gap(hi)
    if a is None or b is None or a < 0 or b > 0 or a <= b:
        return None, f"在共同适用区间 {lo:.2%} 至 {hi:.2%} 无唯一解"
    for _ in range(BISECTIONS):
        mid = (lo + hi) / 2
        g = gap(mid)
        if g is None:
            return None, "折现率超出共同适用范围"
        if g > 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2, None


def measure(positions, field, budget, hurdle):
    rows = [pos[0] for pos in positions]
    weights = [r[field] for r in rows]
    grouped = {}
    for key in ("issuer", "group", "currency"):
        totals = defaultdict(float)
        for row, w in zip(rows, weights):
            totals[row[key]] += w
        grouped[key] = dict(sorted(totals.items(), key=lambda v: -v[1]))
    largest = list(grouped["issuer"].values())
    cases = {}
    for s in SCENARIOS:
        value = budget * fsum(w*r["values"][s]/r["price"] for r, w in zip(rows, weights))
        rate, reason = implied(positions, weights, s, hurdle)
        cases[s] = dict(value=value, gap=value / budget - 1, implied=rate, reason=reason)
    return dict(exposure=grouped, top1=largest[0], top5=fsum(largest[:5]),
                hhi=fsum(w*w for w in largest), cases=cases)


def compare(request):
    """Reallocate invested capital only. No prices, returns or weights are silently filled."""
    if not isinstance(request, dict) or set(request) - {"hurdle", "positions", "limits", "optimize", "action"}:
        raise ValueError("组合输入含不支持的字段")
    hurdle = number(request["hurdle"], "折现率", positive=True)
    items = request["positions"]
    if not isinstance(items, list) or not items:
        raise ValueError("请先加入已计算的标的")
    positions, seen, groups = [], set(), {}
    for i, item in enumerate(items, 1):
        try:
            if not isinstance(item, dict) or set(item) - {"leg", "amount", "shares", "target", "group"}:
                raise ValueError("持仓含不支持的字段")
            pos = read_position(item, hurdle)
        except (KeyError, TypeError, ValueError, AttributeError, ArithmeticError) as exc:
            raise ValueError(f"持仓 {i} 输入不可用：{exc}") from exc
        row = pos[0]
        if row["code"] in seen:
            raise ValueError(f"证券重复：{row['code']}，请合并数量")
        if groups.setdefault(row["issuer"], row["group"]) != row["group"]:
            raise ValueError("同一发行人的不同上市地须使用相同风险组")
        seen.add(row["code"])
        positions.append(pos)
    rows = [p[0] for p in positions]
    budget = number(fsum(r["amount"] for r in rows), "持仓总市值", positive=True)
    for r in rows:
        r["weight"] = r["amount"] / budget
    dates = {r["date"] for r in rows}
    note = f"报价日 {min(dates)}。" if len(dates) == 1 else (
        f"混合报价日 {min(dates)} 至 {max(dates)}，只作跨快照试算，不能视作同日持仓。")
    proxy = [r["code"] for r in rows if r["profile"] == "statement"]
    if proxy:
        note += "财务代理 " + "、".join(proxy) + "，保留原模型限制，调权不代表经营预测已得到验证。"
    result = dict(positions=rows, budget=budget, hurdle=hurdle, policy=note + POLICY,
                  current=measure(positions, "weight", budget, hurdle), request_id=digest(request))
    manual = any("target" in item for item in items)
    if "optimize" in request:
        if manual:
            raise ValueError("手调权重和约束优化请选择一种")
        objective = request["optimize"]
        capped(rows, request.get("limits"), objective)
        result.update(limits=request["limits"], objective=objective)
    elif "limits" in request:
        raise ValueError("约束仅用于优化，须明确选择目标情景")
    elif manual:
        for r, item in zip(rows, items):
            r["target"] = number(item.get("target"), "每项目标权重")
        if not isclose(fsum(r["target"] for r in rows), 1., abs_tol=1e-10, rel_tol=0):
            raise ValueError("目标权重合计须为 100%，不会自动调平")
    if "target" in rows[0]:
        result["proposed"] = measure(positions, "target", budget, hurdle)
        for r in rows:
            r["delta"] = r["target"] * budget - r["amount"]
        result["turnover"] = fsum(abs(r["delta"]) for r in rows) / (2 * budget)
    return result


def report(result):
    lines = ["# 组合估值", "", result["policy"], "",
             f"持仓市值 ¥{result['budget']:,.2f} · 折现率 {result['hurdle']:.2%}", ""]
    if "objective" in result:
        limits = "，".join(f"{'单发行人' if k=='issuer' else '单风险组'}上限 {v:.2%}"
                          for k, v in result["limits"].items())
        lines += [f"最大化{LABELS[result['objective']]}情景现值，{limits}。", ""]
    if "turnover" in result:
        lines += [f"单边换手 {result['turnover']:.2%}", ""]
    for key, title in (("current", "当前"), ("proposed", "调权后")):
        if key not in result:
            continue
        part = result[key]
        lines += [f"## {title} · 最大发行人 {part['top1']:.2%} · 前五 {part['top5']:.2%}", ""]
        for s, v in part["cases"].items():
            rate = v["reason"] or f"{v['implied']:.2%}"
            lines.append(f"- {LABELS[s]} ¥{v['value']:,.2f}（{v['gap']:+.2%}），隐含折现率 {rate}")
        for k, label in (("group", "共同风险"), ("currency", "报价币种"), ("issuer", "发行人")):
            lines += ["", label + " " + "、".join(f"{g} {w:.2%}" for g, w in part["exposure"][k].items() if w), ""]
    for r in result["positions"]:
        lines += [f"### {r['name']} {r['code']} · {r['group']} · {r['weight']:.2%}",
                  f"{r['date']} {r['currency']} {r['quote']:g} × 汇率 {r['fx']:g}，{r['profile']} / {r['basis']}", ""]
        if "target" in r:
            lines.append(f"调至 {r['target']:.2%}，市值变化 ¥{r['delta']:+,.2f}")
        lines.extend("- " + n for n in r["notes"])
        lines.append("")
    return "\n".join(lines)
