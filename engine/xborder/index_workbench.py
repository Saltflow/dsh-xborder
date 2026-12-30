"""Domestic index ETF workbench. Only qualified, paired observations enter replay."""
from math import isfinite

from .config import Settings
from .index_math import discount
from .fund_coverage import annual_ok
from .model_versions import fingerprint
from .providers.etf import EtfProvider, MIN_HISTORY_YEARS
from .workbench import digest

LABELS = dict(low="悲观", base="基准", high="乐观")
# Rolling three-year windows smooth one-year noise and leave four windows
# in seven observations. This is an editable starting estimate, not a bound.
WINDOW = 3
FIELDS = dict(eps_growth="盈利年增速", roe="期初净资产回报率", payout="盈利派息率",
              pe="退出 PE", pb="退出 PB", terminal_growth="永续分红增速")
METHODS = {
    "index_pe": ("盈利增长 · 退出 PE", "eps_growth", "pe", "期末售价 = 末年盈利 × 退出 PE"),
    "index_pb": ("净资产滚存 · 退出 PB", "roe", "pb", "期末售价 = 末年末净资产 × 退出 PB"),
    "index_ddm": ("永续分红 · 原模型", "eps_growth", "terminal_growth",
                  "末年剩余价值 = 末年分红 × (1 + 永续增速) ÷ (折现率 − 永续增速)，不再计卖出价"),
}


def spec(key):
    name, driver, terminal, formula = METHODS[key]
    return dict(id=key, name=name, required="七年指数历史、同期基金价格与指数估值、指数股息率",
                parameters=[dict(key=k, label=FIELDS[k], unit="倍" if k in ("pe", "pb") else "%",
                                 path=k != terminal) for k in (driver, "payout", terminal)],
                formulas=["起点每份盈利和净资产分别为配对价除以 PE 和 PB。",
                          "本年盈利 = 期初净资产 × ROE" if driver == "roe" else "本年盈利 = 上年盈利 × (1 + 增速)",
                          "分红 = 盈利 × 派息率，期末净资产 = 期初净资产 + 盈利 − 分红", formula,
                          "今日价值 = 各年分红现值之和 + 期末剩余价值现值。均按年末折现。"])


def assumptions(m, key):
    rows = m["annual"]
    bands = {k: EtfProvider._band([r[k] for r in rows]) for k in ("pe", "pb", "roe")}
    eps = [r["eps"] for r in rows]
    rates = [(b / a)**(1 / WINDOW) - 1 for a, b in zip(eps, eps[WINDOW:])]
    growth = dict(low=min(rates), base=(eps[-1] / eps[0])**(1 / (len(eps)-1)) - 1, high=max(rates))
    origins = dict(payout="当期指数股息率 × 同期 PE 的派息代理，沿用数据源精度。无七年派息序列。",
                   eps_growth=f"指数盈利按年均点位 ÷ 年均 PE 估算。基准用首尾六年复合增速，两侧取滚动{WINDOW}年复合增速的最低、最高值。",
                   roe="历史 PB ÷ PE 近似下一年期初 ROE。")
    for k in ("pe", "pb", "roe"):
        origins[k] = origins.get(k, "") + "七个年度，低高取两端各两年均值，基准取中位数。"
    if key == "index_ddm":
        origins.update(eps_growth="原模型沿用历史单年盈利增速分档与 ROE × 留存率的较低值。可改用 PE 法的增速作同路径比较。",
                       terminal_growth="沿用原模型长期分红增速假设，可调整，须低于每个折现率。")
    params = {}
    for sc, band in zip(LABELS, ("low", "mid", "high")):
        if key == "index_pb":
            p = dict(roe=bands["roe"][band], pb=bands["pb"][band])
        elif key == "index_pe":
            p = dict(eps_growth=growth[sc], pe=bands["pe"][band])
        else:
            p = {k: m["comparison"][sc][k] for k in ("eps_growth", "terminal_growth")}
        params[sc] = dict(p, payout=m["payout"])
    return params, {k: origins[k] for k in params["base"]}


def numeric(v):
    return type(v) in (int, float) and isfinite(v)


