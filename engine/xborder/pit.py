"""Point-in-time evidence gate around the existing valuation engine.

This is a retrospective use of today's model, not a historical model forecast.
No current repository, industry cache, FX table or event file is consulted.
"""
from __future__ import annotations

import hashlib
import math
from copy import deepcopy
from dataclasses import asdict
from datetime import date, datetime, time, timezone
from pathlib import Path
from statistics import mean
from zoneinfo import ZoneInfo

from .config import Settings
from .models import Company, CompanyHistory, FiscalYear
from .pit_models import reconstruction_gaps, select_model
from .portfolio_data import Ineligible, digest
from .valuation import evaluate

ANNUAL_FIELDS = ("revenue", "net_income", "equity", "shares", "cfo", "capex", "cash", "debt", "dps")
RECONSTRUCTED = "历史重建"
RECONSTRUCTION_NOTE = "使用当前可得的重述值，非当时原始版本"


def timestamp(value):
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise Ineligible("披露时点必须带时区；未知时点不得默认已公开")
    return parsed.astimezone(timezone.utc)


def cutoff(anchor):
    return datetime.combine(date.fromisoformat(anchor), time.max, ZoneInfo("Asia/Shanghai"))


def finite(value):
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def select_snapshot(bundle, anchor, root):
    """Choose the latest *available version*, not today's revised fiscal series."""
    level = bundle.get("evidence_level", "严格PIT")
    if level not in {"严格PIT", RECONSTRUCTED}:
        raise Ineligible("未知证据模式")
    limit, selected, rejected, gaps, model_gaps = cutoff(anchor), {}, [], [], []
    for row in bundle.get("records", []):
        key = (row.get("kind"), row.get("period_end") if row.get("kind") == "annual" else None)
        try:
            known = timestamp(row["known_at"])
            if known > limit or row["effective_date"] > anchor:
                rejected.append(dict(key=key, reason="after_cutoff", known_at=row["known_at"]))
                continue
            source = bundle.get("sources", {}).get(row["source"], {})
            market_series = key[0] in {"price", "fx"} and source.get("basis") == "historical_market_observations"
            reconstructed = level == RECONSTRUCTED and source.get("basis") == "current_restated_series"
            if (source.get("basis") != "original_publication" and not market_series and not reconstructed) or not source.get("url"):
                raise Ineligible("缺原始披露版本证据；当前重述表不能认证PIT")
            if not market_series and not reconstructed and timestamp(source["published_at"]) > known:
                raise Ineligible("记录时点早于其来源披露时点")
            path = (Path(root) / source["artifact"]).resolve()
            if hashlib.sha256(path.read_bytes()).hexdigest() != source["sha256"]:
                raise Ineligible("来源正文SHA-256不符")
            if key not in selected or known > timestamp(selected[key]["known_at"]):
                selected[key] = deepcopy(row)
            elif known == timestamp(selected[key]["known_at"]) and row != selected[key]:
                raise Ineligible("同一时点存在冲突版本")
        except (KeyError, ValueError, TypeError, OSError) as exc:
            (model_gaps if key[0] == "panel" else gaps).append(f"{key}: {exc}")
    annual = sorted((r for (kind, _), r in selected.items() if kind == "annual"), key=lambda r: r["period_end"])[-5:]
    if len(annual) != 5:
        gaps.append(f"annual: 只有{len(annual)}个已披露年度，需要连续5个完整年度")
        gaps.append("annual: 五年三表待核字段 " + ','.join(ANNUAL_FIELDS))
    elif [int(r["period_end"][:4]) for r in annual] != list(range(int(annual[-1]["period_end"][:4])-4, int(annual[-1]["period_end"][:4])+1)):
        gaps.append("annual: 五个完整年度不连续")
    if annual and (date.fromisoformat(anchor)-date.fromisoformat(annual[-1]["period_end"])).days > 550:
        gaps.append("annual: 最新财年距锚点超过550日；不能将旧五年摘要用于后续滚动锚点")
    for row in annual:
        if (level == RECONSTRUCTED and bundle['sources'][row['source']].get('basis') == 'current_restated_series'
                and set(row.get('statements', [])) != {'income', 'balance', 'cashflow'}):
            gaps.append(f"annual/{row['period_end']}: 历史重建仍须完整三表：income,balance,cashflow")
        if row.get("period_start") != row["period_end"][:4] + "-01-01" or not row["period_end"].endswith("-12-31"):
            gaps.append(f"annual/{row['period_end']}: 本轮只支持完整日历财年")
        if row["period_end"] > row["effective_date"] or row["effective_date"] > row["known_at"][:10]:
            gaps.append(f"annual/{row['period_end']}: 财年/生效/披露顺序无效")
        missing = [f for f in ANNUAL_FIELDS if not finite(row.get("value", {}).get(f))]
        if missing:
            gaps.append(f"annual/{row['period_end']}: 缺字段 {','.join(missing)}")
    single = {kind: r for (kind, _), r in selected.items() if kind != "annual"}
    for kind in ("identity", "price", "fx", "shares", "industry"):
        if kind not in single:
            gaps.append(f"{kind}: 缺锚点之前可用的原始证据")
    for kind in ("price", "fx", "shares"):
        if kind not in single:
            continue
        value = single[kind]["value"]
        if not finite(value) or value <= 0:
            gaps.append(f"{kind}: 必须为有限正值")
        if kind != "shares" and (date.fromisoformat(anchor)-date.fromisoformat(single[kind]["effective_date"])).days > 10:
            gaps.append(f"{kind}: 观察值距锚点超过10个日历日")
        period_end_basis = level == RECONSTRUCTED and single[kind].get("basis") == "period_end_shares"
        if kind == 'shares' and period_end_basis:
            end = single[kind].get('period_end')
            annual_shares = next((r['value'].get('shares') for r in annual if r['period_end'] == end), None)
            if not finite(annual_shares) or not finite(value) or not math.isclose(value, annual_shares, rel_tol=1e-9):
                gaps.append('shares: 期末股本必须对应已选年度的同一股数，不能暗用其他期间股本')
        if kind == "shares" and not period_end_basis and single[kind].get("coverage_through", "") < anchor:
            gaps.append("shares: 未核实股本变动记录覆盖至锚点，不能把旧年末股本当作当时股本")
    if single.get("price", {}).get("basis") != "unadjusted_close":
        gaps.append("price: 必须提供未复权收盘价")
    return dict(anchor=anchor, evidence_level=level, annual=annual, current=single, excluded=rejected, gaps=gaps, model_gaps=model_gaps,
                source_ids=sorted({r["source"] for r in [*annual, *single.values()]}))


