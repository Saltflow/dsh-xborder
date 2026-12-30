"""Explicit, revocable references for 518660 and the SGD distributing G3B class."""
import re
from copy import deepcopy
from datetime import date, datetime
from math import isclose
from zoneinfo import ZoneInfo

from .cache import DataUnavailable
from .fund_coverage import coverage, coverage_text, positive
from .models import Assumptions, ReportBundle
from .providers import gold_etf as gold
from .providers import overseas_etf as foreign
from .providers import sg_income
from .providers.etf_series import receipt, require

SG = "G3B.SI"
SG_ROLES = (("low", "低", "sensitivity", "敏感性"), ("base", "中", "buy", "买入"), ("high", "高", "sell", "卖出"))
SG_NOTE = "三档仅改变折现率。参考门槛，不是买卖建议。"
POLICY = "XBorder 参考估值 2026-12-13 假设"
GOLD_POLICY = "XBorder 黄金净值敏感性 2026-12-13 假设"
REJECT = ["基金、币种、单位或收盘时点冲突", "报价超过四个自然日", "来源失效、过期或缺少参考标记"]
ERRORS = (DataUnavailable, ValueError, KeyError, AttributeError, TypeError, ArithmeticError, IndexError, OSError)


def today():
    return datetime.now(ZoneInfo("Asia/Singapore")).date()


def source(row, url, day):
    require(row.get("url", row.get("source")) == url and re.fullmatch("[0-9a-f]{64}", row["sha256"])
            and day <= datetime.fromisoformat(row["retrieved"]).date() <= today()
            and not row.get("refresh_failed") and not row.get("stale"), f"来源或日期无效 {url}")


def gold_values(t, e, result):
    """Assume unit sensitivity to spot only for the two shocks, never infer grams."""
    day = e["date"]
    require(not e.get("portfolio") and day not in gold.PORTFOLIOS and t.company.key == t.company.yahoo == gold.KEY
            and t.company.exchange == "SSE" and t.company.market == "A" and t.company.is_etf
            and t.company.price_currency == t.company.financial_currency == "CNY", "黄金基金或计价身份冲突")
    for key, url in (("identity", gold.TRACK), ("quote_source", gold.SSE), ("gold_source", gold.SGE),
                     ("nav_source", gold.OFFICIAL)):
        source(e[key], url, t.current_price_date)
    require(e["quote_source"]["params"] == dict(select="date,close", begin=-2, end=-1)
            and not e["nav_source"]["params"], "报价或官方净值请求冲突")
    nav, metal = e["official"], e["gold"]
    require(nav["code"] == "518660" and nav["name"] == "黄金ETF工银" and nav["currency"] == "156"
            and nav["field"] == "unitNetValue" and nav["date"] == metal["date"] == day == str(t.current_price_date)
            and e["price"] == t.current_price and metal["contract"] == "Au99.99" and metal["unit"] == "CNY/g"
            and e["gold_source"]["params"] == dict(start_date=day, end_date=day), "管理人净值、金价或时点冲突")
    base, spot = gold.amount(nav, "value", True), gold.amount(metal, "close", True)
    price = gold.amount(e, "price", True)
    result.update(disclosed_nav=float(base), premium=gold.premium(price, base), gold_cny_g=float(spot))
    return {k: dict(nav_cny=float(base*x), gold_cny_g=float(spot*x), premium=gold.premium(price, base*x))
            for k, x in zip(("low", "base", "high"), map(gold.D, (".95", "1", "1.05")))}


def build_sg(target, cache, settings):
    e = receipt(SG)
    try:
        foreign.inputs(cache, target.company, e)
    except ERRORS as exc:
        e["failure"] = f"STI 或分派资料未通过核验，{exc}"
    return checked(ReportBundle(target=target, peers=[], assumptions=Assumptions(sector="fund", base={}, low={}, high={}),
                   valuations={}, selection_notes=[], data_notes=[], risks=[], model_failure=[], generated_at=today(),
                   forecast_years=settings.forecast_years, hurdles=settings.hurdles, cache_manifest=cache.manifest(),
                   quality={"reference": True, "evidence": {"series": e}}))


