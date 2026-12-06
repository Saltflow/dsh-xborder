"""Manual CLI and auditable artifacts for fixed-allocation portfolio replay."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

from .portfolio import replay
from .portfolio_data import PORTFOLIO, SECURITIES, configure_portfolio, Ineligible, dates, digest, number, probe
from .portfolio_tax import performance


def unavailable(label, start, end, reason):
    return dict(summary=dict(label=label, status="不可评价", start=start, end=end, reason=reason,
                             cagr=None, mdd=None, calmar=None, final_assets=None, withdrawals=None,
                             investor_xirr=None, risk_counts=None), daily=[], fills=[], events=[], positions=[])


def anchor(bundle, year):
    indexed = {row["date"]: row for row in bundle.get("days", [])}
    for day in dates(f"{year}-07-01", f"{year}-07-07"):
        quotes = indexed.get(day, {}).get("quotes", {})
        if not SECURITIES.keys() <= quotes.keys():
            missing = [f"{SECURITIES[s]['market']}/{s}" for s in SECURITIES if s not in quotes]
            raise Ineligible(f"{day}/normalized_input: 缺规范化记录 {','.join(missing)}；需先转换原始资料，不能把未传输入称为市场休市")
        if any(q.get("state") == "open" for q in quotes.values()):
            return day
    raise Ineligible(f"{year}: 缺六月末后首个交易日的日历证据")


def benchmark(bundle, start, end):
    """45% CSI300 total return + 55% HSCEI total return, CNY, quarterly reset.

