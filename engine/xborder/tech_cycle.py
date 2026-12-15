"""Technology cash proxy with labelled policy defaults, never ticker parameters."""
from math import isfinite
from datetime import date
from statistics import median

from .cashflow import anniversary_period
from .models import Projection, ProjectionYear
from .tech_research import HORIZON, sector_policy, reverse_dcf

TECH_TERMS = ("电子", "半导体", "集成电路", "通信设备", "通信传输设备",
              "光学元件", "光模块", "光器件", "软件", "计算机设备", "算力")
KEYS = ("g1", "g2", "gN", "marginN", "cash_adjustment", "capex_ratio",
        "perpetual_growth", "available_cash", "funding_limit", "issue_price")
REVIEWS = ("low_base", "acquisition", "ai_cycle", "cash_scope", "anchor_bridge", "steady_state")
POLICY = dict(perpetual_growth=.02, g2_weight=.5, available_cash=0., funding_limit=0.)
CALIBRATION_POLICY = dict(fabless_capex_cap=.05, outlier_multiple=3., outlier_floor=.01,
                          review_low=.2, review_high=3., scenario_low_factor=.75,
                          scenario_high_factor=1.25, scenario_min_gap=.05)
POLICY_NOTE = "研究假设（默认），非公司指引"


def scenario_growth(cagr, yoy, policy):
    low = min(*yoy, cagr)
    if low == cagr:
        low = policy["scenario_low_factor"] * cagr
    low = min(low, cagr - policy["scenario_min_gap"])
    high = max(*yoy, policy["scenario_high_factor"] * cagr)
    if high <= cagr:  # Zero/negative CAGR must also have distinct scenarios.
        high = cagr + policy["scenario_min_gap"]
    return dict(low=low, base=cagr, high=high)


def funding_amount(value, currency):
    scale, unit = (1e8, "亿") if abs(value) >= 1e8 else (1e4, "万")
    return f"约 {value / scale:.1f} {unit}{'元' if currency == 'CNY' else currency}"


def applies(company, panel):
    return panel.get("profile") == "generic" and any(t in company.subsector for t in TECH_TERMS)