def value_snapshot(bundle, anchor, root):
    snapshot = select_snapshot(bundle, anchor, root)
    result = dict(symbol=bundle["symbol"], anchor=anchor, status="不可评价", profile=None,
                  price_7=None, price=None, implied_return=None, scenarios={}, gaps=snapshot["gaps"],
                  snapshot=snapshot, snapshot_sha256=digest(snapshot), methodology="当前模型对历史可得资料的回放，非当年的真实预测")
    result.update(evidence_level=snapshot["evidence_level"],
                  evidence_note=RECONSTRUCTION_NOTE if snapshot["evidence_level"] == RECONSTRUCTED else "原始披露版本截断")
    current = snapshot["current"]
    result["profile"] = current.get("industry", {}).get("value")
    result["price"] = current.get("price", {}).get("value")
    result["currency"] = current.get("identity", {}).get("value", {}).get("price_currency")
    intended, model_gaps = reconstruction_gaps(snapshot)
    result.update(model_requested=intended, model_used=None, model_kind=None,
                  downgrade_reason="；".join(model_gaps) or None, model_attempts=[],
                  collection_notes=bundle.get("collection_notes", {}).get(anchor, []))
    if not result["profile"]:
        result["model_requested"] = "unverified_industry"
        result["downgrade_reason"] = "缺历史行业证据，专用模型未判定；statement代理也须先通过五年三表资格"
    if snapshot["gaps"]:
        return result
    try:
        identity, industry = current["identity"]["value"], current["industry"]["value"]
        company = Company(**identity, sector=industry["sector"], subsector=industry["subsector"], description=industry["description"])
        if company.key != bundle["symbol"]:
            raise Ineligible("证券身份与输入标的不符")
        if company.identity_metadata:
            raise Ineligible("identity_metadata不可暗载当前模型参数；需单独PIT证据")
        if any(r.get("currency") != company.financial_currency or r["value"]["shares"] <= 0 for r in snapshot["annual"]):
            raise Ineligible("年度财报币或股本口径无效")
        years = [FiscalYear(year=int(r["period_end"][:4]), period_end=date.fromisoformat(r["period_end"]),
                            currency=company.financial_currency, filing_date=timestamp(r["known_at"]).date(),
                            **{k: v for k, v in r["value"].items() if k in ANNUAL_FIELDS or k in {"depreciation", "investment_income_cash", "total_equity"}}) for r in snapshot["annual"]]
        fx, price = current["fx"]["value"], current["price"]["value"]
        if current["fx"].get("pair") != [company.price_currency, company.financial_currency]:
            raise Ineligible("fx: 必须为每单位报价币对应财报币")
        history = CompanyHistory(company, years, {}, price, date.fromisoformat(anchor), price*fx, fx, current["shares"]["value"])
        settings = Settings(history_years=5, offline=True)
        history, assumptions, panel, model, selection = select_model(history, snapshot, settings)
        result.update(selection)
        if not model or model.get("status") != "ok":
            raise Ineligible((model or {}).get("reason") or "通用代理关键输入仍不足")
        valuations = evaluate(history, assumptions, settings, model, industry_panel=panel)
        if set(valuations) != {"low", "base", "high"}:
            raise Ineligible(model.get("valuation_error") or "三情景未全部成立")
        result.update(status="已测（PIT历史回放）", model=model["profile"], assumptions=asdict(assumptions),
                      price_7=valuations["base"].hurdle_prices_quote[.07], implied_return=valuations["base"].implied_discount_rate,
                      scenarios={s: dict(price_7=v.hurdle_prices_quote[.07], implied_return=v.implied_discount_rate,
                                         cash_flow_basis=v.projection.cash_flow_basis, warnings=v.warnings,
                                         projection=asdict(v.projection)) for s, v in valuations.items()})
        if snapshot["evidence_level"] == RECONSTRUCTED:
            result["status"] = "已测（历史重建）"
        if result["implied_return"] is None:
            result["gaps"].append("反解无单值；7%价格可独立展示，误差统计不可用")
        if valuations["base"].projection.cash_flow_basis not in {"dps", "fcfe"}:
            result["gaps"].append("隐含值是企业现金流折现率，不是股东预期收益；不参与收益误差统计")
            result["implied_return"] = None
    except (ValueError, KeyError, TypeError, ZeroDivisionError) as exc:
        result["gaps"].append(f"model: {exc}")
    return result