Gross, non-investable opportunity-cost index; no invented dividends/taxes or
permanent-loss counts. Source values must explicitly be total-return levels.
"""
    data = bundle.get("benchmark", {})
    if data.get("basis") != "gross_total_return" or not data.get("source"):
        raise Ineligible("缺沪深300全收益/恒生国企总回报及汇率来源")
    if data.get("from", "9999") > start or data.get("through", "") < end:
        raise Ineligible(f"H/10072.00/恒生国企总回报: 官方公开序列仅{data.get('from')}至{data.get('through')}，缺{start}起历史；A/H市场混合基准不可计算")
    rows = [r for r in data.get("days", []) if start <= r["date"] <= end]
    if [r["date"] for r in rows] != list(dates(start, end)):
        raise Ineligible("市场基准日历缺失或重复")
    result, units, previous, last_quarter = [], None, None, None
    for row in rows:
        for field in ("a_tri", "h_tri", "h_fx"):
            number(row.get(field), field, positive=True)
        prices = [row["a_tri"], row["h_tri"] * row["h_fx"]]
        quarter = (row["date"][:4], (int(row["date"][5:7]) - 1) // 3)
        if units is None:
            units = [.45 / prices[0], .55 / prices[1]]
        elif quarter != last_quarter and row["date"] != end:
            value = sum(u * p for u, p in zip(units, previous))
            units = [.45 * value / previous[0], .55 * value / previous[1]]
        result.append(dict(date=row["date"], nav=sum(u * p for u, p in zip(units, prices))))
        previous, last_quarter = prices, quarter
    return dict(summary=dict(label="市场混合基准（税前不可投资指数）", status="已测（描述性）", start=start, end=end,
                             weights=dict(A=.45, H=.55), **performance(result, start=start), risk_counts=None,
                             withdrawals=None, final_assets=None), daily=result, fills=[], positions=[], events=[])


def evaluate(bundle, windows=None):
    from .portfolio_history import target_comparison
    results = {}
    for year in range(2015, 2020) if windows is None else windows:
        try:
            start, end = anchor(bundle, year), anchor(bundle, year + 7)
        except (Ineligible, KeyError, TypeError, ValueError) as exc:
            for mode in ("fixed", "equal", "market"):
                results[f"{year}-{year+7}-{mode}"] = unavailable(mode, f"{year}-07", f"{year+7}-07", str(exc))
            continue
        try:
            target, curve = target_comparison(bundle, start, end)
        except (Ineligible, KeyError, ValueError) as exc:
            target, curve = dict(target_cagr=None, target_reason=str(exc)), []
        for mode in ("fixed", "equal", "market"):
            try:
                if mode == "market":
                    value = benchmark(bundle, start, end)
                else:
                    weights = {s: 1 / len(SECURITIES) for s in SECURITIES} if mode == "equal" else None
                    value = replay(bundle, start, end, weights)
                    value["summary"]["label"] = "同池等权历史回测" if mode == "equal" else "固定配比历史回测"
                results[f"{year}-{year+7}-{mode}"] = value
            except (Ineligible, KeyError, TypeError, ValueError, OverflowError) as exc:
                results[f"{year}-{year+7}-{mode}"] = unavailable(mode, start, end, f"{type(exc).__name__}: {exc}")
            result = results[f"{year}-{year+7}-{mode}"]
            result["summary"].update(target)
            cagr, hurdle = result["summary"].get("cagr"), target.get("target_cagr")
            result["summary"].update(excess_cagr=cagr - hurdle if cagr is not None and hurdle is not None else None,
                                     target_achieved=cagr >= hurdle if cagr is not None and hurdle is not None else None)
            target_days = {r["date"]: r for r in curve}
            for row in result["daily"]:
                row.update(target_days.get(row["date"], {}))
    return results


def write_results(results, output, manifest, evidence_gaps=None):
    root = Path(output)
    root.mkdir(parents=True, exist_ok=True)
    (root / "portfolio_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    summaries = {name: value["summary"] for name, value in results.items()}
    (root / "portfolio_comparison.json").write_text(json.dumps(summaries, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    gaps = evidence_gaps or []
    with (root / "evidence_gaps.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        fields = ["level", "market", "symbol", "field", "date", "detail"]
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        writer.writerows(gaps)
    files = {"daily": "nav_daily.csv", "fills": "orders_fills.csv", "positions": "positions_cash.csv", "events": "risk_events.csv"}
    for name, value in results.items():
        target = root / name
        target.mkdir(exist_ok=True)
        for key, filename in files.items():
            rows = value[key]
            # Overwrite even unavailable artifacts: do not retain an earlier successful run.
            with (target / filename).open("w", newline="", encoding="utf-8-sig") as stream:
                if rows:
                    fields = list(dict.fromkeys(k for r in rows for k in r))
                    writer = csv.DictWriter(stream, fields)
                    writer.writeheader()
                    writer.writerows(rows)
    lines = ["# 固定配比历史回测", "", f"组合：{PORTFOLIO['name']}；{PORTFOLIO['description']}。",
             "固定配比研究不设集中度约束；目标权重见 portfolio_manifest.json，实际漂移另见日表。",
             f"无估值筛选、无优化、无杠杆；零收益现金。初始{PORTFOLIO['initial_capital']:,.2f}元包含费用。",
             f"股息到账后预留税款及{PORTFOLIO['dividend_withdrawal_fraction']:.2%}提款额，下一年首个可提款交易日提取；其余于季度复核再投资。",
             "净值按提款注销份额；期末按市值计价，不强制清仓。市场指数是税前机会成本，不是可投资净收益。",
             "十四年窗口不可做；以下各项只报告已有证据。程序测试不是实际资料验收。", "",
             "| 窗口/对照 | 状态 | 年化 | 最大回撤 | 卡玛 | 累计提款 | 期末资产 | 目标年化 | 达标 |", "|---|---|---:|---:|---:|---:|---:|---:|---|"]
    for name, value in summaries.items():
        def fmt(key):
            item = value.get(key)
            if item is None:
                return "不可评价"
            if key in {"cagr", "mdd", "target_cagr"}:
                return f"{item:.2%}"
            return f"{item:,.2f}" if key in {"withdrawals", "final_assets"} else f"{item:.3f}"
        achieved = "不可评价" if value.get("target_achieved") is None else ("是" if value["target_achieved"] else "否")
        lines.append(f"| {name} | {value['status']} | {fmt('cagr')} | {fmt('mdd')} | {fmt('calmar')} | {fmt('withdrawals')} | {fmt('final_assets')} | {fmt('target_cagr')} | {achieved} |")
    lines += ["", "金额单位：人民币元。", "", "| 窗口/对照 | 被迫卖出 | 退市 | 批次财富损失60% | 账户回撤50% |", "|---|---:|---:|---:|---:|"]
    for name, value in summaries.items():
        risk = value.get("risk_counts")
        if risk is not None:
            lines.append(f"| {name} | {risk['forced_sale']} | {risk['delisting']} | {risk['impairment_60']} | {risk['drawdown_50']} |")
    lines += ["", "## 缺口与风险"]
    for name, value in summaries.items():
        lines.append(f"- {name}: {value.get('reason') or value.get('risk_counts') or '指数不计算持仓永久损失次数'}")
    lines += ["", "账户目标为中债官方10年国债年率＋400BP，按此前已公布值复合；不是现金利息或可投资国债指数。",
              "条件回测使用真实历史报价及列明假设，不代表历史实盘复原；风险次数也仅对应列明的条件场景。",
              "全部沿用、推定及具体市场缺口见[evidence_gaps.csv](evidence_gaps.csv)。"]
    for gap in gaps:
        if gap["level"] in {"assumed", "unavailable"} and "date" not in gap:
            lines.append(f"- {gap['market']}/{gap['symbol']}/{gap['field']}: {gap['detail']}")
    if manifest.get("data_audit"):
        lines.append(f"原始资料来源、覆盖范围及具体缺口：[data_audit.json]({manifest['data_audit']})。")
    (root / "portfolio_review.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="固定配比历史回测；不接估值或优化")
    parser.add_argument("--portfolio-config", type=Path, help="组合 YAML；优先于 XBORDER_PORTFOLIO_CONFIG，否则使用示例组合")
    parser.add_argument("--input", type=Path, help="已核验的规范化日度JSON；无输入时只生成缺口报告")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--probe", action="store_true", help="手动抓取配置证券的原始候选数据，不自动认证")
    parser.add_argument("--raw", type=Path, help="将已有原始抓取目录转换为条件回测输入")
    parser.add_argument("--max-stale-sessions", type=int, default=60)
    args = parser.parse_args()
    try:
        configure_portfolio(args.portfolio_config)
    except Ineligible as exc:
        parser.error(str(exc))
    if args.input and (args.raw or args.probe):
        parser.error("--input cannot be combined with --raw/--probe")
    if args.max_stale_sessions < 1:
        parser.error("max stale sessions must be positive")
    audit = probe(args.out / "raw") if args.probe else None
    if args.raw or args.probe:
        from .portfolio_history import build_bundle
        bundle = build_bundle(args.raw or args.out / "raw", args.out, max_stale=args.max_stale_sessions)
    else:
        bundle = json.loads(args.input.read_text(encoding="utf-8")) if args.input else {}
    results = evaluate(bundle)
    manifest = dict(label="固定配比历史回测", securities=SECURITIES, initial_capital=PORTFOLIO["initial_capital"],
                    portfolio_config=PORTFOLIO, portfolio_config_sha256=digest(PORTFOLIO),
                    concentration_limits=False, valuation_filter=False, optimizer=False,
                    benchmark_weights=dict(A=.45, H=.55), input_sha256=digest(bundle), input_file=str(args.input) if args.input else None,
                    engine_sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path(__file__).parent.glob("portfolio*.py"))},
                    assumptions=dict(commission_each_side=.001, cash_return=0., dividend_withdrawal_fraction=PORTFOLIO["dividend_withdrawal_fraction"], reinvestment="quarterly", withdrawal="next_year_first_transferable_day"),
                    data_audit="raw/data_audit.json" if audit or (args.out / "raw/data_audit.json").exists() else None,
                    note="当前指定池的条件历史回测；离线测试不等于真实资料验收")
    manifest.update(raw_directory=str(args.raw) if args.raw else None, max_stale_sessions=args.max_stale_sessions,
                    normalized_input="normalized_bundle.json" if args.raw or args.probe else str(args.input),
                    evidence_levels=sorted({g["level"] for g in bundle.get("evidence_gaps", [])}))
    write_results(results, args.out, manifest, bundle.get("evidence_gaps"))
    passed = sum(v["summary"]["cagr"] is not None for v in results.values())
    print(f"{PORTFOLIO['name']}：{PORTFOLIO['description']}。{args.out}: {passed}/{len(results)} 项已计算，条件假设与未完成项见报告")
    return 0 if passed == len(results) else 2


if __name__ == "__main__":
    raise SystemExit(main())