def defaults(history, calibration=None, lookback=3):
    policy_overrides = calibration or {}
    calibration = {**CALIBRATION_POLICY, **(calibration or {})}
    if set(calibration) != set(CALIBRATION_POLICY) or any(isinstance(v,bool) or not isinstance(v,(int,float)) or not isfinite(v) for v in calibration.values()):
        raise ValueError("校准政策键或数值无效")
    if calibration["fabless_capex_cap"] < 0 or calibration["outlier_multiple"] <= 0 or calibration["outlier_floor"] <= 0 or not 0 <= calibration["review_low"] < calibration["review_high"]:
        raise ValueError("校准政策范围无效")
    if not 0 < calibration["scenario_low_factor"] < 1 or calibration["scenario_high_factor"] <= 1 or calibration["scenario_min_gap"] < .05:
        raise ValueError("情景政策须保证低档系数在0与1之间、高档系数大于1，低/基准间距至少5pp")
    if lookback not in (2,3):
        raise ValueError('仅允许三年或显式两年校准窗口')
    years = sorted(history.years, key=lambda y: y.year)[-lookback:]
    if len(years) != lookback or len({y.year for y in years}) != lookback or years[-1].year-years[0].year != lookback-1:
        raise ValueError(f"默认端点需要最近{lookback}个连续完整财年")
    for y in years:
        if y.period_end > history.current_price_date:
            raise ValueError("默认端点包含尚未完成的财年")
        if y.filing_date and y.filing_date > history.current_price_date:
            raise ValueError("默认端点财务披露晚于报价日")
        for key in ("revenue", "net_income", "cfo", "capex"):
            v = getattr(y, key)
            if v is None or not isfinite(v) or (key == "revenue" and v <= 0):
                raise ValueError(f"FY{y.year} 缺/无效 {key}；不跳过缺列或以零补齐")
    periods = [y.year for y in years]
    def item(value, origin, source, **extra):
        return dict(value=value, origin=origin, source=source, **extra)
    def ratio(key):
        samples = [dict(year=y.year, numerator=getattr(y,key), revenue=y.revenue,
                        ratio=getattr(y,key)/y.revenue, source=y.sources.get(key, "structured annual statements")) for y in years]
        return item(median(s["ratio"] for s in samples), "data", f"FY{periods} {key}/收入中位数",
                    samples=samples, basis="user_assumption")
    margin, cfo, capex = ratio("net_income"), ratio("cfo"), ratio("capex")
    normal = sector_policy(history.company)
    from .tech_business import classify
    operating = history.company.identity_metadata.get("operating_model") or classify({})
    capex["historical_median"] = capex["value"]
    capex["mode"] = operating["mode"]
    capex["note"] = operating["capex_split"] if operating["mode"] == "manufacturing" else operating["basis"]
    if operating["mode"] == "fabless":
        capex.update(value=min(capex["value"],calibration["fabless_capex_cap"]), origin="user" if "fabless_capex_cap" in policy_overrides else "default",
                     note="设计公司资本投入以研发为主，已含在利润率；该表述为研究政策，未验证全部研发费用化。")
        capex["source"] += f"；fabless政策上限 {calibration['fabless_capex_cap']:.2%}；" + capex["note"]
    else:
        capex["source"] += "；" + capex["note"]
    four = sorted(history.years,key=lambda y:y.year)[-4:]
    if len(four)!=4 or [y.year for y in four] != list(range(years[-1].year-3,years[-1].year+1)) or any(
            y.revenue is None or not isfinite(y.revenue) or y.revenue <= 0 or
            (y.filing_date and y.filing_date > history.current_price_date) for y in four):
        raise ValueError("三年收入CAGR需要四期连续、正收入且已披露年度资料")
    cagr = (four[-1].revenue/four[0].revenue)**(1/3)-1
    growth_years=four[-3:]
    yoy = [growth_years[i].revenue/growth_years[i-1].revenue-1 for i in (1,2)]
    annual = [dict(year=four[i].year, growth=four[i].revenue/four[i-1].revenue-1) for i in (1,2,3)]
    center = median(r["growth"] for r in annual)
    for r in annual:
        r["deviation_multiple"] = abs(r["growth"]-center)/max(abs(center),calibration["outlier_floor"])
        r["outlier"] = r["deviation_multiple"] > calibration["outlier_multiple"]
    results = {}
    for s,g1 in scenario_growth(cagr, yoy, calibration).items():
        raw = {k: item(v, "default", POLICY_NOTE, basis="user_assumption")
               for k,v in POLICY.items() if k != "g2_weight"}
        origin = "data" if s == "base" else "user" if any(k.startswith("scenario_") for k in policy_overrides) else "default"
        raw.update(g1=item(g1,origin,f"基准取三年CAGR；候选FY{growth_years[1].year}同比={yoy[0]:.4%}、FY{growth_years[2].year}同比={yoy[1]:.4%}、三年CAGR={cagr:.4%}；"
                           f"低档取候选最小值，等于CAGR时改取{calibration['scenario_low_factor']:g}×CAGR，且至少低于基准{calibration['scenario_min_gap']*100:g}pp；"
                           f"高档取max(两个同比,{calibration['scenario_high_factor']:g}×CAGR)，若不高于基准则取基准+{calibration['scenario_min_gap']*100:g}pp；{POLICY_NOTE}",
                           annual_growth=annual, three_year_cagr=cagr, candidates=[*yoy,cagr]),
                   gN=normal, marginN=margin, cfo_ratio=cfo, capex_ratio=capex,
                   cash_adjustment=item(0.,"default","直接使用CFO率，现金调节率不参与本路径"),
                   issue_price=item(history.current_price_fin,"data","当前财报币报价；默认融资额度为零"),
                   debt_cash=item([0.]*(HORIZON+1),"default",POLICY_NOTE+"；假设债务滚续净现金为零，未核实偿债表"))
        raw["g2"] = item((1-POLICY["g2_weight"])*g1+POLICY["g2_weight"]*normal["value"],
                         "default",POLICY_NOTE+"；g2为g1与gN的中点")
        raw["g1"]["samples"] = [dict(year=y.year, revenue=y.revenue,
                                        source=y.sources.get("revenue", "structured annual statements")) for y in four]
        raw.update(operating_model=operating, calibration_policy=calibration)
        raw["calibration_policy_origin"] = {k: "user" if k in policy_overrides else "default" for k in calibration}
        raw.update(known_on=history.current_price_date.isoformat(), anchor_period=years[-1].period_end.isoformat())
        raw.update({k: POLICY_NOTE for k in REVIEWS})
        raw.update(low_base="低基数未剔除；完整年度增长仅作为前两期研究锚，见极端护栏",
                   acquisition="未作并购有机增长调整；仍是报表口径代理",
                   ai_cycle="未预测AI周期；g2过渡、3至10期衰减至子行业政策gN",
                   cash_scope="合并CFO/总capex作为股东现金代理，未完成少数股东/债务调节；非已核实归母现金",
                   anchor_bridge="完整年度共同锚至报价日不作增长回填，滞后基期条件模拟",
                   steady_state=f"{lookback}年中位数是用户授权研究代理，不代表已证实正常期；永续增长独立取政策值")
        results[s] = raw
    return results


