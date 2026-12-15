"""Investment holdings: compare equity-accounted profit with cash actually remitted."""
import json
from dataclasses import replace
from datetime import date
from math import isfinite

from .cache import DataUnavailable
from .cashflow import anniversary_period
from .models import Projection, ProjectionYear
from .providers.hk_cashflow import TABLE, qualify
from .providers.hk_statements import evidence

HUNDRED_MILLION = 100_000_000
LABEL = "投资控股 · 净现金与剩余持股回款"
BASIS = "投资控股：合营及联营应占损益的绝对额超过其余归母损益；按实收股息和经营净现金核对。"


def amounts(income, balance):
    return dict(associate=income.get("004011202"), joint=income.get("004011203"),
                disposal_gain=income.get("004010007"), profit=income.get("004025002"),
                cash=balance.get("004002010"), short_loan=balance.get("004011010"),
                long_loan=balance.get("004020001"))


def holding_evidence(history):
    """Dominance is a relative comparison, not a margin threshold or ticker list."""
    company = history.company
    if company.market != "HK" or company.is_financial or not history.years:
        return False
    facts = json.loads(history.latest.sources.get("equity_method", "{}"))
    return dominates(company, facts, history.latest.revenue, history.latest.net_income)


def dominates(company, facts, revenue, annual_profit):
    entries = [facts[k] for k in ("joint", "associate") if facts.get(k) is not None]
    profit = facts.get("profit")
    holding = any(t in (company.description or "").lower() for t in ("投资控股", "投資控股", "investment holding"))
    if not entries or profit is None:
        # Missing decomposition must not turn the same holding into a sales model.
        return holding and revenue is not None and annual_profit is not None and (
            abs(annual_profit) > abs(revenue))
    contribution = sum(entries)
    return abs(contribution) > abs(profit - contribution) and (
        holding or (revenue is not None and abs(contribution) > abs(revenue)))


def _latest(history, provider, facts):
    from .providers.eastmoney import HK_BALANCE, HK_INCOME
    annual = history.latest
    quote = history.current_price_date
    if not annual.filing_date or annual.filing_date > quote:
        raise ValueError("年度披露日期缺失或晚于报价日")
    candidates = [r for r in facts.pop("interims") if r["end"] > str(annual.period_end)
                  and r["end"] <= str(quote)]
    if not candidates:
        return dict(facts, period=str(annual.period_end), filed=str(annual.filing_date))
    row = max(candidates, key=lambda r: r["end"])
    if sum(r["end"] == row["end"] for r in candidates) != 1:
        raise ValueError("最新中报出现多个版本，须核对披露日")
    if not row["filed"] or row["filed"] > str(quote) or not provider:
        raise ValueError("最新中报披露时间或数据源不可用")
    code = (history.company.eastmoney or history.company.key).split(".")[0].zfill(5)
    end = date.fromisoformat(row["end"])
    income, balance, flow = [provider._hk_statement(t, code, end, interim=True) for t in (HK_INCOME, HK_BALANCE, TABLE)]
    currency = history.company.financial_currency
    flow = qualify(flow, income, currency)
    receipts = evidence((income, balance, flow), currency)
    if any(r.get("status") != "ok" or not r.get("complete") for r in receipts):
        raise ValueError(f"{end} 中报原币三表不完整或不同口径")
    if any(r.get("REPORT_TYPE") != "中报" for table in (income, balance) for r in table.rows):
        raise ValueError("报告期间冲突")
    return dict(amounts(income, balance), period=row["end"], filed=row["filed"],
                cfo=flow.get("003999"), received=flow.get("005002"), receipts=receipts)


