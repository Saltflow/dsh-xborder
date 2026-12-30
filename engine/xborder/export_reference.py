"""Independent, non-trading reference packages. No dependency on checkout docs."""

import json

from . import __version__
from .export import ExportError, _require, _same_json, _unique_object, h2_sections, sha256

SCHEMA = "xborder.reference/1"
KEYS = ("low", "base", "high")
ROUTES = {
    "BRK-B": ("stock", "USD/股", "group_shareholder_return"),
    "508091": ("reit", "CNY/份", "lifecycle_distributions"),
    "520550.SS": ("etf", "CNY/份", "partial_holdings"),
    "588510.SS": ("etf", "CNY/份", "partial_holdings"),
    "518660.SS": ("etf", "CNY/份", "official_nav"),
    "G3B.SI": ("etf", "SGD/份", "sti_distribution"),
}


def _closed(**props):
    return dict(type="object", properties=props, required=list(props), additionalProperties=False)


def reference_schema():
    """Draft 2020-12. Keep the consumer copy in docs identical to this definition."""
    text = dict(type="string", pattern=r"\S")
    day = dict(type="string", format="date")
    stamp = dict(anyOf=[day, dict(type="string", format="date-time")])
    positive = dict(type="number", exclusiveMinimum=0)
    digest = dict(type="string", pattern="^[a-f0-9]{64}$", maxLength=64)
    texts = dict(type="array", minItems=1, items=text)
    sections = dict(type="object", minProperties=1, additionalProperties=False,
                    patternProperties={r"\S": dict(type="integer", minimum=1)})
    source = _closed(url=dict(type="string", pattern=r"^https?://\S+$"), source_date=stamp,
                     date_basis=text, observed=dict(anyOf=[day, dict(type="null")]),
                     sha256=dict(anyOf=[digest, dict(type="null")]), origin=text)
    quality = _closed(grade=dict(const="B"), reference=dict(const=True), reference_basis=text,
                      selected_route=dict(enum=sorted({v[2] for v in ROUTES.values()})),
                      limitations=texts, reject_if=texts, as_of=day,
                      sources=dict(type="array", minItems=1, items=source))
    weight = dict(positive, maximum=1)
    quality["properties"].update(coverage=weight, verified_weight=weight, residual_treatment=text)
    scenario = _closed(price=positive, basis=text, rate=dict(anyOf=[dict(positive, exclusiveMaximum=1),
                                                                   dict(type="null")]))
    artifacts = _closed(raw=_closed(path=dict(const="bundle.json"), sha256=digest),
                        markdown=_closed(path=dict(const="report.md"), sha256=digest, sections=sections))
    root = _closed(schema=dict(const=SCHEMA), product=dict(enum=["stock", "etf", "reit"]),
                   producer_version=text, symbol=dict(enum=list(ROUTES)), name=text, unit=text,
                   currency=dict(enum=["CNY", "USD", "SGD"]), price=dict(anyOf=[positive, dict(type="null")]),
                   quote_as_of=dict(anyOf=[stamp, dict(type="null")]), as_of=day, reference_policy=text,
                   source=dict(enum=["reference-report-1", "etf_metrics"]),
                   meaning=dict(const="仅供研究的参考区间，非买价、卖价或目标价，不构成交易建议。"),
                   quality=quality, scenarios=_closed(**{k: {"$ref": "#/$defs/scenario"} for k in KEYS}),
                   artifacts=artifacts)
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", "$defs": {"scenario": scenario}, **root}


def reference_validator():
    try:
        from jsonschema import Draft202012Validator, FormatChecker
    except ImportError as exc:
        raise RuntimeError("Reference export requires jsonschema[format]") from exc
    checker = FormatChecker()
    if checker.conforms("2026-02-30T00:00:00Z", "date-time"):
        raise RuntimeError("Reference export requires date-time format validation")
    return Draft202012Validator(reference_schema(), format_checker=checker)


def _sources(records, product):
    if product != "etf":
        _require(isinstance(records, list), "参考证据须为列表")
        for i, item in enumerate(records):
            _require(item["sha256"] and item["observed"], "原始证据缺少摘要或观察日")
            yield dict(item, origin=f"quality.sources/{i}")
        return
    _require(isinstance(records, dict), "ETF 参考证据须为对象")
    for key, row in records.items():
        yield from _etf_sources(row, f"quality.sources/{key}")