def comparison(valuation, actual, horizon):
    expected = valuation.get("implied_return")
    realized = actual.get("cagr") if actual.get("status") in {"observed", "conditional"} else None
    valid = finite(expected) and finite(realized) and actual.get("currency") == valuation.get("currency")
    return dict(symbol=valuation["symbol"], anchor=valuation["anchor"], horizon=horizon,
                model_used=valuation.get("model_used"), model_kind=valuation.get("model_kind"),
                downgrade_reason=valuation.get("downgrade_reason"), valuation_status=valuation.get("status"),
                evidence_level=valuation.get("evidence_level", "严格PIT"), evidence_note=valuation.get("evidence_note"),
                profile=valuation.get("profile"), price_7=valuation.get("price_7"), price=valuation.get("price"),
                implied_return=expected, realized_cagr=realized, error_pp=100*(expected-realized) if valid else None,
                status="已测（条件对照）" if valid else "不可评价", actual=actual, gaps=valuation.get("gaps", []))


def weighted_implied(valuations, weights, anchor):
    if abs(sum(weights.values())-1) > 1e-10:
        raise Ineligible("权重不等于100%")
    values = {v["symbol"]: v for v in valuations if v["anchor"] == anchor}
    missing = [s for s in weights if s not in values or not finite(values[s].get("implied_return"))]
    if missing:
        return dict(status="不可评价", implied_return=None, missing=missing, note="不对剩余证券重新归一化",
                    model_used={s: values.get(s, {}).get("model_used") for s in weights})
    return dict(status="已测（描述性）", implied_return=sum(weights[s]*values[s]["implied_return"] for s in weights),
                note="单票隐含收益的静态加权值，不是再平衡组合IRR；币种风险及费用另列",
                model_used={s: values[s].get("model_used") for s in weights})