def holding_panel(history, provider, facts, policy):
    annual = history.latest
    panel = dict(profile="holding", profile_label=LABEL, profile_basis=BASIS,
                 tier1=dict(points=[], status="not_comparable", reason="控股公司不以毛利率外推"),
                 tier2=dict(key="holding", label=LABEL, metrics=[], facts=facts, policy=policy), notes=[BASIS])
    data = panel["tier2"]
    for year in history.years:
        if (facts and facts.get("declared") and facts.get("sources")
                and str(year.period_end) == facts.get("annual") and facts.get("currency") == year.currency
                and facts.get("published") and facts["published"] <= str(history.current_price_date)):
            year.dps = sum(facts["declared"])
            year.payout = year.dps / year.eps if year.eps else None
            year.sources.update(dps=facts["sources"][0], payout="全年中期及末期股息合计 / 基本EPS")
        else:
            year.payout = year.dps = None
            year.sources.update(payout="年度股息未核实，未采用单次派息率", dps="年度股息未核实")
    try:
        raw = json.loads(annual.sources["equity_method"])
        if raw.get("profit") is None or raw.get("joint") is None and raw.get("associate") is None:
            raise ValueError("缺少年度应占利润，无法核实控股口径")
        latest = _latest(history, provider, raw)
        data["latest"] = latest
        if not facts:
            raise ValueError("缺少可核对的持股回款、资产处置及期后分配资料")
        if (facts["annual"] != str(annual.period_end) or facts["balance"] != latest["period"]
                or facts["currency"] != annual.currency or facts["published"] > str(history.current_price_date)):
            raise ValueError("处置及现金资料与最新财年、中报、币种或报价日不匹配")
        if any(latest.get(k) is None for k in ("cash", "short_loan", "long_loan")):
            raise ValueError("缺少存款、短期贷款或长期贷款")
        if not facts["sources"] or not facts["assumption"] or (latest["disposal_gain"] and not facts["exits"]):
            raise ValueError("缺少退出项目回款或原始依据")
        if latest["disposal_gain"] != facts["disposal_gain"]:
            raise ValueError("处置损益与交易资料不符")
        if annual.cfo is None or annual.investment_income_cash is None:
            raise ValueError("年度经营净现金或投资活动已收股息缺失")
        shares = history.valuation_shares
        if not shares or shares <= 0 or not isfinite(shares):
            raise ValueError("普通股股本不可用")
        if any(not 0 < a["interest"] <= 1 or a["payments"] < 0 for a in facts["exits"]):
            raise ValueError("项目持股比例或回款无效")
        if latest["period"] != str(annual.period_end):
            history.interim_balances = [dict(period_end=latest["period"], filed=latest["filed"],
                cash=latest["cash"], debt=latest["short_loan"]+latest["long_loan"],
                source="东方财富港股原币中报，集团存款及现金与银行贷款口径")]
        received = annual.cfo + annual.investment_income_cash
        disposed = sum(a["payments"] * a["interest"] for a in facts["exits"])
        cash = latest["cash"] - latest["short_loan"] - latest["long_loan"]
        paid = sum(d["dps"] * shares for d in facts["payments"]
                   if latest["period"] < d["paid"] <= str(history.current_price_date))
        data.update(received=received, disposed=disposed, balance_cash=cash, paid=paid,
                    opening_cash=cash-paid, residual=received-disposed, shares=shares)
        panel["notes"].append(facts["assumption"])
        data["caveats"] = [dict(code="R05", status="assumed", severity="warning", action="estimate_remittance",
            original_input=dict(annual_receipts=received, exited_assets=facts["exits"], cash=cash, paid=paid),
            replacement_input=dict(first_remittance=received-disposed, opening_cash=cash-paid),
            reason="处置后缺完整年度，分派与贷款利息按权益比例估计",
            user_text=f"以 {annual.year} 实收减已售资产回款估算首年，以 {latest['period']} 集团现金减银行贷款及期后派息估算期初净现金。"
                      + facts["assumption"], source=" ".join(facts["sources"]), as_of=facts["published"],
            affected=["默认回款", "期初净现金", "三情景现值"])]
    except (DataUnavailable, ValueError, KeyError, TypeError) as error:
        data["error"] = f"权益法估值暂停：{error}"
        panel["notes"].append(data["error"])
    return panel


def defaults(tier, scenario):
    if tier.get("error") or "residual" not in tier:
        raise ValueError(tier.get("error") or "缺少权益法持股及回款依据")
    policy = tier["policy"]
    return dict(first_remittance=tier["residual"]/HUNDRED_MILLION,
                remittance_growth=policy["growth"][scenario],
                extra_investment=policy["extra_investment"],
                opening_cash=tier["opening_cash"]/HUNDRED_MILLION), dict(
        first_remittance=f'年度回款 {tier["received"]/1e8:g} 亿扣已退出项目 {tier["disposed"]/1e8:g} 亿。'
                         + tier["facts"]["assumption"],
        remittance_growth=policy["reason"], extra_investment=policy["reason"],
        opening_cash=f'{tier["latest"]["period"]} 存款及现金减银行贷款，扣截至报价日已列明的期后派息。')


