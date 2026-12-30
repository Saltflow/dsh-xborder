"""Project a fund report, keeping operating scenarios separate from discount thresholds."""

import json
from math import isclose

from . import __version__, export_contract
from .export import (ExportError, _check_scenario, _hurdles, _pick, _require, _same_json,
                     _unique_object, h2_sections, sha256)
from .export_fund_schema import KEYS, NOTICE, ROLES, ROUTES, SCHEMA, identity
from .export_reference import _fund, _scenarios, _sources, _standalone


def _evidence(row, origin, observed=None):
    _require(not row.get("stale") and not row.get("refresh_failed"), f"{origin} 证据不可用")
    return dict(origin=origin, url=row.get("url") or row["source"], observed=observed,
                source_date=row.get("retrieved") or row["retrieved_at"], date_basis="抓取",
                sha256=row["sha256"])


def _index(raw, spec, q, text):
    from .providers.etf import yield_matches
    symbol = spec["symbol"]
    m, e, t = raw["etf_metrics"], q["evidence"], raw["target"]
    s = e["series"]
    _require(_same_json(s, m["series"]) and s["symbol"] == symbol and m["fund_code"] == symbol.split(".")[0]
             and s["index_code"] == e["index_code"] == m["index_code"] == "SPX" and s["request_code"] == "SPX.GI"
             and s["status"] == "verified" and s["profile_verified"] is True and e["mapping_verified"] is True
             and s["index_currency"] == "USD" and s["unit"] == e["unit"] == spec["unit"]
             and e["as_of"] == s["observed"] == s["last_date"] and yield_matches(s, e["as_of"], e["quote_date"])
             and e["quote_date"] == t["current_price_date"] and len(s["years"]) == 7
             and e["summary"] in text and "SPX.GI" in text, "SPX 身份、期间或披露冲突")
    sources = [dict(origin=k, url=s[k+"_url"], observed=s["yield_date"] if k == "yield" else e["as_of"], source_date=s["attempted_on"],
                    date_basis="抓取", sha256=s[k+"_sha256"]) for k in ("history", "yield")]
    if symbol == "VOO":
        quote = s["quote"]
        _require(quote["symbol"] == symbol and quote["observed"] == e["quote_date"]
                 and quote["price"] == t["current_price"] and s["listing"]["exchange"] == spec["exchange"]
                 and s["listing"]["currency"] == "USD" and s["ttm"] > 0, "VOO 报价或分派不符")
        sources.extend([_evidence(quote, "quote", quote["observed"]),
                        _evidence(s["manager"], "manager", s["manager"]["tracking_end"])])
    else:
        _require(s["profile_code"] == "159655" and s["fx_currency"] == "USD"
                 and s["index_units"] > 0 and s["fx_cny_per_unit"][s["nav_date"]] > 0
                 and s["fx_cny_per_unit"][s["observed"]] > 0, "159655 每份折算依据无效")
        for k, url, day in (("nav", "fund_url", s["nav_date"]), ("fx", "fx_url", e["as_of"]),
                            ("split", "split_url", None)):
            sources.append(dict(origin=k, url=s[url], observed=day, source_date=s["attempted_on"],
                                date_basis="抓取", sha256=s[k+"_sha256"]))
        if s.get("profile_fallback"):
            f = s["profile_fallback"]
            _require(f == e["profile_fallback"] and f["reason"] in text, "缺少 F10 替代披露")
            sources.append(dict(origin="profile_fallback", url=f["source"], observed=None,
                                source_date=f["retrieved"], date_basis="抓取", sha256=None))
    h = raw["hurdles"]
    rates = _hurdles(h)
    grid = {}
    _require(set(raw["valuations"]) == set(KEYS) and symbol in text, "指数原件缺少三情景或代码")
    for key, v in raw["valuations"].items():
        # The ETF engine serializes integral quotes as int on the target and float on scenarios.
        quote = dict(t)
        for field in ("current_price", "current_price_fin"):
            if type(t[field]) is int and type(v[field]) is float and t[field] == v[field]:
                quote[field] = v[field]
        _check_scenario(v, quote, h, rates, etf_scenario=key)
        grid[key] = {r: dict(price=v[r+"_price_quote"], rate=h[r]) for r in ROLES}
        _require(all(f"{p['price']:,.2f}" in text for p in grid[key].values()), "指数门槛与报告不符")
    inputs = dict(_pick(s, "index_code", "request_code", "index_currency"), grid=grid)
    q.update(as_of=e["as_of"], sources=sources, limitations=[e["summary"], "指数情景价值不等于基金净值。"],
             reject_if=["报价、SPX 身份、七年样本或每份折算依据缺失或冲突"])
    return {k: v["buy"] for k, v in grid.items()}, grid["base"], inputs


