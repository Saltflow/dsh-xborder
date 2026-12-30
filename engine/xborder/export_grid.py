"""Self-describing fund grids. Only the producer knows how a model works."""
import json

from .export import _require, _sources, h2_sections, sha256

SCHEMA = "xborder.grid/1"
ROLES = ("buy", "sell", "sensitivity")


def _model(raw):
    bench = raw["workbench"]
    recipe, model = bench["recipe"], bench["model"]
    rates = raw["hurdles"]
    grid = {}
    for name, row in raw["valuations"].items():
        points = grid[name] = {}
        for role in ROLES:
            rate = rates[role]
            price = row[role + "_price_quote"]
            _require(price == row["hurdle_prices_quote"][str(rate)]
                     == bench["prices"][name][str(rate)]
                     == bench["traces"][name]["discounts"][str(rate)]["price"],
                     "报告、工作台与折现明细不一致")
            points[role] = dict(rate=rate, price=price)
    _require(set(grid) == {"low", "base", "high"} and model["id"] == recipe["model_id"]
             and all(raw["valuations"][k]["assumptions"] == v
                     for k, v in recipe["parameters"].items()), "情景假设或模型不一致")
    return dict(name=model["name"], version=recipe["model_version"], result_id=bench["result_id"],
                snapshot_id=recipe["snapshot"]["id"], grid=grid, parameters=model["parameters"],
                assumptions=recipe["parameters"], formulas=model["formulas"], origins=bench["origins"])


def attach(raw):
    """A single acquisition. Each alternative evaluated once on the primary snapshot."""
    from .index_workbench import calculate
    bench = raw["workbench"]
    request = bench["recipe"]
    active = request["model_id"]
    models = {active: _model(raw)}
    for key in bench["catalog"]:
        if key != active:
            defaults = calculate(dict(request, action="defaults", model_id=key))
            models[key] = _model(calculate(defaults["recipe"]))
    raw["research"] = dict(capability="scenario_grid", active=active, models=models)
    return raw


def project_grid(raw_bytes, report):
    raw = json.loads(raw_bytes)
    t, q, m = raw["target"], raw["quality"], raw["etf_metrics"]
    r = raw["research"]
    active = r["active"]
    current = r["models"][active]
    _require(q["grade"] == "B" and q["status"] == "qualified" and not q["missing"]
             and q["evidence"]["mapping_verified"] is True and q["evidence"]["index_code"] == m["index_code"]
             and q["evidence"]["as_of"] == m["as_of"] and q["evidence"]["quote_date"] == t["current_price_date"]
             and t["company"].split(".")[0] == m["fund_code"] and t["price_currency"] == "CNY"
             and raw["instrument_type"] == "etf" and raw["valuation_basis"] == q["selected_route"] == "etf_index"
             and r["capability"] == "scenario_grid" and current == _model(raw)
             and active == raw["workbench"]["recipe"]["model_id"]
             and all(v["snapshot_id"] == current["snapshot_id"] for v in r["models"].values()),
             "指数身份、日期、覆盖或模型结果未通过")
    sources = _sources(raw["cache_manifest"])
    _require(sources and not any(s["stale"] or s.get("refresh_failed") for s in sources), "资料来源不可用")
    return dict(schema=SCHEMA, producer_version=raw["engine_version"], product="etf", symbol=t["company"],
                name=t["name"], currency=t["price_currency"], unit="CNY/份", price=t["current_price"],
                generated_at=raw["generated_at"], quote_as_of=t["current_price_date"], as_of=m["as_of"],
                valuation_basis=raw["valuation_basis"], reference=False, research=r,
                quality=dict(grade=q["grade"], selected_route=q["selected_route"], sources=sources,
                             limitations=[q["evidence"]["summary"], "指数分红代理，未扣费税和跟踪误差。"]),
                meaning=current["name"] + " · " + "。".join(current["formulas"][1:]),
                artifacts=dict(raw=dict(path="bundle.json", sha256=sha256(raw_bytes)),
                               markdown=dict(path="report.md", sha256=sha256(report), sections=h2_sections(report))))