def _etf_sources(row, path):
    _require(isinstance(row, dict), "ETF 来源结构无效")
    if not ("url" in row or "source" in row):
        for key, child in row.items():
            yield from _etf_sources(child, f"{path}/{key}")
        return
    _require(not row.get("stale") and not row.get("refresh_failed"), "ETF 证据过期或刷新失败")
    reviewed = "reviewed" in row
    yield dict(origin=path, url=row.get("url") or row["source"],
               observed=row.get("observed") or row.get("date"),
               date_basis="核验" if reviewed else "抓取",
               source_date=row["reviewed" if reviewed else "retrieved"],
               sha256=row.get("sha256") if reviewed else row["sha256"])


def _fund(raw, symbol, route, q, text):
    metrics = raw["etf_metrics"]
    _require(raw["schema_version"] == 2 and raw["engine_version"] == __version__
             and metrics["reference"] is True and q["status"] == "qualified"
             and q["reference_basis"] == route and not raw["model_failure"], "ETF 参考身份或状态冲突")
    _require(raw["target"]["name"] in text and all(v in text for v in
             ["reference=true", route, q["as_of"], *q["limitations"], *q["reject_if"]]), "ETF 报告披露不一致")
    sources = q["sources"]
    evidence = q["evidence"]
    calc = evidence["calculation"]
    rows = metrics["scenarios"]
    if route == "partial_holdings":
        from .etf_lookthrough import reference_fields

        fields = reference_fields(evidence["inputs"], calc)
        if raw["target"]["current_price"] is None:
            notes = raw["target"]["source_notes"]
            _require(notes.get("quote_unavailable") and "暂停现价比较" in notes["price"], "缺报价证据")
            fields["limitations"] = [notes["price"], *fields["limitations"]]
        _require(all(_same_json(q[k], v) for k, v in fields.items()), "持仓参考披露与原始记录不符")
        _require({"fees", "reports", "portfolio", "components"} <= sources.keys()
                 and sources["components"] and metrics["fund_code"] == symbol[:6]
                 and _same_json(rows, calc["scenarios"]) and q["coverage"] == calc["coverage"]
                 and q["verified_weight"] == calc["verified_weight"]
                 and 0 < q["verified_weight"] <= q["coverage"] <= 1
                 and q["residual_treatment"] in text, "持仓证据与计价结果冲突")
    elif route == "official_nav":
        from datetime import date
        from types import SimpleNamespace
        from .etf_reference import GOLD_POLICY, gold, gold_values, ERRORS

        inputs = evidence["inputs"]
        _require(raw.get("valuation_status") == q.get("valuation_status") == gold.NAV_STATUS
                 and q["reason"] == gold.NAV_ONLY and gold.NAV_ONLY in q["limitations"]
                 and evidence["policy"] == GOLD_POLICY and GOLD_POLICY in text
                 and set(metrics) == {"reference", "scenarios"}, "黄金不估值标记或净值参考披露冲突")
        _require(inputs["date"] == q["as_of"] == raw["target"]["current_price_date"]
                 and inputs["price"] == raw["target"]["current_price"]
                 and all(_same_json(v, inputs[k]) for k, v in sources.items()), "黄金报价或来源冲突")
        expected = {}
        try:
            target = SimpleNamespace(company=gold.company(), current_price_date=date.fromisoformat(inputs["date"]),
                                     current_price=inputs["price"])
            shocks = gold_values(target, inputs, expected)
        except ERRORS as exc:
            raise ExportError("error", "validation_error", f"黄金净值证据无效，{exc}") from exc
        _require({"identity", "quote_source", "nav_source", "gold_source"} == sources.keys()
                 and _same_json(calc, expected) and _same_json(rows, shocks)
                 and all(f"Au99.99 {v['gold_cny_g']:.4f} 元/克，NAV {v['nav_cny']:.4f} 元/份，折溢价 {v['premium']:+.4%}"
                         in text for v in shocks.values()), "黄金净值、金价敏感性或折溢价不符")
    else:
        series = evidence["series"]
        _require(q["as_of"] == raw["target"]["current_price_date"] and series["payments"]
                 and _same_json(sources, {**{k: series[k] for k in ("manager", "quote", "index_quote", "yield_sheet")},
                                          **series["payments"]}), "STI 分派证据或时点冲突")
        _require({"manager", "quote", "index_quote", "yield_sheet"} <= sources.keys()
                 and sources["quote"]["symbol"] == symbol and sources["quote"]["price"] == raw["target"]["current_price"]
                 and sources["quote"]["observed"] == q["as_of"], "STI 报价或来源不符")
    return rows, evidence["policy"]