def _holdings(raw, spec, q):
    from .etf_lookthrough import reference_fields

    e = q["evidence"]
    data, c = e["inputs"], e["calculation"]
    book = data["book"]
    covered, verified = c["coverage"], c["verified_weight"]
    _require(book["symbol"] == spec["symbol"] and raw["etf_metrics"]["fund_code"] == spec["symbol"][:6]
             and not data["errors"] and len(data["components"]) == 10 and 0 < verified <= 1 and covered <= 1
             and (verified <= covered or isclose(verified, covered))
             and isclose(sum(x["weight"] for x in c["verified"]), verified)
             and isclose(1-covered, c["residual"]) and c["residual_contribution"] == c["growth"] == 0
             and _same_json(c["scenarios"], raw["etf_metrics"]["scenarios"]), "持仓或覆盖权重冲突")
    if spec["reference"]:
        _require(isclose(1-verified, c["zero_weight"]) and q["as_of"] == book["as_of"], "未计价权重或日期冲突")
    else:
        _require(isclose(verified, covered) and covered >= book["threshold"] == .7, "穿透覆盖不足")
        q.update(as_of=book["as_of"], sources=reference_fields(data, c)["sources"], reject_if=e["reject_if"],
                 limitations=[e["summary"], e["fx_basis"], *raw["risks"]])
    for row in c["scenarios"].values():
        _require(isclose(row["value_cny"]*row["rate"], c["earnings_cny"]-c["annual_fee_cny"]), "费后门槛不符")
    return dict(_pick(c, "coverage", "verified_weight", "annual_fee_cny", "growth", "residual_contribution"),
                unpriced_weight=c["zero_weight"] if spec["reference"] else c["residual"])


def _trust(raw, q, text):
    from .sg_reit import NAME

    e, model = q["evidence"], raw["model"]
    i = e["inputs"]
    quote = i["quote"]
    _require(raw["status"] == "ok" and raw["exchange"] == "SGX" and raw["instrument_type"] == "reit"
             and raw["name"] == NAME and quote["counter"] == "C38U" and "C38U.SI" in text
             and quote["currency"] == raw["currency"] == i["book"]["currency"] == "SGD"
             and quote["unit"] == i["book"]["unit"] == "trust_unit" and raw["price"] == quote["price"]
             and i["checked_at"] == raw["as_of"] and not i.get("failure") and e["summary"] in text
             and model["horizon_years"] == 3 and model["growth"] == 0 and set(model["scenarios"]) == set(KEYS)
             and len(raw["discount_rates"]) == 3, "C38U 身份、期限或报价不符")
    sources = [_evidence(i["sources"][k], k, quote["observed"][:10] if k == "quote" else None)
               for k in ("quote", "exchange", "notices", "distributions")]
    for row in [*i["book"]["halves"], i["book"]["risk"], i["book"]["latest"], i["book"]["september"]]:
        s = row["source"]
        sources.append(dict(origin="book", url=s["url"], observed=s["published"], source_date=s["retrieved"],
                            date_basis="核验", sha256=s["sha256"]))
    q.update(as_of=raw["as_of"][:10], sources=sources, reject_if=e["reject_if"],
             limitations=[e["assumptions"], e["limitations"]])
    cases = model["scenarios"]
    inputs = dict(_pick(model, "horizon_years", "growth", "exit_anchor"), distributions={})
    scenarios, hurdles = {}, {}
    for n, (key, role) in enumerate(zip(KEYS, ROLES)):
        v, rate = cases[key], raw["discount_rates"][n]
        _require(v["discount"] == rate and v["rate_shock_bp"] == (100, 50, 0)[n]
                 and v["net_exit_ratio"] == (.8, .9, 1)[n]
                 and isclose(v["dpu"], model["annual_dpu"]-model["loss_100bp"]*v["rate_shock_bp"]/100)
                 and isclose(v["exit_sgd"], model["exit_anchor"]*v["net_exit_ratio"])
                 and isclose(v["distribution_yield"], v["dpu"]/raw["price"])
                 and isclose(v["value_sgd"], _pv(v, rate)) and f"{v['value_sgd']:.4f}" in text,
                 "C38U 情景、分派率或退出款冲突")
        inputs["distributions"][key] = _pick(v, "dpu", "distribution_yield", "rate_shock_bp", "net_exit_ratio", "exit_sgd")
        scenarios[key] = dict(rate=rate, price=v["value_sgd"])
        hurdles[role] = dict(rate=rate, price=_pv(cases["base"], rate))
    return scenarios, hurdles, inputs