def sg_values(t, e, result, rates):
    c, day, tick, idx, f = t.company, t.current_price_date, e["quote"], e["index_quote"], foreign.FUNDS[SG]
    listing = c.identity_metadata["listing"]
    require(e["symbol"] == c.key == c.yahoo == tick["symbol"] == SG and c.is_etf and c.name == f["name"]
            and c.exchange == "SGX" and c.market == "SG" and e["profile_verified"] is True
            and listing == dict(ticker=SG, quote_currency="SGD", unit="份", **f) and e["listing"] == f
            and c.price_currency == c.financial_currency == e["index_currency"] == idx["currency"] == "SGD"
            and e["unit"] == "SGD/份" and e["local_fx"] == 1 and e["splits"] == []
            and e["index_code"] == "STI" and e["request_code"] == idx["symbol"] == "^STI",
            "G3B 派息柜台、分派单位、币种或 STI 身份冲突")
    require(idx.get("half_day_end") == tick.get("half_day_end"), "基金与指数收市时段不一致")
    alternate = tick.get("fallback") == "sgx_amova_sina"
    if alternate:
        manager = e["manager"]
        payout = manager["distribution_sheet"]
        source(payout, payout["source"], day)
        sg_income.verify_actions(manager["actions"], day, e["payments"])
        require(tick["sgx_close"] and tick["reason"] and payout["source"].split("?")[0] == sg_income.SHEET
                and payout["payments"] == e["distributions"] and idx["close_time"] == tick["close_time"]
                and idx["observations"][foreign.STI_YIELD["observed"]] == e["yield_close"]
                and idx["observations"][str(day)] == e["close"]
                and date.fromisoformat(idx["first_day"]) <= date.fromisoformat(foreign.STI_YIELD["observed"])
                and datetime.fromisoformat(idx["retrieved"]) >= datetime.fromisoformat(idx["close_time"]),
                "STI 日线、SGX 柜台或 Amova 分派核对失败")
    for row in (idx, tick):
        if row is tick and "sgx_close" in tick:
            from .providers.sg_close import verified
            receipt = verified(SG, tick["sgx_close"])
            source(tick, receipt["url"], day)
            require(receipt["row"]["close"] == tick["price"] and receipt["cutoff"] == tick["close_time"]
                    and all(tick[k] == receipt[k] for k in ("retrieved", "sha256")), "交易所收盘证据不一致")
        else:
            source(row, sg_income.SINA if alternate else foreign.CHART.format(symbol=row["symbol"]), day)
        if "next_session_tick" in row:
            later = datetime.fromisoformat(row["next_session_tick"])
            require(row is idx and "sgx_close" in tick and idx["close_time"] == tick["close_time"]
                    and day < later.date() and later <= datetime.fromisoformat(idx["retrieved"]),
                    "STI 上一完整日线缺下一交易日证据")
        stamp = datetime.fromisoformat(row["close_time"])
        require(idx["zone"] == "Asia/Singapore" and stamp.date() == day
                and foreign.sg_closed(stamp, row["retrieved"], row)
                and stamp.utcoffset() == stamp.astimezone(ZoneInfo(idx["zone"])).utcoffset()
                and stamp <= datetime.now(ZoneInfo(idx["zone"])), "收市时点或时区冲突")
    if "closing_bar" in idx:
        bar = idx["closing_bar"]
        source(bar, idx["source"], day)
        end = datetime.fromisoformat(bar["end"])
        require(end.date() == day and end == end.replace(hour=f["close_hour"], minute=0, second=0, microsecond=0)
                and end.utcoffset() == end.astimezone(ZoneInfo(idx["zone"])).utcoffset()
                and end <= datetime.fromisoformat(idx["close_time"])
                and end <= datetime.fromisoformat(bar["retrieved"])
                and bar["close"] == e["close"] and isclose(bar["final"], e["close"], rel_tol=1e-6),
                "STI 收市柱与指数终值不一致")
    require(tick["observed"] == e["observed"] == str(day) and tick["price"] == t.current_price
            and idx["sha256"] == e["history_sha256"] and positive(e["close"]), "基金与指数报价错期")
    years = {str(y) for y in range(day.year-7, day.year)}
    # The two dated index closes, not historical growth, determine the distribution cap.
    # Report partial coverage only for the SGX + Amova reference. Yahoo retains its history gate.
    if alternate:
        first = date.fromisoformat(idx["first_day"])
        years = {y for y in years if int(y) >= first.year}
        if first.month > 1:
            years.discard(str(first.year))
    require(set(e["close_days"]) == set(e["year_ends"]) == years and all(
        60 <= e["close_days"][y] <= 262 and date.fromisoformat(d).strftime("%Y-%m") == y+"-12"
        and positive(v) for y, (d, v) in e["year_ends"].items()), "STI 缺七年合格收盘历史")
    require((alternate or e["payments"] == foreign.PAYMENTS) and e["distributions"] ==
            {d: r["amount"] for d, r in e["payments"].items()} and e["ttm"] == sum(e["distributions"].values())
            and all(0 <= (day-date.fromisoformat(d)).days < 365 for d in e["distributions"]),
            "近一年两笔派息与 SGX 公告不符或已过期")
    m, sheet = e["manager"], e["yield_sheet"]
    source(m, foreign.G3B, day)
    require(sheet == foreign.STI_YIELD and 0 <= (day-date.fromisoformat(sheet["observed"])).days <= 45
            and e["yield_url"] == sheet["source"] and e["history_url"] == idx["source"]
            and positive(e["yield_close"]), "STI 股息率或基准日缺失、过期")
    end = date.fromisoformat(m["tracking_end"])
    require(m["fee"] == f["fee"] and m["fee_date"] == f["fee_date"] and 0 <= (day-end).days <= 92
            and all(type(m[k]) in (int, float) and -1 < m[k] < 2 for k in ("benchmark_return_1y", "nav_return_1y")),
            "管理人费用、跟踪回报缺失或过期")
    dy = sheet["dividend_yield"] * e["yield_close"] / e["close"]
    drag = max(m["fee"], m["benchmark_return_1y"] - m["nav_return_1y"])
    cap = tick["price"] * (dy - drag)
    net = min(e["ttm"], cap)
    require(positive(cap) and all(positive(v) for v in rates) and 1 > rates[0] > rates[1] > rates[2],
            "净分派上限非正或折现率冲突")
    rows = {k: dict(label=label, role=role, rate=r, value_sgd=net/r)
            for (k, label, role, _), r in zip(SG_ROLES, rates, strict=True)}
    require(all(positive(row["value_sgd"]) for row in rows.values()), "STI 参考门槛无效")
    result.update(rebased_yield=dy, drag=drag, cap_sgd=cap, net_sgd=net, growth=0, ttm_sgd=e["ttm"])
    return rows


