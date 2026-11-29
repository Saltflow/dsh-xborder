"""Technology research policies and read-only reverse DCF."""
from copy import deepcopy
from math import isfinite

HORIZON = 10
SECTOR_POLICY = {
    "PCB": (.06, ("pcb", "印制电路", "印制线路", "印刷电路", "电子电路"), "互连复杂度与长期名义扩张，保留制造周期风险"),
    "光模块": (.07, ("光模块", "光器件", "光通信", "光互连"), "数据传输需求与代际升级，保留价格竞争和资本周期风险"),
    "存储": (.05, ("存储器", "dram", "flash", "存储芯片"), "位元需求与价格周期并存，采用较低正常化端点"),
    "国产算力": (.08, ("处理器", "gpu", "人工智能芯片", "智能芯片"), "算力需求与国产替代的研究情景，保留商业化与竞争风险"),
    "其他电子": (.05, (), "缺明确子类时的长期名义增长研究代理"),
}


def sector_policy(company):
    fields = company.identity_metadata.get("operating_model", {}).get("source_fields", {})
    # Main activity before the corporate profile; table order resolves mixed activity.
    for field in ("MAIN_BUSINESS", "MAINBUSINESS", "ORG_PROFILE"):
        text = str(fields.get(field) or "").casefold()
        hits = [(name, term) for name, (_, terms, _) in SECTOR_POLICY.items() for term in terms if term in text]
        if hits:
            name = hits[0][0]
            break
    else:
        name, field, hits = "其他电子", "subsector", []
    value, _, rationale = SECTOR_POLICY[name]
    return dict(value=value, sector=name, field=field, matches=hits,
                origin="default", basis="user_assumption",
                source=f"研究假设（默认），非公司指引：{name} {value:.0%}；{rationale}；多组命中按政策表顺序选择")


def solve_increasing(value, target, lower=-.999, upper=100.):
    """Bounded bisection, refusing sampled non-monotone or flat curves."""
    xs = [lower+(upper-lower)*i/32 for i in range(33)]
    ys = [value(x) for x in xs]
    result = dict(search_bounds=[lower,upper], implied_g1=None)
    if any(y is None or not isfinite(y) for y in ys):
        return {**result, "status":"unavailable", "reason":"搜索区间内路径不可计算"}
    if max(ys)-min(ys) < 1e-10:
        return {**result, "status":"non_unique" if abs(ys[0]-target)<1e-8 else "no_root",
                "reason":"价格不随g1变化；无唯一解"}
    if any(b<a for a,b in zip(ys,ys[1:])):
        return {**result, "status":"non_monotone", "reason":"非单调路径可能多解，不报告任意单根"}
    if target < ys[0] or target > ys[-1]:
        return {**result, "status":"no_root", "reason":"在披露的g1搜索区间内无解"}
    for _ in range(80):
        mid=(lower+upper)/2
        y=value(mid)
        if y is None or not isfinite(y):
            return {**result, "status":"unavailable", "reason":"求解过程中路径不可计算"}
        if y < target: lower=mid
        else: upper=mid
    root=(lower+upper)/2
    return {**result, "status":"ok", "implied_g1":root, "residual_fin":value(root)-target}


def reverse_dcf(history, raw, projection):
    from .tech_cycle import project
    from .valuation import price_for_hurdle
    assumed=raw["g1"]["value"]
    base=dict(assumed_g1=assumed, implied_g1=None, delta_pp=None, hurdle=.07,
              fixed="g2、gN、利润率、CFO/capex、终值增长、股本；不联动重算g2", status="unavailable")
    path=projection.bridge["annual_path"]
    # With nonnegative unlevered distributions and zero debt flows, price is
    # proportional to (1+g1); this certifies uniqueness rather than trusting a grid.
    if any(r["fcfe"]<0 or r["equity_raised"] or r["debt_cash"] for r in path):
        return {**base,"reason":"现金缺口/融资/债务路径可能非单调，未确认唯一解"}
    current=history.current_price_fin
    if current is None or not isfinite(current) or current <= 0:
        return {**base,"reason":"现价无效"}
    def value(g1):
        candidate=deepcopy(raw)
        candidate["g1"]={**candidate["g1"],"value":g1}
        try:
            return price_for_hurdle(project(history,"base",candidate),.07)
        except (ValueError, OverflowError):
            return None
    result={**base,**solve_increasing(value,current)}
    if result["status"]=="ok":
        delta=100*(result["implied_g1"]-assumed)
        result.update(delta_pp=delta, reason=f"现价需要的首期增长比你的假设{'高' if delta>0 else '低'} {abs(delta):.2f} 个百分点；其余参数固定，仅作对照")
    return result