def _pv(row, rate):
    return sum(row["dpu"]/(1+rate)**n for n in (1, 2, 3)) + row["exit_sgd"]/(1+rate)**3


def _discount(raw, spec, q, markdown):
    symbol, basis = spec["symbol"], spec["valuation_basis"]
    text = markdown.decode("utf-8")
    if symbol == "508091":
        from .reit_math import npv

        rows, _ = _standalone(raw, symbol, spec["unit"], q, markdown)
        i = raw["inputs"]
        inputs = _pick(i, "horizon", "payout", "growth", "residual", "retained_recovery", "fees_verified",
                       "liquidation_cost_verified", "quote_use")
        inputs.update(annual_per_unit=i["cash_basis"]["effective_annual_per_unit"], periods=len(i["cash_flows"]))
        _require(i["terminal"] == 0 and i["cash_flows"][-1]["date"] == i["horizon"]
                 and all(f["kind"] == "forecast_distribution" for f in i["cash_flows"])
                 and all(isclose(npv(i["cash_flows"], q["as_of"], v["rate"]), v["price"]) for v in rows.values()),
                 "生命周期混入退出款或分派不符")
        backups = [c for c in raw["caveats"] if c["code"] == "A08"]
        if i["quote"] is None:
            _require(len(backups) == 1 and backups[0]["action"] == "omit_comparison"
                     and i["quote_status"] == "unavailable", "缺少未报价依据")
            backups = []
        _require(len(backups) == int(i["quote_status"].startswith("fallback")) and all(
            c["source"] == i["quote_source"]["url"] and c["as_of"] == i["quote_date"]
            and float(c["replacement_input"]["price"]) == i["quote"] for c in backups), "A08 报价证据冲突")
        q["limitations"].extend(c["user_text"] for c in raw["caveats"] if c["code"] in ("A08", "A01"))
        metrics = raw
    else:
        metrics = raw["etf_metrics"]
        rows = metrics["scenarios"]
        if spec["reference"]:
            _fund(raw, symbol, basis, q, text)
        if symbol == "G3B.SI":
            c = q["evidence"]["calculation"]
            _require(metrics["index_code"] == "STI" and _same_json(c, metrics["distribution"])
                     and all(isclose(v["value_sgd"]*v["rate"], c["net_sgd"]) for v in rows.values()), "STI 分派不符")
            inputs = dict(_pick(c, "ttm_sgd", "cap_sgd", "net_sgd", "drag", "growth"), index_code="STI")
        else:
            inputs = _holdings(raw, spec, q)
    q["sources"] = list(_sources(q["sources"], spec["product"]))
    points = _scenarios(rows, "partial_holdings" if basis == "etf_holdings" else basis, text)
    hurdles = {}
    for key, role in zip(KEYS, ROLES):
        p = points[key]
        if spec["reference"]:
            _require(rows[key]["role"] == role and metrics[role+"_price_reference"] == p["price"]
                     and metrics["zone"] == "unknown" and metrics["reference_note"] in text, "参考门槛冲突")
        if spec["product"] == "etf":
            _require(raw["hurdles"][role] == p["rate"], "折现率与门槛映射不符")
        hurdles[role] = _pick(p, "rate", "price")
    return dict(zip(KEYS, hurdles.values())), hurdles, inputs


