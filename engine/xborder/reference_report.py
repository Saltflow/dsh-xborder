"""Research references for reports and xborder.reference/1 only."""
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from math import isclose
import re
from types import SimpleNamespace

from .cache import DataUnavailable
from .fund_coverage import coverage, number, positive
from .providers.brk_cover import equivalent_shares
from .reit_coverage import valid_quote, sourced
from .reit_math import npv
from .reit_metrics import quarterly_flows

POLICY = "参考估值 R15 v1（2026-12-13 研究假设）"
REIT_ROLES = (("low", "低", "sensitivity", "敏感性"), ("base", "中", "buy", "买入"), ("high", "高", "sell", "卖出"))
REIT_NOTE = "三档只改变生命周期分派的折现率。参考门槛，不是买卖建议。"
# Reconciled SEC inputs, USD millions. See docs/brk-b-shareholder-return-20261213.json.
ANNUAL = dict(url="https://www.sec.gov/Archives/edgar/data/1067983/000119312526083899/brka-20251231.htm",
              sha256="7dc1620e5a7652ccc62a8e18b3f59a037eec854a6422b6278d2d9706622d964d",
              retrieved_at="2026-12-13", period="2025-12-31", currency="USD",
              investment_gains_after_tax=30737, adjusted_profit=36231,
              returns=[dict(year=y, dividend=0, repurchase=g, cash_issuance=0, noncash_issuance=j)
                       for y, g, j in [(2023, 9171, 0), (2024, 2918, 1045), (2025, 0, 0)]])