def endpoints(g1, g2, gN):
    values = [g1, g2, *[(1 - (t-2)/(HORIZON-2))*g2 + (t-2)/(HORIZON-2)*gN for t in range(3, HORIZON+1)]]
    if any(not isfinite(v) or v <= -1 for v in values):
        raise ValueError("科技增长节点须有限且大于-100%")
    return values


def parameters(raw, quote):
    values = {}
    for key in KEYS:
        item = raw.get(key) or {}
        if not isinstance(item, dict) or not item.get("source"):
            raise ValueError(f"缺 {key} 数值与来源依据")
        if key in ("gN", "marginN") and item.get("basis") not in ("company_normal", "peer_normal", "user_assumption"):
            raise ValueError(f"{key} 缺正常期/同组同行/用户假设依据")
        value = item.get("value")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
            raise ValueError(f"{key} 须为有限数值")
        values[key] = value
    for key in REVIEWS:
        if not isinstance(raw.get(key), str) or not raw[key].strip():
            raise ValueError(f"缺可持续性/现金口径核查：{key}")
    if date.fromisoformat(raw["known_on"]) > quote:
        raise ValueError("科技参数证据晚于报价日")
    if any(values[k] < 0 for k in ("capex_ratio", "available_cash", "funding_limit")) or values["issue_price"] <= 0:
        raise ValueError("资本支出/可用资金/融资上限不得为负，发行价须为正")
    if values["perpetual_growth"] <= -1:
        raise ValueError("永续增长须大于-100%")
    debt = raw.get("debt_cash") or {}
    flows = debt.get("value")
    if not debt.get("source") or not isinstance(flows, list) or len(flows) != HORIZON+1 or any(
            isinstance(v, bool) or not isinstance(v, (int,float)) or not isfinite(v) for v in flows):
        raise ValueError("缺十一期已证实净借款/偿债现金及来源；无借款亦须明确为零")
    if flows[-1] != 0:
        raise ValueError("稳态不能依靠持续新增借款；第11期债务现金须为零")
    values["debt_cash"] = flows
    if "cfo_ratio" in raw:
        cfo = raw["cfo_ratio"]
        if not cfo.get("source") or not isinstance(cfo.get("value"), (float,int)) or not isfinite(cfo["value"]):
            raise ValueError("cfo_ratio 缺有限值或来源")
        values["cfo_ratio"] = cfo["value"]
    return values