def roll(key, params, start, n, hurdles):
    """One yearly ledger and exactly one residual, regardless of exit method."""
    fields = spec(key)["parameters"]
    if not isinstance(params, dict) or set(params) != {f["key"] for f in fields}:
        raise ValueError("假设与所选指数模型不匹配")
    path = {}
    for f in fields:
        k = f["key"]
        v = params[k]
        vs = v if isinstance(v, list) and f["path"] else [v] * n
        if len(vs) != n or not all(map(numeric, vs)):
            raise ValueError(f"{f['label']} 需要有效数值" + (f"或完整 {n} 年路径" if f["path"] else ""))
        if k in ("pe", "pb", "roe") and min(vs) <= 0:
            raise ValueError(f"{f['label']} 须为正，本模型仅支持正盈利和正倍数")
        if k == "payout" and not all(0 <= x <= 1 for x in vs):
            raise ValueError("盈利派息率须在 0–100%，超额分配需另建资金来源")
        if k in ("eps_growth", "terminal_growth") and min(vs) <= -1:
            raise ValueError("增速须大于 -100%")
        path[k] = vs
    eps, book = start["eps"], start["book"]
    years = []
    for i in range(n):
        opening, prior = book, eps
        eps = opening * path["roe"][i] if "roe" in path else prior * (1 + path["eps_growth"][i])
        payout = path["payout"][i]
        cash = eps * payout
        book = opening + eps - cash
        years.append(dict(year=f"第{i+1}年", opening=opening, eps=eps, growth=eps/prior-1,
                          roe=eps/opening, payout=payout, cash_per_share=cash, book=book))
    values = {}
    flows = [y["cash_per_share"] for y in years]
    sale = eps * params["pe"] if "pe" in params else book * params["pb"] if "pb" in params else None
    for r in hurdles:
        v = discount(flows, r, sale=sale, perpetual=params.get("terminal_growth"))
        v.update(pe=v["residual"]/eps, pb=v["residual"]/book, end_roe=eps/book)
        values[str(int(r)) if float(r).is_integer() else str(r)] = v
    return dict(years=years, discounts=values)


def eligible(raw):
    t = raw["target"]
    m = raw.get("etf_metrics") or {}
    return (raw.get("valuation_basis") == "etf_index" and not m.get("series")
            and t["company"].endswith((".SS", ".SZ")) and t["price_currency"] == "CNY"
            and raw["quality"]["grade"] == "B" and raw["quality"]["evidence"]["mapping_verified"])


def launch(raw):
    # Freeze only inputs after the standard benchmark, date and history checks.
    data = {k: raw[k] for k in ("target", "quality", "generated_at", "hurdles", "forecast_years",
                               "cache_manifest", "currency_basis", "caveats", "engine_version")}
    m = raw["etf_metrics"]
    data["index"] = {k: m[k] for k in ("fund_code", "index_code", "index_name", "pe", "pb", "payout",
                                      "dividend_yield", "annual", "as_of", "yield_retrieved", "source")}
    data["index"].update(anchor=(m.get("paired_close") or {}).get("price", raw["target"]["current_price"]),
                         comparison=m["scenarios"])
    return calculate(dict(snapshot=dict(data=data, id=digest(data)), model_id="index_pe",
                          model_version=fingerprint("index"), parameters=assumptions(data["index"], "index_pe")[0],
                          hurdles=data["hurdles"]["grid"]))