def checked(bundle):
    t, q, h = bundle.target, bundle.quality, bundle.hurdles
    sg = t.company.key == SG
    field = "series" if sg else "inputs"
    e = deepcopy((q.get("evidence") or {}).get(field) or {})
    basis = "sti_distribution" if sg else "official_nav"
    limits = (["缺七年 PE/PB、EPS，按分派不增长估算，分派可能减少或停止"] if sg else
              [gold.NAV_ONLY, "使用基金披露 NAV，未独立复算持仓与负债", "不做企业盈利折现，不代表黄金长期合理价"])
    limits.append("仅供参考，不能代表完整内在价值或保证交易收益")
    reject = REJECT + (["缺七年价格、近一年分派或有效指数股息率", "股息率超过 45 天或跟踪期末超过 92 天"]
                       if sg else ["官方单位净值、Au99.99 或基金收盘缺失、非正或错期"])
    if sg and e.get("quote", {}).get("fallback") == "sgx_amova_sina" and "index_quote" in e:
        tick, idx = e["quote"], e["index_quote"]
        limits.insert(0, f"{tick.get('reason')}，改用 SGX 收盘与公告、Amova 实派及新浪 STI 日线（截至 {tick.get('observed')}）。"
                      f"指数仅从 {idx.get('first_day')} 起，缺七年完整历史，仅按月报日和报价日指数折算分派上限，不推算增长")
        reject[-2] = "缺月报日或报价日指数、近一年实派或份额变动核验"
    keys = ("quote", "index_quote", "manager", "yield_sheet") if sg else ("identity", "quote_source", "nav_source", "gold_source")
    sources = {k: e[k] for k in keys if isinstance(e.get(k), dict)}
    if sg and isinstance(e.get("payments"), dict):
        sources.update(e["payments"])
    result, missing, values = {}, [], {}
    try:
        require(not e.get("failure"), e.get("failure"))
        day = t.current_price_date
        require(q.get("reference") is True, "缺少参考估值标记")
        if "grade" in q and (q.get("reference_basis") != basis or q.get("sources") != sources
                             or q.get("as_of") != str(day)):
            e["failure"] = "参考来源、口径或日期冲突"
            raise DataUnavailable(e["failure"])
        require(positive(t.current_price) and t.current_price == t.current_price_fin and t.fx_current == 1
                and day.weekday() < 5 and day <= date.fromisoformat(e["attempted_on"]) <= today()
                and 0 <= (today()-day).days <= 4, "报价、汇率或核验日无效或过期")
        values = sg_values(t, e, result, (h["sensitivity"], h["buy"], h["sell"])) if sg else gold_values(t, e, result)
        if not sg and "grade" in q:
            require(q.get("valuation_status") == gold.NAV_STATUS and bundle.valuation_basis == basis
                    and not bundle.valuations and not bundle.workbench and gold.NAV_ONLY in q["limitations"]
                    and bundle.etf_metrics == dict(reference=True, scenarios=values)
                    and q["evidence"]["calculation"] == result, "黄金不估值标记、官方净值或敏感性冲突")
        if sg and "grade" in q:
            prior = bundle.etf_metrics
            require(prior.get("reference") is True and prior.get("index_code") == "STI"
                    and bundle.valuation_basis == basis and not bundle.valuations and not bundle.workbench,
                    "STI 参考标记、指数口径冲突或混入旧估值")
            for key, _, role, _ in SG_ROLES:
                row = prior["scenarios"][key]
                require(row["role"] == role and row["value_sgd"] == prior[role+"_price_reference"],
                        "STI 参考门槛与原三档冲突")
    except ERRORS as exc:
        missing = [("暂停参考估值" if sg else "净值参考不可用") + f"，{exc}"]
        values, result = {}, {}
        e["failure"] = str(exc)
    summary = f"{t.company.key} {t.current_price_date} 收盘 {t.current_price} {t.company.price_currency}/份。"
    if values:
        summary += (f"净分派 {result['net_sgd']:.4f} SGD/份。" if sg else
                    f"官方净值 {result['disclosed_nav']:.4f} 元/份，折溢价 {result['premium']:+.4%}。")
    evidence = {field: e, "calculation": result, "summary": summary+"。".join(limits if sg else limits[1:]),
                "policy": POLICY if sg else GOLD_POLICY}
    quality = coverage(None if missing else basis, missing, evidence, True)
    quality.update(reference=q.get("reference") is True, reference_basis=basis, limitations=limits, sources=sources,
                   as_of=str(t.current_price_date), reject_if=reject)
    if not sg:
        quality["valuation_status"] = gold.NAV_STATUS
    if values:
        quality["reason"] = "参考估值，按 STI 股息率和 G3B 实派资本化" if sg else gold.NAV_ONLY
    metrics = {"error": missing[0]} if missing else dict(reference=True, scenarios=values)
    if sg and values:
        metrics.update(index_code="STI", zone="unknown", reference_note=SG_NOTE, unit=e["unit"],
                       distribution=result, missing_indicators=["PE", "PB", "EPS"])
        for row in values.values():
            metrics[row["role"]+"_price_reference"] = row["value_sgd"]
    label = "参考估值" if sg else gold.NAV_ONLY
    return ReportBundle(target=t, peers=[], assumptions=Assumptions(sector="fund", base={}, low={}, high={}),
                        valuations={}, selection_notes=[], generated_at=bundle.generated_at, hurdles=h,
                        forecast_years=bundle.forecast_years, cache_manifest=bundle.cache_manifest, quality=quality,
                        valuation_basis="unavailable" if missing else basis, model_failure=missing, risks=limits,
                        data_notes=[quality["reason"], evidence["summary"]], industry=dict(profile="etf", profile_label=label),
                        driver_model=dict(profile="etf", status="unavailable" if missing else "ok", reason=quality["reason"]),
                        etf_metrics=metrics)


