"""Dated earnings-power sensitivity for equity ETFs without seven usable index years."""
import re
from copy import deepcopy
from dataclasses import replace
from datetime import date, datetime
from math import isclose

from .cache import DataUnavailable
from .fund_coverage import coverage, coverage_text, number, positive
from .models import Assumptions, ReportBundle
from .providers.etf_actions import ACTIONS, restate
from .providers.etf_holdings import (
    AS_OF,
    CHART,
    COUNTS,
    EM_BASE,
    FUND_F10_URL,
    KLINE,
    NOTICES,
    PUBLISHED,
    REVIEW,
    SUSPEND,
    ZONE,
    check_halt,
    issuer,
    observe,
    periods,
    register,
    require,
    statement_table,
    tencent_request,
)

ROUTE = "etf_holdings"
REFERENCE = "partial_holdings"
REFERENCE_FUNDS = {"520550.SS", "588510.SS"}
RESIDUAL = "剩余权重按零贡献，不放大已覆盖权重"
LIMITS = ["缺同日完整持仓，非完整内在价值", "遗漏部分可能盈利或亏损，不能据此判断整只基金折溢价或保证收益"]
POLICY = "XBorder 持仓穿透 2026-12-13 假设"
REFERENCE_ROLES = {"low": ("低", "sensitivity", "敏感性"), "base": ("中", "buy", "买入"),
                   "high": ("高", "sell", "卖出")}
REFERENCE_NOTE = "仅调整折现率，三档共用同一份费后盈利。参考门槛，不是买卖建议。"
REJECT = ["最新披露更新或超 120 天", "权重或份额无法勾稽", "覆盖不足", "汇率、成分、时点或币种冲突",
          "来源失败或过期", "成分盈利、分派或拆股依据不足", "费后组合盈利非正"]


def check_source(src, url):
    require(src["url"] == url and re.fullmatch("[a-f0-9]{64}", src["sha256"])
            and src["refresh_failed"] is False and src["stale"] is False
            and date.fromisoformat(PUBLISHED) <= datetime.fromisoformat(src["retrieved"]).date() <= datetime.now(ZONE).date(),
            "来源、日期或缓存状态无效")