def calculate(request):
    snap, key = request["snapshot"], request["model_id"]
    data = snap["data"]
    if (snap["id"] != digest(data) or key not in METHODS or request["model_version"] != fingerprint("index")
            or not eligible(dict(data, valuation_basis="etf_index", etf_metrics=data["index"]))):
        raise ValueError("指数资料或模型版本不一致，请重新研究")
    m, t, q = data["index"], data["target"], data["quality"]["evidence"]
    if (t["company"].split(".")[0] != m["fund_code"] or q["index_code"] != m["index_code"]
            or len(m["annual"]) != MIN_HISTORY_YEARS or not all(map(annual_ok, m["annual"]))):
        raise ValueError("基金、跟踪指数或年度资料不匹配")
    n, roles, rates = data["forecast_years"], data["hurdles"], request["hurdles"]
    if not isinstance(rates, list) or not rates or not all(map(numeric, rates)) or len(set(rates)) != len(rates):
        raise ValueError("折现率须为不重复的有限数值")
    hurdles = Settings(offline=True, hurdle_grid=tuple(rates), buy_hurdle=roles["buy"],
                       sell_hurdle=roles["sell"], sensitivity_hurdle=roles["sensitivity"]).hurdles
    defaults, origins = assumptions(m, key)
    action = request.get("action")
    if action not in (None, "defaults") or any(request.get(k) for k in ("project_inputs", "investor_tax", "roic_inputs")):
        raise ValueError("指数模型不支持此附加计算")
    params = defaults if action else request.get("parameters")
    if not isinstance(params, dict) or set(params) != set(LABELS):
        raise ValueError("请输入完整的三个情景")
    recipe = dict(snapshot=snap, model_id=key, model_version=request["model_version"], parameters=params, hurdles=rates)
    start = dict(eps=m["anchor"]/m["pe"], book=m["anchor"]/m["pb"])
    wb = dict(recipe=recipe, result_id=digest(recipe), model=spec(key), catalog={k: spec(k) for k in METHODS},
              defaults=defaults, origins=origins, index_start=start, hurdle=roles["buy"])
    if action == "defaults":
        return wb
    traces = {s: roll(key, params[s], start, n, hurdles["grid"]) for s in LABELS}
    prices = {s: {r: v["price"] for r, v in tr["discounts"].items()} for s, tr in traces.items()}
    wb.update(prices=prices, traces=traces)
    current = t["current_price"]
    valuations = {s: dict(label=label, current_price=current, price_currency="CNY", assumptions=params[s],
                          hurdle_prices=prices[s], hurdle_prices_quote=prices[s], hurdle_prices_cny=prices[s],
                          buy_price_quote=prices[s][str(roles["buy"])], sell_price_quote=prices[s][str(roles["sell"])],
                          sensitivity_price_quote=prices[s][str(roles["sensitivity"])], terminal_mode=key,
                          cash_flow_basis="dps") for s, label in LABELS.items()}
    return dict({k: v for k, v in data.items() if k != "index"}, schema_version=2, instrument_type="etf",
                valuation_basis="etf_index", model_id=key, etf_metrics={k:v for k,v in m.items() if k != "comparison"},
                current_price_cny=current, valuations=valuations, workbench=wb, hurdles=hurdles,
                assumptions=dict(sector="fund", **params), charts=dict(valuation_basis="etf_index", model_id=key, traces=traces))


def markdown(raw):
    from .fund_coverage import coverage_text
    w, t, m = raw["workbench"], raw["target"], raw["etf_metrics"]
    recipe, model, start = w["recipe"], w["model"], w["index_start"]
    lines = [f"# {t['name']}（{t['company']}） · {model['name']}",
             f"模型 {recipe['model_version']} · 资料 {recipe['snapshot']['id'][:12]}",
             f"{t['current_price_date']} 现价 {t['current_price']:.4f} 元/份。{m['as_of']} 配对价 {m['anchor']:.4f}，"
             f"PE {m['pe']}，PB {m['pb']}，起点盈利 {start['eps']:.6f}，净资产 {start['book']:.6f}。",
             f"指数股息率 {m['dividend_yield']:.2%}。分红按成分股分配估计，未计费用、税收与跟踪误差，不代表基金实派。"
             "未取得完整自由现金流序列。", *model["formulas"], *w["origins"].values(), coverage_text(raw["quality"])]
    for s, label in LABELS.items():
        trace = w["traces"][s]
        lines.append(f"## {label}")
        for f in model["parameters"]:
            k = f["key"]
            v = recipe["parameters"][s][k]
            kind = "默认" if v == w["defaults"][s][k] else "手工"
            text = "、".join(f"{x:.4%}" if f["unit"] == "%" else f"{x:.4f} 倍"
                            for x in (v if isinstance(v, list) else [v]))
            lines.append(f"{f['label']}（{kind}） {text}")
        lines.append("|折现率|分红现值|期末价值|期末价值现值|今日价值（元/份）|\n|---|---|---|---|---|\n" +
                     "\n".join(f"|{float(r):.4%}|{v['dividends']:.6f}|{v['residual']:.6f}|{v['terminal_pv']:.6f}|{v['price']:.6f}|"
                               for r, v in trace["discounts"].items()))
        lines.append("|期间|期初净资产|盈利|期初 ROE|派息率|分红|期末净资产|\n|---|---|---|---|---|---|---|\n" +
                     "\n".join(f"|{y['year']}|{y['opening']:.6f}|{y['eps']:.6f}|{y['roe']:.3%}|{y['payout']:.3%}|"
                               f"{y['cash_per_share']:.6f}|{y['book']:.6f}|" for y in trace["years"]))
    return "\n\n".join(lines) + "\n"