def report(b):
    q = b.quality
    title = gold.NAV_ONLY if b.target.company.key == gold.KEY else "参考估值"
    lines = [f"# {b.target.company.name}｜{title}", "", coverage_text(q), "",
             f"reference={str(q['reference']).lower()} · {q['reference_basis']} · {q['as_of']}。拒算条件包括" + "、".join(q["reject_if"]) + "。"]
    r = q["evidence"]["calculation"]
    if b.model_failure:
        lines.append("已停价，不沿用旧三档。")
    elif b.target.company.key == SG:
        e = q["evidence"]["series"]
        m, s = e["manager"], e["yield_sheet"]
        if "sgx_close" in e["quote"]:
            from .providers.sg_close import close_label
            lines.append(f"基金用 {close_label(e['quote']['sgx_close'])}，按 TEK 交易日历核对。")
            if "distribution_sheet" in m:
                source_row = m["distribution_sheet"]
                lines += [f"[管理人分派表]({source_row['source']}) {source_row['retrieved']}",
                          "STI 使用 SGX 会话收盘时间标示日期，新浪日线不含末笔时刻。"]
            else:
                lines.append("Yahoo 仅提供分派和历史资料。")
        if "next_session_tick" in e["index_quote"]:
            lines.append("STI 使用同日已完成的历史日线，时间为市场收市时刻，已剔除后续盘中数据。")
        if "closing_bar" in e["index_quote"]:
            bar = e["index_quote"]["closing_bar"]
            lines.append(f"STI 当日日线收盘字段缺失，采用 {bar['end']} 五分钟收市柱 {bar['close']:.2f}，与指数末笔核对一致。")
        if any(row.get("session_source") == "tradingPeriods" for row in (e["quote"], e["index_quote"])):
            lines.append("行情源当前时段已换日，按同证券成交日的历史交易时段核对收市。基金价格仍取原日线。")
        if e["quote"].get("regular_end"):
            lines.append(f"基金日线取于行情源标明的收盘 {e['quote']['regular_end']} 之后，末笔成交可早于收盘。")
        if e["quote"].get("half_day_end"):
            lines.append("SGX 半日市，基金与 STI 日线均在新加坡时间 12:16 收市后取得，末笔时间可早于收市。")
            if any(row.get("session_source") == foreign.SGX_HOLIDAY_NOTICE
                   for row in (e["quote"], e["index_quote"])):
                lines.append("按报价日核对半日市日历 " + foreign.SGX_HOLIDAY_NOTICE)
        lines += [f"SGX G3B 派息类，SG1X52941694。基金 {e['quote']['close_time']}，STI {e['index_quote']['close_time']}。",
                  ("STI 可用历史样本数 / 年末点位 " if "distribution_sheet" in m else "STI 七个年度的收盘样本数 / 年末点位（仅作历史门槛） ") +
                  "、".join(f"{y} 年 {n} / {e['year_ends'][y][1]:.2f}" for y, n in e["close_days"].items()),
                  f"{POLICY}，指数分红点数不变，用 {s['observed']} 股息率 {s['dividend_yield']:.2%} "
                  f"× {e['yield_close']:.2f} ÷ {e['close']:.2f}，得估算股息率 {r['rebased_yield']:.4%}。",
                  f"截至 {m['tracking_end']} 一年含分派再投资回报，基准 {m['benchmark_return_1y']:.2%}、"
                  f"基金 {m['nav_return_1y']:.2%}。落后幅度与 {m['fee_date']} 费率 {m['fee']:.2%} 取大，"
                  f"从估算股息率扣 {r['drag']:.2%} 后乘本基金报价，分派上限 {r['cap_sgd']:.4f} SGD/份。",
                  "近一年除息记录 " + "、".join(f"{d} {v:.4f}" for d, v in e["distributions"].items()) +
                  f"。合计 {e['ttm']:.4f} SGD/份，与上限取低，不重复扣费。按零增长假设除以要求收益率。"]
        lines += [f"计入分派 {r['net_sgd']:.4f} SGD/份。{b.etf_metrics['reference_note']}", ""]
        for key, _, _, title in SG_ROLES:
            v = b.etf_metrics["scenarios"][key]
            lines.append(f"- {v['label']}档 · 参考{title}门槛 · {v['rate']:.2%} 对应 {v['value_sgd']:.4f} SGD/份")
    else:
        lines.append(f"{GOLD_POLICY}，NAV 与金价同比例变动 ±5%，未推算含金量。上交所 15:00、"
                     "上金所 15:30 均收市后比较，折溢价为基金收盘价除以情景净值减一。")
        for key, label in (("low", "金价 −5%"), ("base", "官方净值"), ("high", "金价 +5%")):
            v = b.etf_metrics["scenarios"][key]
            lines.append(f"- {label} · Au99.99 {v['gold_cny_g']:.4f} 元/克，NAV {v['nav_cny']:.4f} 元/份，折溢价 {v['premium']:+.4%}")
    lines += ["", "## 来源与抓取或核验日"]
    for k, v in q["sources"].items():
        lines.append(f"- [{k}]({v.get('source') or v.get('url')}) {v.get('retrieved') or v.get('reviewed') or '未知'}")
    return "\n".join(lines)