RULES = {
    "BRK-B": ("group_shareholder_return", "USD/股",
              "调整后集团盈利与账面权益，股息加净回购，固定 Class B 等价股本",
              ["母公司现金依赖子公司上划，上划可持续性未证，保险资本留存未核。",
               "回购自主非承诺，可能停止或减少，不等同股息。未验证未来回购资金上限。",
               "用 FY2025 期末权益代理起始账面值，调整后盈利与三年平均回报持平，期末按账面回收。"],
              ["归母盈利、投资损益、权益或三年发行与回购证据缺失或错期", "非美元、报价超过 4 天、最新申报未核或等价股本未核"]),
    "508091": ("lifecycle_distributions", "CNY/份",
               "四季可供分配现金按项目可租面积分摊，逐季折现至各项目到期",
               ["未分类调整保留原桥净额，延续性未证。面积代理现金权重，季末分派率 90%，增长假设 0%。",
                "费用与清算成本未核，按零费用税前比较，成本可能压低价值。",
                "退出/残值为研究假设，期末残值及留存回收均取零，不采用五年出售价格。"],
               ["报价超过 4 天、A08 证据冲突或拒用缓存", "季末距报价超过 135 天，四季桥、分派、项目期限或生命周期现金流不完整"]),
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def source(q, row, period):
    url = row.get("url") or row.get("source_url")
    stamp = row.get("retrieved_at") or row.get("disclosed")
    require(sourced(row) and re.fullmatch("[0-9a-f]{64}", row["sha256"])
            and date.fromisoformat(period) <= date.fromisoformat(stamp[:10]) <= date.fromisoformat(q["as_of"]),
            f"{period} 来源、指纹或日期无效，可能过期或刷新失败")
    item = dict(url=url, sha256=row["sha256"], observed=period, source_date=stamp,
                date_basis="披露" if "retrieved_at" not in row else "抓取")
    if item not in q["sources"]:
        q["sources"].append(item)


def shareholder_return(annual):
    rows = annual["returns"]
    require([r["year"] for r in rows] == [2023, 2024, 2025], "三年回购期间不完整")
    net = []
    for row in rows:
        d, g, i, j = (row[k] for k in ("dividend", "repurchase", "cash_issuance", "noncash_issuance"))
        require(all(number(x) and x >= 0 for x in (d, g, i, j)), "股息、回购或发行金额无效")
        net.append(g - i - j)
    return sum(r["dividend"] for r in rows) / 3, sum(net) / 3


def group(raw, q, rates):
    t, annual = raw["target"], raw["annual"]
    listing = t["identity"]["listing"]
    day = date.fromisoformat(t["current_price_date"])
    require(t["company"] == listing["ticker"] == "BRK-B" and listing["exchange"] == "NYSE"
            and listing["share_class"] == "Class B Shares" and positive(t["current_price"])
            and t["price_currency"] == t["financial_currency"] == listing["quote_currency"] == annual["currency"] == "USD"
            and 0 <= (date.fromisoformat(q["as_of"]) - day).days <= 4, "BRK.B 身份、币种或报价时点不符")
    cover = t["share_basis"]["current"]["evidence"]
    fixed = "fixed_observation" in cover
    shares = equivalent_shares(cover, day, fixed=fixed)
    if fixed:
        require(cover["status"] == "rejected" and shares == cover["fixed_observation"]
                and cover["age_days"] > cover["max_age_days"]
                and t["current_shares"] is t["valuation_shares"] is None,
                "历史分母与当前股数混用")
        note = (f"最新 SEC {cover['form']} 封面 {cover['record_period']} 距报价日 {cover['age_days']} 天，"
                f"超过当前股本 {cover['max_age_days']} 天限制。仅作固定分母假设，按 {shares:,} 股 B 类等价权益"
                "计算三档参考值，未核实后续回购或发行。")
        note += (f" SEC 附注 {cover['ratio']['note']}，A 类 {cover['classes']['A']:,} 股 × "
                 f"{cover['ratio']['conversion_b_per_a']:,} + B 类 {cover['classes']['B']:,} 股。")
        cover = dict(cover, status="fixed_reference", disclosure=note, current_shares=None)
        cover.pop("reason", None)
        q["limitations"].insert(0, note)
    else:
        require(cover["status"] == "ok" and shares == cover["value"] == t["current_shares"]
                == t["valuation_shares"], "当前等价股本冲突")
    # SEC may regenerate the wrapper. Match the filing read by this calculation,
    # while separately publishing the digest of the original HTML.
    document, = [r for r in raw["cache_manifest"] if r["url"] == cover["url"]]
    require(document["sha256"] == cover["cache_sha256"] and not document["stale"]
            and not document["refresh_failed"], "封面回执与本次申报不符")
    source(q, cover, cover["record_period"])
    require(cover["ratio"]["note"] > 0 and cover["disclosure"], "缺少 A02 权利披露")
    source(q, annual, annual["period"])
    fy = t["years"][-1]
    pair = fy["roe_evidence"]
    facts = cover["companyfacts"]
    close = t["identity"].get("us_close")
    quote_url = "https://query1.finance.yahoo.com/v8/finance/chart/BRK-B"
    if close:
        from .providers.us_close import KLINE
        require(close["code"] == "usBRK.B.N" and close["price"] == t["current_price"]
                and close["day"] == day.isoformat() and close["directory"] == cover["url"],
                "B 股收盘日、证券或 SEC 股类证据不一致")
        quote_url = KLINE
        q["limitations"].append(f"上市身份取自 SEC 封面，报价取自腾讯 BRK.B.N 美元收盘 {day}。")
    for url, period in [(facts["source"], annual["period"]), (quote_url, day.isoformat())]:
        receipt, = [s for s in raw["cache_manifest"] if s["url"] == url]
        source(q, receipt, period)
        if url == facts["source"]:
            require(receipt["sha256"] == facts["sha256"] and pair["source"] == url, "SEC 财务来源冲突")
    require(pair["status"] == "paired" and pair["scope"] == "parent" and fy["year"] == 2025
            and annual["period"] == pair["as_of"] == "2025-12-31" and fy["filing_date"] <= day.isoformat()
            and all(pair["selected"][k]["end"] == annual["period"] and pair["selected"][k]["currency"] == "USD"
                    and pair["selected"][k]["value"] == fy[field]
                    for k, field in [("profit", "net_income"), ("equity", "equity")]), "FY2025 归母盈利与权益错期或冲突")
    book, profit = fy["equity"] / 1e6, fy["net_income"] / 1e6
    earnings = profit - annual["investment_gains_after_tax"]
    dividend, net = shareholder_return(annual)
    require(book == 717419 and profit == 66968 and earnings == annual["adjusted_profit"] == 36231
            and annual == ANNUAL and dividend == 0 and isclose(net, 11044 / 3), "10-K 盈利、权益或净回购未勾稽")
    years, paid = raw["years"], dividend + net
    terminal = book + years * (earnings - paid)
    require(type(years) is int and years > 0, "预测期限无效")
    scenarios = {}
    for name, rate in rates.items():
        pv = sum(paid / (1 + rate)**i for i in range(1, years + 1))
        tail = terminal / (1 + rate)**years
        scenarios[name] = dict(rate=rate, pv_returns=pv, pv_book=tail, price=(pv + tail) * 1e6 / shares)
    table = "、".join(f"{r['year']} 年 {r['repurchase']}/{r['cash_issuance']}/{r['noncash_issuance']}"
                     for r in annual["returns"])
    detail = [f"百万美元。FY2025 归母 {profit:g} − 税后投资损益 30737 = {earnings:g}，保留减值。",
              f"现金回购/现金发行/非现金发行为 {table}。三年平均现金股息 {dividend:g} + 平均净回购 {net:.4f}。",
              f"固定分母 {shares:,} 股。第 {years} 年末权益 = {book:g} + {years} × ({earnings:g} − {paid:.4f})"
              f" = {terminal:.4f}。逐年回报与年末权益分别折现后相加，再除以等价股数，不再缩股或另加现金。"]
    inputs = dict(annual=annual, cover=cover, book=book, profit=profit, adjusted_profit=earnings,
                  dividend=dividend, net_repurchase=net, annual_return=paid, fixed_shares=shares,
                  terminal_book=terminal, years=years, quote_date=day.isoformat(), quote=t["current_price"])
    if close:
        inputs["us_close"] = {k: close[k] for k in ("code", "day", "price", "directory")}
    return scenarios, inputs, detail


def lifecycle(r, q, rates):
    fund, quote = r["fund"], r["quote"]
    require(not r.get("valuations") and not r.get("scenarios") and not any(
        k in r for k in ("buy_price_reference", "sell_price_reference", "sensitivity_price_reference", "target_price", "zone", "distance")),
        "混入旧估值或参考门槛")
    absent = (r["price"] is quote.get("price") is quote.get("timestamp") is None
              and quote.get("status") == "unavailable" and quote.get("missing_close", "").startswith("sh508091:"))
    require(r["code"] == "508091" and "华夏凯德消费" in fund["name"] and r["as_of"] == q["as_of"]
            and not quote.get("conflict") and quote == fund["quote"]
            and (absent or (valid_quote(r) and "508091" in quote["source"]["url"]
                 and quote["source"] in r["input_sources"])), "缺有效当期报价、A08 证据或基金身份冲突")
    backups = [c for c in r["caveats"] if c["code"] == "A08"]
    for c in r["caveats"]:
        if c["code"] == "A01":
            require(c.get("action") == "reject_cache" and c.get("status") == "rejected"
                    and c.get("reason") and c.get("user_text") and c.get("source") and c.get("as_of")
                    and not c.get("replacement_input"), "A01 缓存未明确拒用或证据冲突")
    if absent:
        require(len(backups) == 1 and backups[0]["action"] == "omit_comparison", "缺少现价缺口披露")
        q["limitations"].insert(0, f"腾讯 {quote['missing_close']} 收盘不可用，暂停现价比较和分派率计算。")
    elif quote["status"].startswith("fallback"):
        require(len(backups) == 1 and backups[0].get("reason") and quote["source"]["provider"] == "yahoo"
                and all(backups[0][k] == v for k, v in (("source", quote["source"]["url"]),
                        ("as_of", quote["timestamp"]), ("status", "substituted"), ("trigger", "primary_unavailable"))
                        if k in backups[0])
                and "/chart/508091.SS?" in quote["source"]["url"], "A08 备用来源或替代原因不符")
        q["limitations"].append("A08 备用报价未经交易有效性核验，仅用于分派率核对。")
    else:
        from .ah_quotes import KLINE
        shared = (quote["source"]["provider"] == "tencent"
                  and quote["source"]["url"] == KLINE + "?param=sh508091%2Cday%2C%2C%2C10%2C")
        require(not backups and (shared or quote["source"]["provider"] == "eastmoney"), "主报价与 A08 来源冲突")
        if shared:
            q["limitations"].append(f"腾讯 {quote['timestamp']} 完整交易日收盘，仅核对分派率。")
    stamp = datetime.fromisoformat(r["as_of"] if absent else quote["timestamp"])
    if not absent:
        stamp = stamp.astimezone(timezone(timedelta(hours=8)))
        source(q, quote["source"], stamp.date().isoformat())
    source(q, fund["source"], fund["shares_as_of"])
    cash, income, a = r["cash_basis"], r["income"], r["assumptions"]
    rows = cash["adjustments"]
    annual = income["annual_available"]
    require(not r["data_errors"] and r["status"] == "conditional" and len(rows) == 4
            and annual["status"] == "reported_ttm" and annual["estimated"] is False
            and annual["period_start"] == rows[0]["start"] == cash["period_start"]
            and annual["period_end"] == rows[-1]["end"] == cash["period_end"] == fund["shares_as_of"]
            and 0 <= (stamp.date() - date.fromisoformat(cash["period_end"])).days <= 135,
            "四季现金期间缺失、过期或存在数据错误")
    count, total, previous = 0, 0, None
    for row in rows:
        start, end = date.fromisoformat(row["start"]), date.fromisoformat(row["end"])
        require(88 <= (end - start).days <= 91 and (previous is None or start == previous + timedelta(days=1))
                and row["shares"] == fund["shares"] and positive(row["shares"]) and number(row["adjusted"])
                and row["adjustment_items"] and row["adjustment_coverage"]["unclassified_rows"] == sum(
                    bool(i.get("unclassified_adjustment")) for i in row["adjustment_items"]), "四季调整桥不连续或份额冲突")
        previous = end
        source(q, row["source"], row["end"])
        count += row["adjustment_coverage"]["unclassified_rows"]
        total += row["adjusted"] / row["shares"]
    require(positive(total) and isclose(total, cash["adjusted_annual_per_unit"])
            and isclose(total, cash["effective_annual_per_unit"])
            and isclose(total, income["recurring_annual_reference"]["per_unit"]), "原桥分派金额无法复算")
    require(isclose(annual["per_unit"], sum(x["unadjusted"] / x["shares"] for x in rows), abs_tol=.0002)
            and income["forward_12m"]["period_start"] == r["as_of"]
            and income["historical_paid"]["period_end"] <= r["as_of"], "原始分派金额或日期冲突")
    detail = [f"{cash['period_start']} 至 {cash['period_end']} 四季原桥含 {count} 行未分类调整，合计每份 {total:.8f} 元。"]
    for key, label in [("historical_paid", "历史实派"), ("annual_available", "年化可分配"), ("forward_12m", "未来12个月假设")]:
        item = income[key]
        require(positive(item["per_unit"]) and (item["rate"] is None if absent else isclose(item["rate"] * r["price"], item["per_unit"]))
                and item["period_start"] < item["period_end"] and item["status"] not in ("unknown", "unavailable", None),
                label + "金额、期间或分派率不符")
        detail.append(f"{label} {item['period_start']} 至 {item['period_end']} 每份 {item['per_unit']:.8f} 元" + ("，缺报价。" if absent else f"，{item['rate']:.4%}。"))
    projects, rule, path = a["projects"], a["_disclosure"]["term_rule"], r["lifecycle"]
    horizon = rule["default_horizon"]
    require(rule["all_project_terms_verified"] and rule["rule"] == "project_weighted"
            and horizon == path["horizon"] == max(p["rights_end"] for p in projects) <= rule["contract_end"]
            and path["status"] == "conditional" and fund["contract_term"] and len(projects) == 2
            and len({p["name"] for p in projects}) == 2 and isclose(sum(p["weight"] for p in projects), 1)
            and a["payout"] == .9 and a["growth"] == 0 and a["payment_schedule"] == "quarter_end",
            "项目期限、权重或季度分派假设不符")
    for project in projects:
        source(q, project["source"], project["source"]["observed"])
        require(positive(project["weight"]) and project["weight_basis"] == "rentable_area_sqm"
                and any(x["term_verified"] and x["project"] == project["name"]
                        and x["rights_end"] == project["rights_end"] and x["source"] == project["source"]
                        for x in rule["known_rights"]), "项目权重或权利到期证据冲突")
        detail.append(f"{project['name']} 权重 {project['weight']:.4%}，截止 {project['rights_end']}。")
    # Only accept the complete quarterly schedule. Neither a sale nor accrued reserves are monetised.
    flows = quarterly_flows(SimpleNamespace(as_of=r["as_of"], periods=[], distributions=[]),
                            cash["effective_annual_per_unit"], horizon, .9, 0, projects, settle=True)
    original = path["cash_inflows"]
    require(flows and flows == original[:-1] and original[-1]["kind"] == "net_liquidation"
            and original[-1]["date"] == horizon and number(original[-1]["amount"]) and original[-1]["amount"] >= 0
            and isclose(income["forward_12m"]["per_unit"], sum(f["amount"] for f in flows
                        if f["date"] <= income["forward_12m"]["period_end"])), "生命周期现金流缺失或冲突")
    detail.append(f"只计 {len(flows)} 期分派，按实际天数/365 折现。原路径期末 {original[-1]['amount']:.6f} 元不计入。")
    inputs = dict(quote=r["price"], quote_date=quote["timestamp"], quote_source=quote.get("source"),
                  quote_status=quote["status"], quote_use="distribution_rates_only", cash_basis=cash, income=income,
                  unclassified_rows=count, adjustment_treatment="original_bridge_net", payment_schedule="quarter_end",
                  retained_recovery=0, residual=0, fees_verified=False, liquidation_cost_verified=False,
                  projects=projects, horizon=horizon, payout=.9, growth=0, terminal=0, fees=0, cash_flows=flows)
    return {k: dict(rate=v, price=npv(flows, r["as_of"], v)) for k, v in rates.items()}, inputs, detail


def evaluate(code, raw, as_of, hurdles):
    route, unit, basis, limits, reject = RULES[code]
    q = dict(reference=True, reference_basis=basis, limitations=[*limits, "参考估值非完整内在价值或交易保证。"],
             sources=[], as_of=as_of, reject_if=[*reject, "来源缺失、过期、刷新失败或三档不可复算"], policy=POLICY)
    caveats = [deepcopy(c) for c in raw.get("caveats") or [] if isinstance(c, dict) and c.get("code") in ("A01", "A02", "A08")]
    out = dict(schema_version="reference-report-1", code=code, valuation_basis=route, as_of=as_of,
               unit=unit, quality=q, scenarios={}, inputs={}, details=[], caveats=caveats)
    try:
        require("failure" not in raw, raw.get("failure"))
        grid = sorted(hurdles["grid"], reverse=True)
        require(len(grid) == 3 and all(positive(x) and x < 1 for x in grid), "须有三个不同折现率")
        rates = dict(zip(("low", "base", "high"), grid))
        if code == "508091":
            require(grid[0] > grid[1] > grid[2] and all(rates[k] == hurdles[role] for k, _, role, _ in REIT_ROLES),
                    "敏感性、买入、卖出参考门槛与折现率冲突")
        prices, inputs, detail = (group if code == "BRK-B" else lifecycle)(raw, q, rates)
        require(q["sources"] and all(positive(prices[k]["price"]) for k in rates), "来源或三档不全")
    except (DataUnavailable, ValueError, KeyError, TypeError, AttributeError, IndexError, ArithmeticError) as exc:
        caveats[:] = [c for c in caveats if c["code"] == "A01" and
                      (code != "508091" or (c.get("user_text") and c.get("action") != "use_cache"))]
        missing = [f"参考输入缺失或冲突（{exc}），已暂停估价，不沿用旧结果"]
    else:
        missing = []
        if code == "508091":
            out.update(zone="unknown", reference_note=REIT_NOTE)
            for k, label, role, _ in REIT_ROLES:
                prices[k].update(label=label, role=role)
                out[role+"_price_reference"] = prices[k]["price"]
        for c in caveats:
            if code == "508091" and c["code"] == "A08" and inputs["quote"] is not None:
                c.update(affected=["三项分派率"], source=inputs["quote_source"]["url"], as_of=inputs["quote_date"],
                         user_text=f"{c['reason']}，改用 Yahoo 在 {inputs['quote_date']} "
                         f"观测的 {inputs['quote']} 元/份，仅核对三项分派率，未经交易有效性核验。")
            elif code == "BRK-B" and c["code"] == "A02":
                c.update(affected=["参考估值分母"], user_text="固定等价股本，未核实至报价日。" + inputs["cover"]["disclosure"])
        if code == "BRK-B" and not any(c["code"] == "A02" for c in caveats):
            detail.insert(0, "A02 " + inputs["cover"]["disclosure"])
        out.update(scenarios=prices, inputs=inputs, details=detail)
    summary = f"{POLICY}，核对日 {as_of}。{basis}。" + " ".join(q["limitations"]).rstrip("。")
    q.update(coverage(None if missing else route, missing, dict(summary=summary), True))
    if not missing:
        q.update(status="reference", reason="仅供参考估值，适用以下限制")
    out["status"] = q["status"]
    # Keep the existing host's report reader usable without projecting any trade signals.
    currency = unit.split("/")[0]
    name = (raw.get("fund" if code == "508091" else "target") or {}).get("name")
    out["target"] = dict(company=code, name=name, price_currency=currency, financial_currency=currency,
                         current_price=out["inputs"].get("quote"), current_price_date=out["inputs"].get("quote_date"))
    out["valuations"] = {}
    caveats.append(dict(code="R15", severity="warning", action="reference_only", status=q["status"],
                        user_text=f"参考估值 {q['grade']}。{q['reason']}。{summary}。",
                        affected=["参考区间"], as_of=as_of, reason=q["reason"], source=POLICY))
    return out


def render(result):
    q = result["quality"]
    rows = [f"# {result['code'].replace('BRK-B', 'BRK.B')} 参考估值（{result['unit']}）",
            f"**覆盖评级 {q['grade']}** · reference=true · {q['status']} · {q['as_of']}",
            q["reason"], POLICY, q["reference_basis"], *q["limitations"],
            "拒算条件包括" + "，或".join(q["reject_if"])]
    for c in result["caveats"]:
        if c["code"] in ("A01", "A02", "A08"):
            text = c["code"] + " " + c["user_text"]
            if result.get("reference_note") and c["code"] in ("A01", "A08"):
                text += f" 来源 {c['source']}，日期 {c['as_of']}。"
            rows.append(text)
    if result["scenarios"]:
        i = result["inputs"]
        rows.extend(["## 参考区间", "无有效报价，暂停现价比较。" if i["quote"] is None else f"观测报价 {i['quote']}（{i['quote_date']}），不作为估值输入。"])
        if result.get("reference_note"):
            rows.append(result["reference_note"])
        for key, label, _, title in REIT_ROLES:
            row = result["scenarios"][key]
            heading = f"{row['label']}档 · 参考{title}门槛" if result.get("reference_note") else f"{label}档"
            rows.append(f"{heading} · 折现率 {row['rate']:.2%} · 参考值 {row['price']:.6f} {result['unit']}")
        rows.extend(["## 复算口径", *result["details"]])
    rows.append("## 证据")
    rows.extend(f"{s['observed']} · {s['date_basis']}日期 {s['source_date']} · <{s['url']}> · SHA-256 {s['sha256']}"
                for s in q["sources"])
    return "\n\n".join(rows) + "\n"


def load_reference(args, key, settings, *, company=None, failure=None):
    code = key.split(".")[0]
    try:
        if failure is not None:
            raw = dict(failure=f"身份核验失败（{failure}）")
        elif code == "508091":
            from .reit_workbench import load
            raw = load(args, company)
        else:
            from .repository import ResearchRepository
            repo = ResearchRepository(settings)
            t = repo.load_company(company).to_dict()
            raw = dict(target=t, cache_manifest=repo.cache.manifest(), annual=deepcopy(ANNUAL),
                       years=settings.forecast_years, caveats=t.get("caveats", []))
    except (DataUnavailable, ValueError, KeyError) as exc:
        raw = dict(failure=str(exc))
    return evaluate(code, raw, datetime.now(timezone(timedelta(hours=8))).date().isoformat(), settings.hurdles)
