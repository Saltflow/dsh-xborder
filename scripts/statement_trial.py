"""Opt-in statement experiment. Takes a frozen report. No providers, cache or live routes."""
import argparse
import json
import sys
from copy import deepcopy
from math import isfinite
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))

from xborder.drivers import DriverScenario, _project
from xborder.model_specs import version
from xborder.sales import N, apply_interim, path
from xborder.sales import inputs as sales_inputs
from xborder.usability import hard_reasons
from xborder.valuation import price_for_hurdle
from xborder.workbench import calculate, make_snapshot, restore, trace

# User-approved trial. Nominal incremental sales fade linearly over the existing
# seven years. By year seven only mature growth remains. No price or growth cap.
POLICY = "营业额增量试算 v1 · 2026-12-14 · 研究假设"


def prepare_trial(report, evidence=None):
    recipe = report["workbench"]["recipe"]
    if recipe["model_id"] != "statement":
        raise ValueError("专用模型保持原路")
    bundle = restore(recipe["snapshot"])
    t = bundle.target
    if bundle.industry.get("profile") in ("holding", "bank", "insurance", "insurance_sotp"):
        raise ValueError("金融及权益法业务不按营业额外推")
    old = calculate(deepcopy(recipe))
    if not old.valuations or hard_reasons(t) or old.driver_model.get("profile") != "statement":
        raise ValueError(old.workbench.get("missing") or "原股本或财务校验未通过")
    if bundle.forecast_years != N or (bundle.quality or {}).get("selected_route") in ("statement_proxy", "core_estimate"):
        raise ValueError("只接受常规七年财务代理，保留专用模型的降级原因")
    if evidence:
        apply_interim(t, evidence)
    return bundle, old


def inputs(bundle):
    return sales_inputs(bundle.target, bundle.assumptions)


def run_trial(report, bundle, edits=None):
    """All monetary inputs in reporting currency. Output prices in selected quote currency."""
    params, basis = inputs(bundle)
    recipe = report["workbench"]["recipe"]
    t = bundle.target
    rev, ni = t.ttm_revenue, t.ttm_net_income
    rates = recipe["hurdles"]
    cases = {}
    if not set(edits or {}) <= params.keys():
        raise ValueError("未知情景")
    for s, (delta, margin, roe) in params.items():
        edit = (edits or {}).get(s, {})
        if not edit.keys() <= {"target", "margin", "roe", "g"}:
            raise ValueError("未知参数")
        g = edit.get("g", 0.0)
        mature, ret = edit.get("margin", margin), edit.get("roe", roe)
        if any(isinstance(x,bool) or not isinstance(x,(float,int)) or not isfinite(x) for x in edit.values()):
            raise ValueError("手工输入须为有限数字")
        if not isfinite(ret) or ret <= 0:
            raise ValueError("再投资回报率须为正")
        args = dict(default_increment=delta, margin=mature, roe=ret, g=g, edits=edit)
        try:
            growth, margins = path(rev, ni / rev, delta, mature, g, edit.get("target"))
            drivers = dict(recipe["parameters"][s], revenue_growth=growth, net_margin=margins,
                           perpetual_growth=g, reinvestment_roe=ret)
            projection = _project(t, "statement", s, DriverScenario(s, drivers, {}),
                                  bundle.assumptions, N, bundle.industry)
            prices = {}
            for rate in rates:
                pv = price_for_hurdle(projection, rate)
                prices[str(rate)] = None if pv is None else pv / t.fx_current
            reason = None
            if None in prices.values():
                reason = ("期末亏损，无法建立稳定期" if projection.years[-1].net_income < 0
                          else "永续增长与再投资回报或指定折现率不相容")
            args.update(first_increment=growth[0] * rev, sales7=projection.years[-1].revenue,
                        prices=prices, year8=projection.bridge["steady_cash_per_share"],
                        trace=trace(projection, rates, t.fx_current),
                        funding=projection.bridge["funding_summary"], drivers=drivers, reason=reason)
        except ValueError as exc:
            args.update(prices={str(r): None for r in rates}, reason=str(exc))
        cases[s] = args
    return dict(policy=POLICY, snapshot=recipe["snapshot"]["id"], symbol=t.company.key,
                snapshot_version=recipe["model_version"], model_version=version(), quality=bundle.quality,
                method=basis, ttm=t.source_notes["ttm_period_end"], currency=t.company.financial_currency,
                quote=t.company.price_currency, date=str(t.current_price_date), fx=t.fx_current,
                start=rev, profit=ni, history=[(y.year,y.revenue,y.net_income,y.roe) for y in t.years],
                evidence=t.source_notes.get("sales_evidence") or t.source_notes.get("ttm_components"),
                cases=cases)


def trial_report(report, bundle, result):
    """Render from the same explicit recipe, keeping the original snapshot intact."""
    from xborder.report import render_report

    cases = result["cases"]
    for key, case in cases.items():
        if "drivers" not in case:
            raise ValueError(f"{key} 缺少经营路径，{case['reason']}")
    recipe = dict(report["workbench"]["recipe"], snapshot=make_snapshot(bundle),
                  parameters={k: c["drivers"] for k, c in cases.items()})
    computed = calculate(recipe)
    labels = {"margin": "成熟净利率", "roe": "再投资回报率", "target": "期末收入", "g": "长期增长"}
    notes = [f"> **独立试算 · {POLICY}**　默认依据如下。{result['method']}",
             "> 超出长期增长的营业额增量从首年至第七年逐年等额减至零。净利率第六年达到设定值。"]
    for key, case in cases.items():
        if computed.workbench["prices"][key] != case["prices"]:
            raise ValueError(f"{key} 出稿与试算价格不一致")
        if case["edits"]:
            fields = "、".join(labels[k] for k in case["edits"])
            notes.append(f"> {computed.valuations[key].label}手工调整了{fields}，实际取值见下表及附录。")
    return "\n".join(notes) + "\n\n" + render_report(computed)



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--edits", type=Path)
    parser.add_argument("--interim", type=Path)
    parser.add_argument("--markdown", type=Path, help="另存试算研报，不写入原研究缓存")
    args = parser.parse_args()
    report = json.loads(args.report.read_bytes())
    bundle, old = prepare_trial(report, json.loads(args.interim.read_bytes()) if args.interim else None)
    edits = json.loads(args.edits.read_bytes()) if args.edits else {}
    result = run_trial(report, bundle, edits)
    if args.markdown:
        text = trial_report(report, bundle, result)
        with args.markdown.open("x", encoding="utf-8") as output:
            output.write(text)
    print(json.dumps(dict(result, before=old.workbench["prices"]), ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