def inspect_row(key, b, i, row, *, reference=False):
    code, name, shares, value, weight = b["positions"][i]
    sec, yahoo, exchange = issuer(code)
    check_source(row["financial"], EM_BASE)
    qq = row["market"]["url"] == KLINE
    check_source(row["market"], KLINE if qq else CHART+yahoo)
    expected = tencent_request(code) if qq else dict(range="2y", interval="1d", events="div,splits")
    halted = 0
    if qq:
        days = row["session_dates"]
        require(days == sorted(set(days)) and days[-1] == AS_OF and len(days) == row["sessions"],
                "腾讯交易日缺失或重复")
    if "suspension" in row:
        require(qq and exchange != "HKG", "停牌来源不适用")
        check_source(row["suspension"], SUSPEND)
        check_halt(row, days)
        halted = len(row["suspension"]["days"])
    params = row["financial"]["params"]
    hk = exchange == "HKG"
    require(params["reportName"] == statement_table(code)
            and params["filter"] == (f'(SECURITY_CODE="{code}")' if hk else f'(SECUCODE="{sec}")')
            and row["market"]["params"] == expected,
            "报表或行情请求口径冲突")
    require(row["code"] == code and row["symbol"] == yahoo and row["exchange"] == exchange
            and row["currency"] == b["currency"] and row["date"] == AS_OF, "行情代码、币种或时点冲突")
    fx = b["fx"]["cny_per_100"]/100 if b["currency"] == "HKD" else 1
    require(positive(row["close"]) and abs(row["close"]*fx*shares - value) <= .00501, "收盘价、汇率与公允价值冲突")
    require(row["sessions"] + halted == (245 if exchange == "HKG" else 241)
            and len(row["dividends"]) == COUNTS[key][i]
            and all("2025-10-01" <= day <= AS_OF and positive(amount) for day, amount in row["dividends"]),
            "除息事件或交易日样本不完整")
    if reference and key == "520550.SS" and code == "00384" and "period_error" in row:
        # This one reviewed fiscal calendar is not permission to skip failed requests.
        dates = row["available_periods"]
        require(not row["periods"] and not row["splits"] and not row.get("split_events")
                and [d for d, _ in dates] == [AS_OF, "2026-03-31", "2025-09-30", "2025-03-31"]
                and all(d <= published <= row["financial"]["retrieved"][:10] for d, published in dates)
                and dates[0][1] > AS_OF and dates[1][1] <= AS_OF, "中国燃气财报期间缺口未核")
        return dict(code=code, weight=value/b["assets"], contribution=0,
                    exclusion="中国燃气缺六月同期盈利，九月中报晚于持仓日，该项单列零贡献")
    require("period_error" not in row, row.get("period_error"))
    basis = {}
    if key == "588510.SS" and code in ACTIONS:
        basis["transfer"] = restate(row)
    else:
        require(not row["splits"] and not row.get("split_events"), "存在拆送股，跨期每股口径未核")
    currency = "CNY"
    if key == "520550.SS":
        currency = b["eps_currencies"][code]
    for a, end in zip(row["periods"], periods(code), strict=True):
        require(a["security"] == sec and a["name"] == name and a["currency"] == currency
                and a["end"] == end and end <= a["published"] <= AS_OF and number(a["diluted_eps"]),
                "稀释 EPS 缺失、错期或币种冲突")
    interim, annual, previous = row["periods"]
    if exchange == "HKG":
        expected = "/Q1" if code == "09988" else "/Q6"
        require(annual["type"].endswith("/FY") and all(x["type"].endswith(expected) for x in (interim, previous)),
                "港股财年累计期间冲突")
    else:
        require([x["type"] for x in row["periods"]] == ["中报", "年报", "中报"], "境内报告期间冲突")
    fy = basis["transfer"]["adjusted_fy"] if basis else annual["diluted_eps"]
    eps = fy + interim["diluted_eps"] - previous["diluted_eps"]
    if currency != "CNY":
        rate = b["fx" if currency == "HKD" else "usd_fx"]
        basis.update(eps_native=eps, eps_fx=rate)
        eps *= rate["cny_per_100"]/100
    return dict(**basis, code=code, eps_cny=eps, close_cny=row["close"]*fx, weight=value/b["assets"],
                earnings_yield=eps/(row["close"]*fx), contribution=shares*eps/b["shares"])