def project_fund(raw_bytes, markdown):
    """Validate the original bytes before projecting a v3 snapshot."""
    try:
        raw = json.loads(raw_bytes.decode("utf-8"), object_pairs_hook=_unique_object)
        text = markdown.decode("utf-8")
        _require(_same_json(raw, raw) and b"\r" not in markdown
                 and not {"schema", "profile_audit", "product", "stock", "etf", "reit"}.intersection(raw),
                 "原件无效或混入配方")
        if raw.get("model_failure"):
            raise ExportError("error", "validation_error", "已暂停估价：" + "、".join(raw["model_failure"]))
        target = raw.get("target", {})
        symbol = target.get("company", raw.get("code"))
        _require(symbol in ROUTES, "基金契约不支持此标的")
        spec = identity(symbol)
        q = raw["quality"]
        _require(q["grade"] == "B" and q["missing"] == [] and q.get("reference", False) is spec["reference"]
                 and raw.get("reference", spec["reference"]) is spec["reference"]
                 and q["status"] == ("reference" if symbol == "508091" else "qualified")
                 and q["selected_route"] == raw["valuation_basis"] == spec["valuation_basis"],
                 "基金评级或口径不符，已暂停估价：" + str(q.get("reason", "")))
        if symbol == "C38U.SI":
            _require("target" not in raw and not raw.get("valuations"), "信托混入股票原件")
            price, stamp, name = raw["price"], q["evidence"]["inputs"]["quote"]["observed"], raw["name"]
            scenarios, hurdles, inputs = _trust(raw, q, text)
        else:
            price, stamp, name = target["current_price"], target["current_price_date"], target["name"]
            _require(target["price_currency"] == spec["currency"] and
                     (name in text if symbol != "508091" else "华夏凯德消费" in name), "基金名称或报价币种不符")
            if spec["product"] == "etf":
                _require(raw["schema_version"] == 2 and raw["engine_version"] == __version__
                         and raw["etf_metrics"].get("reference", False) is spec["reference"]
                         and len(_hurdles(raw["hurdles"])) == 3, "ETF 版本、标记或利率档冲突")
            if spec["hurdle_basis"] == "scenario_grid":
                scenarios, hurdles, inputs = _index(raw, spec, q, text)
            else:
                _require(raw["valuations"] == {}, "混入旧价格")
                scenarios, hurdles, inputs = _discount(raw, spec, q, markdown)
        if price is None:
            _require("暂停现价比较" in text and any("暂停现价比较" in s for s in q["limitations"]), "缺收盘价说明")
        if spec["product"] == "etf" and price is not None:
            for n, item in enumerate(raw["cache_manifest"]):
                if item["url"].endswith(("/"+symbol, "/"+symbol[:6])):
                    q["sources"].append(_evidence(item, f"cache_manifest/{n}", stamp))
        _require(hurdles["sensitivity"]["rate"] > hurdles["buy"]["rate"] > hurdles["sell"]["rate"]
                 and hurdles["sensitivity"]["price"] < hurdles["buy"]["price"] < hurdles["sell"]["price"],
                 "基金门槛次序冲突")
        quality = _pick(q, "grade", "selected_route", "as_of", "sources", "limitations", "reject_if")
        quality.update(reference=spec["reference"], reference_basis=q.get("reference_basis"))
        env = dict(spec, schema=SCHEMA, producer_version=__version__, quality=quality, as_of=q["as_of"],
                   price=price, name=name, quote_as_of=stamp, meaning=NOTICE, scenarios=scenarios,
                   hurdles=hurdles, inputs=inputs, artifacts=dict(raw=dict(path="bundle.json", sha256=sha256(raw_bytes)),
                       markdown=dict(path="report.md", sha256=sha256(markdown), sections=h2_sections(markdown))))
        error = next(export_contract.export_validator(SCHEMA).iter_errors(env), None)
        if error:
            raise ExportError("error", "validation_error", f"{error.json_path}: {error.message}")
        return env
    except RuntimeError as exc:
        raise ExportError("error", "dependency_error", str(exc)) from exc
    except (KeyError, TypeError, ValueError, AttributeError, ArithmeticError, IndexError) as exc:
        raise ExportError("error", "validation_error", f"基金原件无效或缺少字段 {exc}") from exc
