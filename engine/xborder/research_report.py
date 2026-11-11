"""Render the same research result consumed by the plugin, including gaps."""

import json
from pathlib import Path

from .pipeline import build_bundle
from .research_context import ResearchGap


def mapping(value):
    return value if isinstance(value, dict) else {}


def objects(value):
    return (
        [item for item in value if isinstance(item, dict)]
        if isinstance(value, list)
        else []
    )


def render(result):
    ctx = mapping(result.get("research_context"))
    identity = mapping(ctx.get("identity"))
    listing = mapping(identity.get("listing"))
    lines = [
        f"# {identity.get('canonical_name', '')} 主营业务研究",
        "",
        f"证券：{listing.get('ticker', '—')}；研究日期：{ctx.get('as_of', '—')}；状态：{result['status']}",
        "",
        "## 研究口径",
        "",
        "当前实际业务与待交割交易情景分别计算。经营按所持权益比例建模，不冒充法定合并报表。",
        "",
    ]
    if result.get("error"):
        lines += [
            "## 未完成的研究",
            "",
            f"{result['error']}: {result['message']}",
            "",
            "未生成估值；缺失信息没有用通用模型或零值替代。",
            "",
        ]
    for item in objects(mapping(ctx.get("model_selection")).get("segments")):
        lines.append(
            f"- {item['segment_id']}: {item['model_id']}；证据 {', '.join(item['evidence_ids'])}"
        )
    for title, collection in (
        ("当前业务路径", result.get("scenarios", {})),
        ("待交割交易情景", result.get("pro_forma", {})),
    ):
        if not collection:
            continue
        lines += [
            "",
            f"## {title}",
            "",
            "| 情景 | 5%价格 | 7%价格 | 9%价格 | IRR | 状态 |",
            "|---|---:|---:|---:|---:|---|",
        ]

        def number(v):
            return "—" if v is None else f"{v:.4f}"

        for name, scenario in collection.items():
            prices = scenario["hurdle_prices_quote"]
            lines.append(
                f"| {name} | {number(prices['0.05'])} | {number(prices['0.07'])} | {number(prices['0.09'])} | {number(scenario['irr'])} | {scenario['status']} |"
            )
        for name, scenario in collection.items():
            lines += [
                "",
                f"### {name} 逐年路径",
                "",
                "| 年 | 收入 | 归属利润 | 现金流 | 现金 | 债务 | 权益 | 股数 | EPS | DPS | 资金缺口 |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
            for row in scenario["years"]:
                keys = (
                    "revenue",
                    "net_income",
                    "fcf",
                    "cash",
                    "debt",
                    "equity",
                    "shares",
                    "eps",
                    "dps",
                    "funding_gap",
                )
                lines.append(
                    "| "
                    + str(row["year"])
                    + " | "
                    + " | ".join(number(row[k]) for k in keys)
                    + " |"
                )
    for grid in result.get("sensitivity", []):
        lines += [
            "",
            f"## {grid['segment_id']} 敏感性",
            "",
            f"{grid['basis']}；列：{grid['x']}，行：{grid['y']}；数值为 7% 折现价格。",
            "",
            "| 倍率 | " + " | ".join(str(v) for v in grid["factors"]) + " |",
            "|---|" + "---:|" * len(grid["factors"]),
        ]
        for factor, cells in zip(grid["factors"], grid["cells"]):
            lines.append(
                "| "
                + str(factor)
                + " | "
                + " | ".join(
                    number(c["buy_price"])
                    if c["buy_price"] is not None
                    else c["status"]
                    for c in cells
                )
                + " |"
            )
    for matrix in result.get("transaction_matrix", []):
        lines += [
            "",
            f"## {matrix['transaction_id']} 交割与融资矩阵",
            "",
            matrix["basis"],
            "",
            "| 交割日 | 配套股数 | 配套现金 | EPS 年 | EPS | 7% 价格 | 状态 |",
            "|---|---:|---:|---:|---:|---:|---|",
        ]
        for cell in matrix["cells"]:
            lines.append(
                f"| {cell['close_date']} | {number(cell['placement_shares'])} | {number(cell['placement_cash'])} | {cell.get('eps_year', '—')} | {number(cell['eps'])} | {number(cell['buy_price'])} | {cell['status']} |"
            )
    lines += ["", "## 假设与依据", ""]
    for segment in objects(ctx.get("segments")):
        lines += [f"### {segment.get('id')} · {segment.get('profile', '未识别')}", ""]
        for scenario, paths in mapping(segment.get("paths")).items():
            for key, path in mapping(paths).items():
                if not isinstance(path, dict):
                    continue
                lines.append(
                    f"- {scenario}/{key}：{path.get('values')} {path.get('unit')}；{path.get('basis')}；{path.get('rationale')}；证据 {path.get('evidence_ids')}"
                )
    lines += [
        "",
        "## 重组历史与交易桥",
        "",
        "```json",
        json.dumps(ctx.get("transactions", []), ensure_ascii=False, indent=2),
        "```",
        "",
        "## 来源",
        "",
    ]
    for source in objects(ctx.get("sources")):
        lines.append(
            f"- [{source.get('id')}]({source.get('url')}) · {source.get('published_at')} · {source.get('locator')} · SHA256 {source.get('text_sha256')}"
        )
    lines += ["", "## 限制", ""] + [
        f"- {item}" for item in result.get("limitations", [])
    ]
    return "\n".join(lines) + "\n"


def execute(args):
    if (
        args.set
        or args.driver
        or args.peers
        or args.history_years != 7
        or args.forecast_years != 7
        or args.buy_hurdle != 0.07
        or args.sell_hurdle != 0.05
        or args.sensitivity_hurdle != 0.09
    ):
        raise ResearchGap(
            "context_override",
            "Change the sourced ResearchContext paths; legacy model, horizon and hurdle overrides are not applied to evidence-based reports",
        )
    if not args.research_input:
        raise ResearchGap(
            "research_context_required",
            "报告需要研究上下文；请从 DSH 开始研究，或提供 --research-input 用于离线重放",
        )
    raw = json.loads(Path(args.research_input).read_text(encoding="utf-8"))
    try:
        result = build_bundle(args.company, research_context=raw)
    except (ResearchGap, KeyError, TypeError, AttributeError) as error:
        # An unvalidated model selection must not survive into an unavailable report.
        raw = dict(raw) if isinstance(raw, dict) else {}
        raw.pop("model_selection", None)
        if hasattr(error, "verified_evidence"):
            raw["evidence"] = error.verified_evidence
        for key in ("sources", "evidence", "segments", "transactions"):
            raw[key] = objects(raw.get(key))
        for key in ("identity", "quote", "finance", "opening"):
            raw[key] = mapping(raw.get(key))
        result = {
            "schema_version": 3,
            "status": "unavailable",
            "error": getattr(error, "code", "invalid_context"),
            "message": str(error),
            "research_context": raw,
            "scenarios": {},
            "pro_forma": {},
        }
    out = Path(args.out or "report.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(result), encoding="utf-8")
    if args.json:
        Path(args.json).write_text(
            json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False),
            encoding="utf-8",
        )
    print(f"report: {out}; research_status={result['status']}")
    return 0