def evaluate(t, e, rates, result, *, reference=False):
    key, b = t.company.key, e["book"]
    require(t.company.is_etf and t.company.exchange == "SSE" and t.company.price_currency == "CNY"
            and t.company.financial_currency == "CNY" and t.fx_current == 1, "基金上市或计价身份冲突")
    if reference:
        require(key in REFERENCE_FUNDS and t.company.yahoo == key and t.company.market == "A"
                and t.company.eastmoney == key[:6]+".SH", "参考路径或基金身份冲突")
    require(b == register(key), "持仓、份额、权重、汇率或来源与已核报告冲突")
    unpriced = (reference and t.current_price is t.current_price_fin is None
                and t.source_notes.get("quote_unavailable") == str(t.current_price_date))
    require((positive(t.current_price) or unpriced) and t.current_price_fin == t.current_price
            and PUBLISHED <= str(t.current_price_date) <= e["checked"] <= datetime.now(ZONE).date().isoformat()
            and 0 <= (datetime.now(ZONE).date()-t.current_price_date).days <= 4
            and 0 <= (date.fromisoformat(e["checked"])-date.fromisoformat(AS_OF)).days <= 120,
            "报价或持仓披露过期、错期")
    require(positive(b["shares"]) and round(b["assets"]/b["shares"], 4) == b["nav"], "份额与净资产冲突")
    holdings = b["positions"]
    covered = sum(x[3] for x in holdings)/b["assets"]
    require(0 < covered <= 1 and len({x[0] for x in holdings}) == len(holdings)
            and all(x[2] > 0 and x[3] > 0 and abs(100*x[3]/b["assets"]-x[4]) <= .005 for x in holdings),
            "持仓重复或权重无法勾稽")
    require(0 <= b["residual_pct"] <= 100 and isclose(sum(x[4] for x in holdings)+b["residual_pct"], 100,
            abs_tol=1e-8), "披露权重与剩余合计不等于 100%")
    result.update(coverage=covered, residual=1-covered, verified=[], residual_contribution=0)
    require(not e["errors"], "、".join(e["errors"]))
    check_source(e["reports"], NOTICES)
    check_source(e["fees"], FUND_F10_URL.format(code=key[:6]))
    require(e["reports"]["params"]["fundCode"] == key[:6] and e["notice"] == b["notice"]
            and (e["management"], e["custody"]) == (.0015, .0005),
            "最新报告或费率无法核实")
    errors = []
    if reference:
        result["excluded"] = []
    elif covered < b["threshold"]:
        errors.append(f"前十仅覆盖 {covered:.4%}，低于 {b['threshold']:.0%}")
    require(len(e["components"]) == len(holdings), "成分数量不完整")
    for i, row in enumerate(e["components"]):
        try:
            item = inspect_row(key, b, i, row, reference=reference)
            result["excluded" if "exclusion" in item else "verified"].append(item)
        except (DataUnavailable, KeyError, TypeError, ValueError, IndexError) as exc:
            errors.append(f"{holdings[i][0]} {exc}")
    result["verified_weight"] = sum(x["weight"] for x in result["verified"])
    if errors:
        return errors
    if reference:
        excluded = sum(x["weight"] for x in result["excluded"])
        require(isclose(result["verified_weight"] + excluded, covered) and result["verified_weight"] > 0,
                "已核成分及单列排除项与披露权重不符")
        result.update(excluded_weight=excluded, zero_weight=1-result["verified_weight"])
    earnings = sum(x["contribution"] for x in result["verified"])
    fee = b["nav"]*(e["management"] + e["custody"])
    require(earnings > fee and (not reference or positive(earnings)) and all(positive(v) for v in rates) and 1 > rates[0] > rates[1] > rates[2],
            "费后净盈利非正或折现率冲突")
    result.update(earnings_cny=earnings, annual_fee_cny=fee, growth=0, scenarios={
        k: dict(rate=r, value_cny=(earnings-fee)/r) for k, r in zip(("low", "base", "high"), rates)})
    if reference:
        for key, (label, role, _) in REFERENCE_ROLES.items():
            row = result["scenarios"][key]
            require(positive(row["value_cny"]), "参考门槛无效")
            row.update(label=label, role=role, coverage=result["verified_weight"],
                       unpriced_weight=result["zero_weight"], residual_treatment=RESIDUAL)
    return []


def market_note(e):
    notes = []
    for row in e.get("components", []):
        halt = row.get("suspension")
        if halt:
            notes.append(f"{row['code']} 东方财富核实 {halt['start'][:10]} 至 {halt['end'][:10]} 全天停牌，"
                         f"{len(halt['days'])} 日不填价")
        if row.get("fallback"):
            notes.append(f"{row['code']} 腾讯取数失败，改查 Yahoo 核对收盘和除权")
    if any((r.get("market") or {}).get("url") == KLINE for r in e.get("components", [])):
        notes.insert(0, f"腾讯不复权日线及除权记录核对 {AS_OF} 持仓")
    return "。".join(notes) + (f"（核验 {e.get('checked')}）" if notes else "")