def realized_return(series, anchor, end, root):
    """Separate ex-post vendor total-return levels; never valuation inputs."""
    try:
        source = series["source"]
        if not source.get("url") or source.get("basis") != "vendor_dividend_split_adjusted":
            raise Ineligible("缺明确含股息/拆股的总回报序列来源")
        if hashlib.sha256((Path(root)/source["artifact"]).read_bytes()).hexdigest() != source["sha256"]:
            raise Ineligible("实现回报来源摘要不符")
        levels = series["levels"]
        if end > max(levels):
            raise Ineligible(f"观察期未成熟或缺终点：需要{end}，仅有{max(levels)}")
        start_day = max(d for d in levels if d <= anchor)
        end_day = max(d for d in levels if d <= end)
        if any((date.fromisoformat(x)-date.fromisoformat(y)).days > 7 for x,y in ((anchor,start_day),(end,end_day))):
            raise Ineligible("起止行情超过7日未更新")
        first, last = levels[start_day], levels[end_day]
        if not finite(first) or not finite(last) or first <= 0 or last <= 0 or end_day <= start_day:
            raise Ineligible("总回报起止值无效")
        years = (date.fromisoformat(end_day)-date.fromisoformat(start_day)).days/365.25
        return dict(status="conditional", start=start_day, end=end_day, years=years, cagr=(last/first)**(1/years)-1,
                    currency=series["currency"], basis="来源复权总回报代理；税前、无交易费；非账户净收益", source=source)
    except (KeyError, ValueError, TypeError, OSError) as exc:
        return dict(status="不可评价", cagr=None, reason=str(exc))


def statistics(rows):
    pairs = [(r["implied_return"], r["realized_cagr"]) for r in rows if finite(r.get("error_pp"))]
    errors = [100*(x-y) for x, y in pairs]
    rho = None
    if len(pairs) > 1:
        def ranks(values):
            return [1+sum(w < v for w in values)+(sum(w == v for w in values)-1)/2 for v in values]
        x, y = ranks([p[0] for p in pairs]), ranks([p[1] for p in pairs])
        mx, my = mean(x), mean(y)
        denominator = math.sqrt(sum((v-mx)**2 for v in x)*sum((v-my)**2 for v in y))
        if denominator:
            rho = sum((a-mx)*(b-my) for a,b in zip(x,y))/denominator
    return dict(rows=len(rows), n=len(errors), mae_pp=mean(map(abs,errors)) if errors else None,
                hit_3pp=mean(abs(e) <= 3+1e-10 for e in errors) if errors else None,
                bias_pp=mean(errors) if errors else None, spearman=rho,
                note="按观察期限分别汇总；重叠锚点不视为独立样本")


def grouped_statistics(rows):
    return {model: statistics([r for r in rows if (r.get("model_used") or "unavailable") == model])
            for model in sorted({r.get("model_used") or "unavailable" for r in rows})}