def project(history, scenario, raw):
    p = parameters(raw, history.current_price_date)
    anchor = history.latest
    if raw.get("anchor_period") != anchor.period_end.isoformat():
        raise ValueError("现金桥须明确共同年度锚与至报价日的桥接依据")
    if not anchor.revenue or anchor.revenue <= 0 or anchor.net_income is None or anchor.cfo is None or anchor.capex is None:
        raise ValueError("缺同年度收入、利润、CFO或资本支出")
    shares = history.valuation_shares
    if not shares or shares <= 0:
        raise ValueError("缺通过A02校验的当前估值股数；未使用H股分项或历史推算分母")
    if anchor.equity is None:
        raise ValueError("缺同年度归母权益；不能计算科技模型权益路径")
    growths = endpoints(p["g1"], p["g2"], p["gN"])
    margin0 = anchor.net_income / anchor.revenue
    revenue, equity, cash, raised = anchor.revenue, anchor.equity, p["available_cash"], 0.0
    rows, path = [], []
    for t in range(1, HORIZON+2):
        g = growths[t-1] if t <= HORIZON else p["perpetual_growth"]
        margin = margin0 + min(t/HORIZON, 1)*(p["marginN"] - margin0)
        revenue *= 1 + g
        profit = revenue * margin
        cfo = revenue*p.get("cfo_ratio", margin+p["cash_adjustment"])
        capex = revenue*p["capex_ratio"]
        fcfe = cfo - capex + p["debt_cash"][t-1]  # No ROE deduction.
        opening_cash = cash
        deficit = max(-fcfe-cash, 0)
        if t == HORIZON+1 and (fcfe < 0 or margin <= 0):
            raise ValueError("默认端点下稳态利润率非正或现金消耗持续；需扭亏/现金消耗路径与融资发行价、额度依据")
        if raised + deficit > p["funding_limit"]:
            money = lambda v: funding_amount(v, history.company.financial_currency)
            period = "首年" if t == 1 else f"第{t}年"
            missing = ("且缺少融资发行价和额度依据" if raw["funding_limit"].get("origin") == "default"
                       else "现有融资上限不足，需补充现金消耗路径及融资发行价、额度依据")
            raise ValueError(
                f"{ {'low':'悲观','base':'基准','high':'乐观'}[scenario]}情景：{period}现金缺口（{money(max(-fcfe,0))}）超过可动用资金，{missing}，因此不出价。"
                f"可动用资金（剩余额度）=可用资金（{money(cash)}）+融资上限扣除已用额度后的余额（{money(p['funding_limit']-raised)}）；"
                f"扣除可用资金后的融资缺口为{money(deficit)}。")
        raised += deficit
        shares += deficit / p["issue_price"]
        distribution = max(fcfe, 0)
        cash = max(cash + min(fcfe, 0), 0)
        equity += profit - distribution + deficit
        row = dict(**anniversary_period(history.current_price_date, t), revenue_growth=g,
                   net_margin=margin, revenue=revenue, net_income=profit, cfo=cfo, capex=capex,
                   fcfe=fcfe, distribution=distribution, opening_cash=opening_cash,
                   debt_cash=p["debt_cash"][t-1],
                   closing_cash=cash, equity_raised=deficit, closing_shares=shares)
        if t <= HORIZON:
            path.append(row)
            rows.append(ProjectionYear(row["year"], revenue, profit, profit/shares,
                                       distribution/shares, equity/shares, distribution, shares, equity))
        else:
            terminal = row
    return Projection(scenario, {"low": "悲观", "base": "基准", "high": "乐观"}[scenario], rows, p,
        bridge=dict(annual_path=path, terminal_year=terminal, evidence=raw,
                    anchor_period=anchor.period_end.isoformat()),
        warnings=["科技财务代理：完整年度共同锚；首期推进一次，年末融资/分配；并非分红承诺。",
                  "现金调节含归母/合并、营运资金、债务及利息口径假设，见来源；未重复扣利润增量/ROE。"],
        perpetual_growth=p["perpetual_growth"], cash_flow_basis="fcfe", terminal_mode="tech_cycle")


def guard(projection, current):
    from .valuation import price_for_hurdle, perpetual_terminal_value
    price = price_for_hurdle(projection, .07)
    terminal = perpetual_terminal_value(projection, .07)
    share = terminal / 1.07**HORIZON / price if price and price > 0 and terminal is not None else None
    ratio = price / current if price is not None and current and current > 0 else None
    p = projection.assumptions
    message = f"7%终值现值占比：{share:.2%}" if share is not None else "7%终值现值占比不可计算"
    if (ratio is not None and ratio > 5) or (share is not None and share > .85):
        message += "；极端外推，谨慎使用；主导参数：" + "、".join(f"{k}={p[k]:.4g}" for k in KEYS[:7])
    policy = projection.bridge["evidence"].get("calibration_policy", CALIBRATION_POLICY)
    review = ratio is not None and (ratio < policy["review_low"] or ratio > policy["review_high"])
    if review:
        message += f"；需人工复核：g1={p['g1']:.2%}、稳态净利率={p['marginN']:.2%}、capex率={p['capex_ratio']:.2%}、终值占比={share:.2%}"
    return dict(terminal_share=share, price_ratio=ratio, message=message,
                manual_review=review,
                extreme=bool((ratio is not None and ratio > 5) or (share is not None and share > .85)))