def reference_fields(e, result):
    book = e.get("book") or {}
    keys = ("reports", "fees")
    sources = {k: e[k] for k in keys if k in e}
    sources["portfolio"] = {k: book.get(k) for k in ("url", "published", "retrieved", "sha256", "pages")}
    sources.update({k: book[k] for k in ("fx", "usd_fx") if book.get(k)})
    sources["components"] = {r["code"]: {k: r.get(k) for k in ("financial", "market", "suspension", "fallback") if k in r}
                             for r in e.get("components") or [] if isinstance(r, dict) and r.get("code")}
    sources["transfers"] = {x["code"]: x["transfer"] for x in result.get("verified", []) if "transfer" in x}
    limits = LIMITS + [x["exclusion"] for x in result.get("excluded", [])]
    details = market_note(e)
    if details:
        limits.insert(1, details)
    return dict(reference=True, reference_basis=REFERENCE, as_of=AS_OF, coverage=result.get("coverage"),
                verified_weight=result.get("verified_weight"), residual_treatment=RESIDUAL,
                limitations=limits, sources=sources,
                reject_if=[s for s in REJECT if s != "覆盖不足"] + ["缺参考标记或披露不一致",
                    "前十任一成分无法验证，仅允许明确列示已核实的财年错位"])


def checked(bundle):
    """Never carry a legacy index valuation, workbench or derived price past a failed check."""
    t, h = bundle.target, bundle.hurdles
    e = deepcopy((bundle.quality.get("evidence") or {}).get("inputs") or {})
    reference = t.company.key in REFERENCE_FUNDS and (bundle.quality.get("reference") is True
                or bundle.quality.get("reference_basis") == REFERENCE or bundle.valuation_basis == REFERENCE)
    route = REFERENCE if reference else ROUTE
    result, fields = {}, {}
    try:
        missing = evaluate(t, e, (h["sensitivity"], h["buy"], h["sell"]), result, reference=reference)
        if reference:
            fields = reference_fields(e, result)
            if t.current_price is None:
                fields["limitations"] = [t.source_notes["price"], *fields["limitations"]]
            if "grade" in bundle.quality and not missing:
                metrics = bundle.etf_metrics
                if metrics.get("index_code") or bundle.valuation_basis == "etf_index":
                    e["reference_failure"] = "混入旧指数口径，拒绝沿用指数价格"
                elif (bundle.quality.get("reference") is not True or metrics.get("reference") is not True
                      or any(bundle.quality.get(k) != v for k, v in fields.items())):
                    e["reference_failure"] = "参考标记、来源、权重或时点披露冲突"
            if "reference_failure" in e:
                result.pop("scenarios", None)
                missing = [e["reference_failure"]]
    except (DataUnavailable, ValueError, IndexError, KeyError, TypeError, ArithmeticError, AttributeError) as exc:
        result.pop("scenarios", None)
        missing = [f"穿透证据缺失或冲突，{exc}"]
    b = register(t.company.key)
    hist = b["history"]
    gap = f"{hist['code']} {hist['gap']}" if "gap" in hist else f"指数仅 {hist['years']} 个合格年度"
    summary = (f"{AS_OF} 前十持仓代理，{gap}，未使用七年指数模型。"
               f"独立门槛 {b['threshold']:.0%}，未覆盖权重按零贡献，不放大已覆盖部分")
    if reference:
        summary = f"{AS_OF} 持仓参考估值，{gap}。未达常规穿透 {b['threshold']:.0%} 门槛，{RESIDUAL}"
    if reference and "coverage" in result:
        summary += f"。前十覆盖 {result['coverage']:.4%}，前十以外 {result['residual']:.4%}"
    elif "coverage" in result:
        summary += f"，覆盖 {result['coverage']:.4%}，剩余 {result['residual']:.4%}"
    if "verified_weight" in result:
        summary += f"，通过成分核验 {result['verified_weight']:.4%}"
    if reference:
        if result.get("excluded"):
            summary += f"，前十内另有 {result['excluded'][0]['weight']:.4%} 未计价"
        summary += "。" + "。".join(fields.get("limitations", LIMITS))
    summary += "。" if reference else "，"
    summary += "暂停估价" if missing else "按成分盈利资本化，保留亏损，增长假设为零"
    evidence = dict(inputs=e, summary=summary, calculation=result, policy=POLICY, reject_if=REJECT,
                    unit="CNY/份", method="滚动稀释每股盈利代理，资本化费后盈利，不另加股息",
                    distribution_window=["2025-10-01", AS_OF], empty_events="窗口未检出除息，不推定派息为零",
                    fx_basis="仅以持仓日外汇局中间价核港股市值，不使用全局固定汇率。人民币盈利不换汇")
    if "usd_fx" in b:
        evidence["fx_basis"] = (f"按外汇局 {AS_OF} 中间价每百港元 {b['fx']['cny_per_100']} 元核对市值，"
                                f"港元、美元 EPS 分别按同日每百港元 {b['fx']['cny_per_100']} 元、"
                                f"每百美元 {b['usd_fx']['cny_per_100']} 元换算，人民币 EPS 不换汇。")
    if reference:
        if not fields:
            fields = reference_fields({}, {})
        evidence["reject_if"] = fields["reject_if"]
    q = coverage(None if missing else route, missing, evidence, True)
    q.update(fields)
    if not missing:
        q["reason"] = "持仓、成分盈利和分派记录已核，形成三档每份盈利价值参考"
    if reference and not missing:
        q["reason"] = "参考估值，仅将核验通过的成分按原股数计入每份盈利"
    err = q["reason"]
    metrics = {"error": err} if missing else dict(fund_code=t.company.key[:6], scenarios=result["scenarios"])
    if reference and not missing:
        metrics.update(reference=True, zone="unknown", reference_note=REFERENCE_NOTE)
        for row in metrics["scenarios"].values():
            metrics[row["role"] + "_price_reference"] = row["value_cny"]
    return replace(bundle, valuations={}, workbench={}, selection_notes=[], heatmap=None,
                   assumptions=Assumptions(sector="fund", base={}, low={}, high={}), quality=q,
                   valuation_basis="unavailable" if missing else route, etf_metrics=metrics,
                   model_failure=[err] if missing else [], sensitivity=[], cross_check={}, data_notes=[summary],
                   risks=["季末持仓可能变化，结果不代表实时持仓或基金分派预期"],
                   industry=dict(profile="etf", profile_label="股票 ETF 持仓穿透"),
                   driver_model=dict(profile="etf", status="unavailable" if missing else "ok", reason=err))