def _standalone(raw, symbol, unit, q, markdown):
    from .reference_report import POLICY, RULES, render

    _require(raw["schema_version"] == "reference-report-1" and raw["code"] == symbol
             and raw["unit"] == unit and raw["as_of"] == q["as_of"]
             and q["policy"] == POLICY and q["reference_basis"] == RULES[symbol][2]
             and q["status"] == raw["status"] == "reference", "参考报告身份或状态冲突")
    _require(set(RULES[symbol][3]) <= set(q["limitations"]) and set(RULES[symbol][4]) <= set(q["reject_if"]),
             "参考估值缺少规定的限制或拒算条件")
    _require(raw["target"]["current_price"] == raw["inputs"]["quote"]
             and raw["target"]["current_price_date"] == raw["inputs"]["quote_date"], "参考报价或日期不一致")
    _require(render(raw).encode("utf-8") == markdown, "参考报告与原件不一致")
    return raw["scenarios"], q["policy"]


def _scenarios(rows, route, text):
    field = {"official_nav": "nav_cny", "partial_holdings": "value_cny", "sti_distribution": "value_sgd"}
    _require(set(rows) == set(KEYS), "参考三档不全或含额外档位")
    scenarios = {}
    for key in KEYS:
        row = rows[key]
        value = row[field.get(route, "price")]
        rate = row.get("rate")
        if route == "official_nav":
            _require(rate is None and f"NAV {value:.4f}" in text, "黄金情景不使用折现率")
        else:
            _require(rate is not None and f"{rate:.2%}" in text and
                     (f"{value:.4f}" if route == "sti_distribution" else f"{value:.6f}") in text,
                     "三档与报告值不一致")
        scenarios[key] = dict(price=value, rate=rate, basis=route)
    low, base, high = scenarios.values()
    _require(low["price"] < base["price"] < high["price"] and
             (route == "official_nav" or low["rate"] > base["rate"] > high["rate"]), "参考三档次序冲突")
    return scenarios


def project_reference(raw_bytes, markdown):
    """Read the exact serialized original. Never reconstruct it from an envelope."""
    try:
        raw = json.loads(raw_bytes.decode("utf-8"), object_pairs_hook=_unique_object)
        _require(_same_json(raw, raw) and b"\r" not in markdown, "非有限原始数据或非法换行")
        target, q = raw["target"], raw["quality"]
        symbol = target["company"]
        _require(symbol in ("BRK-B", "518660.SS"), "该证券不再生成 reference/1，请使用基金契约")
        product, unit, route = ROUTES[symbol]
        currency = target["price_currency"]
        if q.get("grade") != "B" or q.get("missing"):
            raise ExportError("error", "validation_error", "参考估值不可用：" + "、".join(q.get("missing") or ["未达到 B 级"]))
        _require(raw["valuation_basis"] == q["selected_route"] == route
                 and currency == unit.split("/")[0] and raw["valuations"] == {}
                 and q["reference"] is True and q["grade"] == "B" and q["missing"] == []
                 and not raw.get("profile_audit"), "参考标记、评级、证券口径或状态不符")
        text = markdown.decode("utf-8")
        fund = product == "etf"
        rows, policy = (_fund(raw, symbol, route, q, text) if fund else
                        _standalone(raw, symbol, unit, q, markdown))
        quality = {k: q[k] for k in ("reference", "grade", "selected_route", "reference_basis",
                                     "as_of", "limitations", "reject_if")}
        if route == "partial_holdings":
            quality.update({k: q[k] for k in ("coverage", "verified_weight", "residual_treatment")})
        quality["sources"] = list(_sources(q["sources"], product))
        price, stamp = target["current_price"], target["current_price_date"]
        _require((price is None) == (stamp is None), "报价与日期须成对")
        envelope = dict(schema=SCHEMA, producer_version=__version__, product=product, name=target["name"],
                        symbol=symbol, currency=currency, unit=unit, price=price, quote_as_of=stamp,
                        reference_policy=policy, quality=quality, as_of=q["as_of"],
                        source="etf_metrics" if fund else raw["schema_version"],
                        meaning="仅供研究的参考区间，非买价、卖价或目标价，不构成交易建议。",
                        scenarios=_scenarios(rows, route, text),
                        artifacts=dict(raw=dict(path="bundle.json", sha256=sha256(raw_bytes)),
                                       markdown=dict(path="report.md", sha256=sha256(markdown),
                                                     sections=h2_sections(markdown))))
        error = next(reference_validator().iter_errors(envelope), None)
        if error:
            raise ExportError("error", "validation_error", f"{error.json_path}: {error.message}")
        return envelope
    except RuntimeError as exc:
        raise ExportError("error", "dependency_error", str(exc)) from exc
    except (KeyError, TypeError, ValueError, AttributeError, ArithmeticError, IndexError) as exc:
        raise ExportError("error", "validation_error", f"参考原件无效或缺失字段 {exc}") from exc