def build(history, years, overrides=None, lookback=3):
    model = dict(profile="tech_cycle", profile_label="科技周期财务代理", status="unavailable",
                 scenarios={}, projections={}, warnings=[], reason=None,
                 reverse_dcf=dict(status="unavailable", assumed_g1=None, implied_g1=None, implied_theta=None, delta_pp=None, reason="主路径未成立，无法反向求解"))
    try:
        supplied = history.company.identity_metadata.get("tech_cycle") or {}
        raw = defaults(history, supplied.get("policy"), lookback) if not supplied or any(set(KEYS)-set(supplied.get(s,{})) for s in ("low","base","high")) else {}
        model['calibration_window']=dict(status='short_window' if lookback==2 else 'full_window',
            years=[y.year for y in history.years[-lookback:]],growth_basis='收入CAGR仍使用四个连续年度；不缩短预测路径')
        for s in ("low","base","high"):
            raw.setdefault(s,{})
            for k,v in supplied.get(s,{}).items():
                raw[s][k] = {**v, "origin": "user"} if isinstance(v,dict) else v
            if "g2" not in supplied.get(s,{}) and "g1" in raw[s] and "gN" in raw[s]:
                raw[s]["g2"] = dict(value=(1-POLICY["g2_weight"])*raw[s]["g1"]["value"]+POLICY["g2_weight"]*raw[s]["gN"]["value"],
                                    origin="default", source=POLICY_NOTE+"；g1与gN中点")
        model["inputs"] = raw
        model["reverse_dcf"]["assumed_g1"] = raw["base"]["g1"]["value"]
        model["scenarios"] = {s: dict(label=s, drivers={k:v["value"] for k,v in r.items() if isinstance(v,dict) and "value" in v}, calibration=[r]) for s,r in raw.items()}
        if years != HORIZON or overrides:
            raise ValueError("tech_cycle 使用十年路径；修改参数须通过带来源的 --tech-inputs")
        projections = {s: project(history, s, raw[s]) for s in ("low", "base", "high")}
        model["reverse_dcf"] = reverse_dcf(history, raw["base"], projections["base"])
        guards = {s: guard(p, history.current_price_fin) for s, p in projections.items()}
        for s, p in projections.items():
            p.bridge["extrapolation_guard"] = guards[s]
            p.warnings.append(guards[s]["message"])
        model.update(status="ok", reason=None, projections=projections,
                     scenarios={s: dict(label=p.label, drivers=p.assumptions, calibration=[raw[s]]) for s,p in projections.items()},
                     warnings=[f"{s}：{g['message']}" for s,g in guards.items()])
    except (ValueError, KeyError, TypeError) as error:
        model["reason"] = str(error)
        model["reverse_dcf"]["reason"] = "主路径不可用：" + str(error)
    from .tech_output import apply_growth_guard, outputs
    apply_growth_guard(model)
    model.update(outputs(history, model))
    return model


def report(model):
    lines = ["### 科技周期财务代理", model.get("reason") or "年度现金桥与终值见下表。"]
    reverse=model.get("reverse_dcf", {})
    implied = model.get("tech_implied_growth", {})
    lines.extend([implied.get("conclusion", ""), implied.get("judgment", "")])
    if reverse.get("fixed"):
        lines.append(f"现价隐含的首期增速θ（g2联动）：g1=θ、g2=(θ+gN)/2，沿同一十年衰减路径至gN；按7%折现；固定{reverse['fixed']}；合理区间[-20%,150%]，不是十年恒定增速。")
    for s, raw in model.get("inputs", {}).items():
        lines += [f"\n**{s} 参数来源**", "", "|参数|值|来源类别|依据|", "|---|---|---|---|"]
        for k,v in raw.items():
            if isinstance(v,dict) and "value" in v:
                lines.append(f"|{k}|{v['value']}|{v.get('origin','user')}|{v.get('source','')}|")
        lines.extend(f"- {k}：{raw[k]}" for k in REVIEWS if k in raw)
        mode=raw.get("operating_model",{})
        lines.append(f"- 经营模式：{mode.get('mode','unknown')}；{mode.get('basis','未识别')}；证据：{mode.get('evidence',[])}")
        for r in raw.get("g1",{}).get("annual_growth",[]):
            lines.append(f"- FY{r['year']}同比 {r['growth']:.2%}，偏离中位数 {r['deviation_multiple']:.2f} 倍；异常年={r['outlier']}")
    for s, p in model.get("projections", {}).items():
        lines += [f"\n**{s}**：{p.bridge['extrapolation_guard']['message']}",
                  "|期|增长|净利率|CFO|capex|融资|分配|", "|---|---:|---:|---:|---:|---:|---:|"]
        for r in [*p.bridge["annual_path"], p.bridge["terminal_year"]]:
            lines.append(f"|{r['year']}|{r['revenue_growth']:.2%}|{r['net_margin']:.2%}|{r['cfo']:.2f}|{r['capex']:.2f}|{r['equity_raised']:.2f}|{r['distribution']:.2f}|")
        lines.append("参数及核查依据：" + str(p.bridge["evidence"]))
    return "\n".join(lines)