def build(target, cache, settings, *, reference=False):
    e = observe(cache, target.company.key)
    return checked(ReportBundle(target=target, peers=[], assumptions=Assumptions(sector="fund", base={}, low={}, high={}),
                   valuations={}, selection_notes=[], data_notes=[], risks=[], model_failure=[], generated_at=date.today(),
                   forecast_years=settings.forecast_years, hurdles=settings.hurdles, cache_manifest=cache.manifest(),
                   quality={"reference": reference, "evidence": {"inputs": e}}))


def report(bundle):
    b = checked(bundle)
    q, t = b.quality, b.target
    ev = q["evidence"]
    info, r = ev["inputs"], ev["calculation"]
    book = register(t.company.key)
    lines = [f"# {t.company.name}（{t.company.key[:6]}）｜持仓穿透", "", coverage_text(q), "",
             f"报告于 {PUBLISHED} 披露，按 {AS_OF} 的持仓和价格事后复核，不代表今日组合。"
             + (t.source_notes["price"] if t.current_price is None else f"上交所 {t.current_price_date} 收盘 {t.current_price} 元/份仅作交易参考。"),
             f"按基金净资产 {book['assets']:,.2f} 元和 {book['shares']:,} 份换算。"
             "成分价值按披露股数汇总，表内百分比有舍入。未覆盖部分不计盈利，可能漏计收益或亏损。"]
    if q.get("reference"):
        lines[0] += "参考估值"
        lines += ["", f"reference=true · {q['reference_basis']} · 持仓日 {q['as_of']}。"
                  f"拒算条件包括{'、'.join(q['reject_if'])}。",
                  f"[费率与跟踪关系]({FUND_F10_URL.format(code=t.company.key[:6])})，"
                  f"核验 {info.get('checked', '日期未知')}。按整份基金计费，未对盈利贡献作权重归一化。"]
    if "usd_fx" in book:
        lines.append(f"[外汇局]({book['fx']['url']}) " + ev["fx_basis"])
    elif book["fx"]:
        lines.append(f"按[外汇局中间价]({book['fx']['url']}) {AS_OF} 每百港元 {book['fx']['cny_per_100']} 元"
                     "核对港股收盘市值。稀释 EPS 已是人民币，未重复换汇，不使用全局固定汇率。")
    if "scenarios" in r:
        if q.get("reference"):
            lines.append(f"实际计入 {len(r['verified'])} 只，计价覆盖率 {r['verified_weight']:.4%}，"
                         f"未计价权重 {r['zero_weight']:.4%}，按零贡献处理。{b.etf_metrics['reference_note']}")
        lines += ["", POLICY + "，以最近财年加本期减上年同期的稀释 EPS 近似截至六月的滚动盈利，"
                  + ("计入的成分使用十二月财年及半年。各期加权股数会变化。" if q.get("reference") else
                     "阿里用三月财年及一季度，其余用十二月财年及半年。各期加权股数会变化。"),
                  f"每份盈利 {r['earnings_cny']:.6f} 元，按期末单位净值估算年管理费 0.15% 和托管费 0.05%，"
                  f"合计 {r['annual_fee_cny']:.6f} 元。费后盈利除以要求收益率，按盈利不增长作敏感性。"
                  "盈利不等于可分派现金，成分股息不重复加回。", "",
                  "| 档位 | 要求收益率 | 元/份 |", "|---|---:|---:|"]
        for k, label in (("low", "低"), ("base", "中"), ("high", "高")):
            v = r["scenarios"][k]
            if q.get("reference"):
                label = f"{v['label']}档 · 参考{REFERENCE_ROLES[k][2]}门槛"
            lines.append(f"| {label} | {v['rate']:.2%} | {v['value_cny']:.6f} |")
    else:
        lines.append("**未出三档。** 不沿用旧估价或用净值替代。")
    lines += ["", "## 三季报前十与复核结果", "",
              "除息事件按 2025-10-01 至 2026-09-30 统计。未检出不等于确认零派息。", "",
              "| 代码 | 名称 | 股数 | 净值占比 | 盈利代理 元/股 | 除息记录 |",
              "|---|---|---:|---:|---:|---:|"]
    checked_eps = {x["code"]: x["eps_cny"] for x in r.get("verified", [])}
    records = {x["code"]: x for x in info.get("components") or [] if isinstance(x, dict) and x.get("code")}
    for code, name, n, _, weight in book["positions"]:
        eps = f"{checked_eps[code]:.4f}" if code in checked_eps else "未通过"
        if any(x["code"] == code for x in r.get("excluded", [])):
            eps = "缺同期，零贡献"
        events = records.get(code, {}).get("dividends")
        label = "未核" if events is None else (str(len(events))+" 笔" if events else "未检出")
        lines.append(f"| {code} | {name} | {n:,} | {weight:.2f}% | {eps} | {label} |")
    for entry in r.get("verified", []):
        if "transfer" in entry:
            a = entry["transfer"]
            lines.append(f"\n{entry['code']} [除权]({a['url']}) {a['ex']}，{a['basis']}。"
                         f"[2025 年报]({a['annual']['url']}) {a['fy']} ÷ {a['factor']} = {a['adjusted_fy']:.4f}，"
                         f"[2026 中报]({a['interim']['url']}) {a['current']} 减同期 {a['restated']} 元/股。")
    hist = book["history"]
    note = hist.get("gap") or f"最早可用 PE 为 {hist['first_pe']}，历史仅用于核实缺口"
    lines += ["", f"[基金三季报]({book['url']})，核验 {REVIEW}。指数 {hist['code']} {note}。"]
    if records:
        markets = {r["market"]["url"] for r in records.values() if r.get("market")}
        links = ([f"[腾讯行情与除权]({KLINE})"] if KLINE in markets else [])
        if any(url.startswith(CHART) for url in markets):
            links.append(f"[Yahoo 行情与除息]({CHART})")
        lines.append(f"成分来自[东方财富财务]({EM_BASE})及 {'、'.join(links)}，"
                     f"核验 {info.get('checked', '日期未知')}，逐项请求、抓取时间和摘要见 JSON。")
    return "\n".join(lines)