def project(history, scenario, driver, years, tier):
    d = driver.drivers
    shares = tier["shares"]
    growth = d["remittance_growth"]
    calls = d["extra_investment"]
    calls = calls if isinstance(calls, list) else [calls] * years
    if (len(calls) != years or growth <= -1 or d["first_remittance"] < 0 or min(calls) < 0 or
            not all(isfinite(x) for x in [growth, d["first_remittance"], d["opening_cash"], *calls])):
        raise ValueError("回款参数无效，增速须大于 -100%，首年回款与追加投入不能为负")
    schedule, rows = [], []
    for i, call in enumerate(calls):
        period = anniversary_period(history.current_price_date, i+1)
        amount = d["first_remittance"] * (1+growth)**i
        flow = (amount - call) * HUNDRED_MILLION
        schedule.append(dict(**period, remittance=amount, extra_investment=call, cash_per_share=flow/shares))
        rows.append(ProjectionYear(period["year"], None, None, None, None, None, flow, shares, None))
    bridge = dict(profile="holding", operating_path=schedule, valuation_date=str(history.current_price_date),
                  balance_reference_date=tier["latest"]["period"],
                  opening_cash_per_share=d["opening_cash"] * HUNDRED_MILLION / shares,
                  next_cash_per_share=amount * (1+growth) * HUNDRED_MILLION / shares)
    return Projection(scenario, driver.label, rows, d, bridge=bridge, perpetual_growth=growth,
                      cash_flow_basis="fcfe", terminal_mode="perpetual", warnings=[tier["facts"]["assumption"]])


def card_for(bundle, projections, hurdle):
    data = bundle.industry["tier2"]
    facts, latest = data["facts"], data["latest"]
    currency = bundle.target.company.financial_currency
    from .valuation import price_for_hurdle
    cash, remaining, cases = {}, {}, {}
    for s, p in projections.items():
        cash[s] = p.bridge["opening_cash_per_share"]
        ex_cash = replace(p, bridge=dict(p.bridge, opening_cash_per_share=0))
        remaining[s] = price_for_hurdle(ex_cash, hurdle)
        row = p.bridge["operating_path"][0]
        cases[s] = (f"期初净现金每股 {cash[s]:.2f} {currency}，首年回款 {row['remittance']:g} 亿，"
                    f"当年另投 {row['extra_investment']:g} 亿。此后回款每年增长 {p.perpetual_growth:.2%}。")
    latest_year = bundle.target.latest
    description = (f"持有项目股权，按实际回款估值。{latest_year.year} 年经营净现金 {latest_year.cfo/1e8:.2f} 亿"
                   f"加收到股息 {latest_year.investment_income_cash/1e8:.2f} 亿，扣已退出项目约 {data['disposed']/1e8:.2f} 亿，"
                   f"余 {data['residual']/1e8:.2f} 亿 {currency}。{latest['period']} 净现金 {data['balance_cash']/1e8:.2f} 亿，"
                   f"扣期后派息 {data['paid']/1e8:.2f} 亿。{facts['assumption']}")
    parts = [dict(label="期初净现金", values=cash, basis="仅计一次"),
             dict(label="剩余持股回款现值", values=remaining, basis="不另加应占利润或已售资产")]
    from .model_specs import LABELS
    controls = [dict(key=k, label=LABELS[k], reference=v)
                for k, v in bundle.driver_model["scenarios"]["base"]["calibration"].items()]
    required = bundle.valuations["base"].implied_growth
    if required is not None:
        description += f" 按基准回款与注资计划，以 {hurdle:.1%} 折现，现价要求此后每年净回款增长 {required:.2%}。"
    return dict(description=description, parts=parts, scenarios=cases, controls=controls, sources=facts["sources"],
                reconciliation=reconciliation(bundle.target, data))


def reconciliation(history, data):
    def row(label, *values):
        return [label, *[f"{v/1e8:.2f}" if v is not None else "—" for v in values]]
    latest = data["latest"]
    fy = history.latest
    prior = json.loads(fy.sources["equity_method"])
    return [row("归母利润", fy.net_income, latest["profit"]),
            row("其中应占合营利润", prior["joint"], latest["joint"]),
            row("其中应占联营利润", prior["associate"], latest["associate"]),
            row("出售收益（不外推）", prior["disposal_gain"], latest["disposal_gain"]),
            row("经营净现金", fy.cfo, latest.get("cfo")),
            row("投资活动收到股息", fy.investment_income_cash, latest.get("received")),
            row("存款及现金", prior["cash"], latest["cash"]),
            row("短期银行贷款", prior["short_loan"], latest["short_loan"]),
            row("长期银行贷款", prior["long_loan"], latest["long_loan"])]
