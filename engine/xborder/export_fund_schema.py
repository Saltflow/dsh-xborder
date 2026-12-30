"""Installed Draft 2020-12 contract for non-trading fund snapshots."""

SCHEMA = "xborder.export/3"
KEYS = ("low", "base", "high")
ROLES = ("sensitivity", "buy", "sell")
NOTICE = "基金估值仅供研究，参考门槛不是交易建议，不提供交易区或目标价。"
# Product, market, exchange, currency, basis, reference, threshold convention.
ROUTES = {
    "159655.SZ": ("etf", "A", "SZSE", "CNY", "etf_index", False, "scenario_grid"),
    "VOO": ("etf", "US", "NYSE Arca", "USD", "etf_index", False, "scenario_grid"),
    "520650.SS": ("etf", "A", "SSE", "CNY", "etf_holdings", False, "discount_only"),
    "520550.SS": ("etf", "A", "SSE", "CNY", "partial_holdings", True, "discount_only"),
    "588510.SS": ("etf", "A", "SSE", "CNY", "partial_holdings", True, "discount_only"),
    "G3B.SI": ("etf", "SG", "SGX", "SGD", "sti_distribution", True, "discount_only"),
    "508091": ("reit", "A", "SSE", "CNY", "lifecycle_distributions", True, "discount_only"),
    "C38U.SI": ("reit", "SG", "SGX", "SGD", "sg_reit_dpu_nav", False, "fixed_base"),
}


def identity(symbol):
    product, market, exchange, currency, basis, reference, mode = ROUTES[symbol]
    return dict(symbol=symbol, product=product, market=market, exchange=exchange, currency=currency,
                unit="SGD/trust_unit" if symbol == "C38U.SI" else currency + "/份",
                model=product, profile="sg_reit" if symbol == "C38U.SI" else product,
                valuation_basis=basis, reference=reference, hurdle_basis=mode)


def closed(**fields):
    return dict(type="object", properties=fields, required=list(fields), additionalProperties=False)


def ref(name):
    return {"$ref": "#/$defs/" + name}


def fund_schema():
    text = dict(type="string", pattern=r"\S")
    texts = dict(type="array", items=text, minItems=1)
    day = dict(type="string", format="date")
    stamp = dict(anyOf=[day, dict(type="string", format="date-time")])
    digest = dict(type="string", pattern="^[0-9a-f]{64}$", maxLength=64)
    positive = dict(type="number", exclusiveMinimum=0)
    rate = dict(positive, exclusiveMaximum=1)
    weight = dict(type="number", minimum=0, maximum=1)
    zero = dict(const=0)
    definitions = dict(
        source=closed(origin=text, url=dict(type="string", pattern=r"^https?://\S+$"),
                      source_date=stamp, date_basis=text, observed=dict(anyOf=[day, dict(type="null")]),
                      sha256=dict(anyOf=[digest, dict(type="null")])),
        point=closed(price=positive, rate=rate),
        scenarios=closed(**{k: ref("point") for k in KEYS}),
        thresholds=closed(**{k: ref("point") for k in ROLES}),
        holding=closed(coverage=weight, verified_weight=weight, unpriced_weight=weight,
                       residual_contribution=zero, growth=zero, annual_fee_cny=positive),
        etf_index=closed(index_code=dict(const="SPX"), request_code=dict(const="SPX.GI"),
                         index_currency=dict(const="USD"), grid=closed(**{k: ref("thresholds") for k in KEYS})),
        sti_distribution=closed(index_code=dict(const="STI"), ttm_sgd=positive, cap_sgd=positive,
                                net_sgd=positive, drag=dict(type="number"), growth=zero),
        lifecycle_distributions=closed(horizon=day, periods=dict(type="integer", minimum=1), payout=weight,
                                       annual_per_unit=positive, growth=zero, residual=zero, retained_recovery=zero,
                                       fees_verified=dict(const=False), liquidation_cost_verified=dict(const=False),
                                       quote_use=dict(const="distribution_rates_only")),
        trust_case=closed(dpu=positive, distribution_yield=positive, rate_shock_bp=dict(type="number", minimum=0),
                          net_exit_ratio=weight, exit_sgd=positive),
        sg_reit_dpu_nav=closed(horizon_years=dict(const=3), growth=zero, exit_anchor=positive,
                              distributions=closed(**{k: ref("trust_case") for k in KEYS})),
    )
    branches = []
    for symbol in ROUTES:
        spec = identity(symbol)
        basis = spec["valuation_basis"]
        props = {k: dict(const=v) for k, v in spec.items()}
        props["inputs"] = ref("holding" if basis in ("partial_holdings", "etf_holdings") else basis)
        props["quality"] = dict(properties=dict(reference=dict(const=spec["reference"]),
                                  selected_route=dict(const=basis),
                                  reference_basis=text if spec["reference"] else dict(type="null")))
        branches.append(dict(properties=props))
    quality = closed(grade=dict(const="B"), reference=dict(type="boolean"), reference_basis={},
                     selected_route=text, as_of=day, limitations=texts, reject_if=texts,
                     sources=dict(type="array", minItems=1, items=ref("source")))
    sections = dict(type="object", minProperties=1, additionalProperties=False,
                    patternProperties={r"\S": dict(type="integer", minimum=1)})
    artifacts = closed(raw=closed(path=dict(const="bundle.json"), sha256=digest),
                       markdown=closed(path=dict(const="report.md"), sha256=digest, sections=sections))
    root = closed(**{k: {} for k in spec}, schema=dict(const=SCHEMA), producer_version=text,
                  name=text, price=dict(type=["number", "null"], exclusiveMinimum=0), quote_as_of=dict(anyOf=[*stamp["anyOf"],dict(type="null")]), as_of=day, meaning=dict(const=NOTICE),
                  quality=quality, scenarios=ref("scenarios"), hurdles=ref("thresholds"), inputs={}, artifacts=artifacts)
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", "$defs": definitions,
            **root, "oneOf": branches,
            "if": {"properties": {"price": {"type": "null"}}},
            "then": {"properties": {"quote_as_of": {"type":"null"}, "valuation_basis": {"enum":["partial_holdings","lifecycle_distributions"]}}},
            "else": {"properties": {"quote_as_of": stamp}}}
