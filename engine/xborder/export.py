"""Export one verified calculation to a TEK, fund or reference package."""

import hashlib
import json
import logging
import math
import re
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from os import PathLike, linesep
from types import SimpleNamespace

from . import __version__, export_contract
from .cache import research_snapshot
from .providers.ah_market import QuoteUnavailable
from .valuation import classify_price

_ROLES = ("buy", "sell", "sensitivity")
_SCENARIO = (
    "label", "hurdle_prices_quote", "buy_price_quote", "sell_price_quote",
    "sensitivity_price_quote", "current_irr", "implied_discount_rate", "zone",
    "distance_kind", "distance", "cash_flow_basis", "terminal_mode",
    "perpetual_growth", "warnings",
)


class ExportError(Exception):
    def __init__(self, status: str, error_code: str, message: str):
        super().__init__(message)
        self.status = status
        self.error_code = error_code
        self.message = message


def _require(condition, message):
    if not condition:
        raise ExportError("error", "validation_error", message)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def h2_sections(markdown: bytes) -> dict[str, int]:
    sections = {}
    for line_no, line in enumerate(markdown.decode("utf-8").split("\n"), 1):
        if line.startswith("## "):
            title = line[3:]
            if not title.strip() or title in sections:
                return {}
            sections[title] = line_no
    return sections


def _unique_object(items):
    result = {}
    for key, value in items:
        _require(key not in result, f"原件存在重复 JSON 键 {key!r}")
        result[key] = value
    return result


def _same_json(a, b):
    # Python equality alone accepts True as 1 and False as 0.
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_same_json(v, b[k]) for k, v in a.items())
    if isinstance(a, list):
        return len(a) == len(b) and all(_same_json(x, y) for x, y in zip(a, b))
    return a == b and (not isinstance(a, float) or math.isfinite(a))


def _pick(obj, *keys):
    return {key: obj[key] for key in keys}


def _sources(rows):
    _require(isinstance(rows, list), "来源清单须为数组")
    return [
        {**_pick(row, "url", "retrieved_at", "sha256", "stale"),
         **({"refresh_failed": row["refresh_failed"]} if "refresh_failed" in row else {})}
        for row in rows
    ]


def _caveats(rows):
    _require(isinstance(rows, list), "caveats 须为数组")
    return [_pick(row, "code", "severity", "user_text") for row in rows]


def _check_disclosures(raw, sources):
    def disclosed(code):
        return [c for c in raw["caveats"] if c["code"] == code and all(
            c.get(key) for key in ("user_text", "reason", "source", "as_of", "affected")
        )]

    for row in sources:
        if row.get("from_cache") and (row.get("stale") or row.get("refresh_failed")):
            _require(any(c.get("replacement_input") == row for c in disclosed("A01")),
                     "过期或刷新失败的缓存缺少对应 A01 披露")
    quality = raw.get("quality", {})
    if raw.get("valuations"):
        _require(quality.get("status") != "stopped", "已暂停估价却仍有情景")
        if quality.get("selected_route") == "existing_proxy":
            _require(disclosed("D02"), "缺少财务代理 D02 披露")
        if raw["driver_model"].get("usability", {}).get("route"):
            _require(disclosed("T01"), "缺少科技模型路径 T01 披露")


def _hurdles(hurdles):
    rates = hurdles["grid"]
    _require(isinstance(rates, list) and rates, "hurdles.grid 缺失或为空")
    grid = {Decimal(str(rate)) for rate in rates}
    _require(len(grid) == len(rates), "hurdles.grid 利率重复")
    for role in _ROLES:
        _require(Decimal(str(hurdles[role])) in grid, f"hurdles.{role} 不在 grid 中")
    return grid


def _prices(values, grid):
    _require(isinstance(values, dict), "门槛价格须为映射")
    prices = {}
    for key, price in values.items():
        rate = Decimal(key)
        _require(rate.is_finite() and rate in grid, f"未登记的利率 {key}")
        _require(rate not in prices, f"重复利率 {key}")
        _require(price is None or type(price) in (int, float), f"无效门槛价格 {key}")
        prices[rate] = price
    return prices


def _check_scenario(v, target, hurdles, grid, *, etf_scenario=None):
    for key in ("price_currency", "financial_currency", "fx_current",
                "current_price", "current_price_fin"):
        _require(_same_json(v[key], target[key]), f"情景 {key} 与标的不一致")

    quoted = _prices(v["hurdle_prices_quote"], grid)
    financial = _prices(v["hurdle_prices"], grid)
    fx = target["fx_current"]
    for rate, price in quoted.items():
        if price is not None:
            amount = financial.get(rate)
            _require(amount is not None and price == amount / fx, f"{rate} 报价币换算不符")
    roles = {}
    for role in _ROLES:
        rate = Decimal(str(hurdles[role]))
        _require(v[f"{role}_price_quote"] == quoted.get(rate), f"{role} 价格与利率档不符")
        roles[role] = financial.get(rate) if quoted.get(rate) is not None else None

    # evaluate() classifies in financial currency. Only compare, never replace output.
    disabled = etf_scenario != "base" if etf_scenario is not None else (
        (v["terminal_mode"] == "coal_finite" and v["cash_flow_basis"] == "dps")
        or v.get("share_sensitivity", {}).get("status") in ("sensitive", "unavailable")
    )
    expected = ("unknown", None, "unknown") if disabled else classify_price(
        target["current_price_fin"], roles["buy"], roles["sell"]
    )
    _require((v["zone"], v["distance"], v["distance_kind"]) == expected,
             "情景价格区间或距离与原始价格不符")


def _stock(raw, target, grid):
    valuations = raw["valuations"]
    basis = raw["valuation_basis"]
    driver = raw["driver_model"]
    charts = raw["charts"]
    _require(isinstance(valuations, dict), "valuations 须为对象")
    _require(raw["industry"]["profile"] not in (None, "", "unknown"), "行业未确认")
    if basis in ("unavailable", "growth_unmodelled"):
        _require(not valuations, "拒估时不允许保留情景")
        _require(charts["semantics"]["value_kind"] == "unavailable", "拒估与价值口径冲突")
        _require(raw["model_failure"] or driver.get("reason") or any(
            c.get("action") == "pause_valuation" for c in raw["caveats"]
        ), "缺少拒估依据")
    else:
        _require("base" in valuations, "缺少 base 情景")
        _require(charts["semantics"]["value_kind"] != "unavailable", "有情景却无可用价值口径")
    _require(charts["valuation_basis"] == basis, "图表与原件估值口径冲突")
    currency = charts["currency"]
    _require(currency["price"] == target["price_currency"] and
             currency["financial"] == target["financial_currency"], "图表与标的币种冲突")

    price, fx = target["current_price"], target["fx_current"]
    if price is None:
        _require(target["current_price_fin"] is None, "无报价却有财报币现价")
    if valuations:
        _require(price is None or (type(price) in (int, float) and price > 0), "现价须为正数或 null")
        _require(type(fx) in (float, int) and fx > 0, "缺有效 fx_current，不得出价")
        rates = raw["currency_basis"]["cny_per_unit"]
        quote_unit, fin_unit = rates[target["price_currency"]], rates[target["financial_currency"]]
        _require(all(type(r) in (int, float) and r > 0 for r in (quote_unit, fin_unit))
                 and fx == quote_unit / fin_unit, "fx_current 与原件固定换算表不符")
        if price is not None:
            _require(target["current_price_date"] is not None, "现价缺少观察日期")
            _require(type(target["current_price_fin"]) in (int, float)
                     and target["current_price_fin"] == price * fx,
                     "现价或汇率换算不符")
    scenarios = {}
    for name, value in valuations.items():
        scenarios[name] = _pick(value, *_SCENARIO)
        if price is None:
            _require(value["current_irr"] is None and value["implied_discount_rate"] is None,
                     "无报价却有现价反解结果")
        _check_scenario(value, target, raw["hurdles"], grid)

    metrics = raw["target_metrics"]
    recipe = raw.get("workbench", {}).get("recipe", {})
    stock = {
        **_pick(raw, "generated_at", "forecast_years", "valuation_basis", "risks", "model_failure"),
        **_pick(target, "financial_currency", "fx_current"),
        "profile": driver.get("profile"),
        "value_kind": charts["semantics"]["value_kind"],
        "scenarios": scenarios,
    }
    if "model_version" in recipe:
        stock["model_version"] = recipe["model_version"]
    for key in ("tsr", "price_return", "dividend_contribution"):
        if key in metrics:
            stock[key] = metrics[key]
    return stock


def _etf_identity(raw, target, metrics):
    # The bundle has no mandatory instrument_type. Check the fund branch before
    # using the exchange suffix and original quote evidence to verify the listing.
    _require(raw["industry"]["profile"] == raw["driver_model"]["profile"]
             == raw["charts"]["model"] == "etf" and raw["assumptions"]["sector"] == "fund",
             "ETF 行业、驱动或基金身份冲突")
    symbol = target["company"]
    _require(re.fullmatch(r"[0-9]{6}\.(SS|SZ)", symbol), "ETF 上市证券或交易所无效")
    code, suffix = symbol.split(".")
    exchange = {"SS": "SSE", "SZ": "SZSE"}[suffix]
    for evidence in (raw, target, target.get("identity", {}), metrics):
        _require(evidence.get("instrument_type") in (None, "etf"), "ETF 证券类型冲突")
        _require("exchange" not in evidence or evidence["exchange"] == exchange,
                 "ETF 交易所冲突")
    if "fund_code" in metrics:
        _require(metrics["fund_code"] == code, "ETF 基金代码与上市证券冲突")
    for row in raw["cache_manifest"]:
        if "/finance/chart/" in row["url"]:
            _require(row["url"].split("?")[0].endswith("/" + symbol), "ETF 行情证券冲突")
        params = row.get("params", {})
        _require("FCODE" not in params or params["FCODE"] == code, "ETF 资料证券冲突")


def _etf(raw, target, grid):
    from .export_fund_schema import ROUTES

    _require(target["company"] not in ROUTES, "ETF 估值口径无效，请使用基金契约")
    basis, metrics, valuations = raw["valuation_basis"], raw["etf_metrics"], raw["valuations"]
    _require(basis in ("etf_index", "unavailable"), "ETF 估值口径无效")
    _require(isinstance(metrics, dict) and isinstance(valuations, dict), "ETF 指标或情景无效")
    _etf_identity(raw, target, metrics)
    _require(raw["target_metrics"] == {} and not raw["driver_model"]["projections"]
             and not target["years"] and not raw["peer_metrics"] and not raw["capital_allocation"],
             "ETF 混入企业估值资料")
    equity_fields = {"financial_currency", "fx_current", "value_kind", "profile",
                     "model_version", "tsr", "price_return", "dividend_contribution"}
    _require(not equity_fields.intersection(raw) and not equity_fields.intersection(metrics),
             "ETF 混入股票字段")
    currency = raw["charts"]["currency"]
    _require(target["price_currency"] == target["financial_currency"]
             == currency["price"] == currency["financial"] == "CNY"
             and type(target["fx_current"]) in (float, int) and target["fx_current"] == 1
             and _same_json(target["current_price"], target["current_price_fin"]),
             "ETF 必须按 CNY/份报价")
    _require(raw["charts"]["valuation_basis"] == basis, "ETF 图表与估值口径冲突")
    result = _pick(raw, "generated_at", "valuation_basis", "forecast_years", "risks", "model_failure")
    result["scenarios"] = {}
    if basis == "etf_index":
        _require("base" in valuations and "error" not in metrics, "ETF 缺基准情景或指数依据")
        _require(raw["charts"]["semantics"]["value_kind"] == "etf_pv", "ETF 价值口径冲突")
        _require(target["current_price"] is not None and target["current_price_date"] is not None,
                 "ETF 估值缺现价或报价日期")
    else:
        _require(not valuations, "ETF 拒估时不允许保留情景")
        if "error" in metrics:
            error = metrics["error"]
            _require(set(metrics) == {"error"} and isinstance(error, str) and error.strip(),
                     "ETF 指数错误缺少原因或混入矛盾指标")
            reasons = [*raw["model_failure"], *(c["user_text"] for c in raw["caveats"])]
            _require(any(error in text for text in reasons), "ETF 指数错误未披露")
            return result
        _require(raw["model_failure"] or any(c.get("action") == "pause_valuation"
                                            for c in raw["caveats"]), "ETF 缺少拒估依据")

    index = _pick(metrics, "index_code", "index_name", "as_of", "years", "pe", "pb",
                  "roe", "dividend_yield", "payout", "source")
    code = index["index_code"]
    _require(isinstance(code, str) and re.fullmatch(r"[0-9]{6}", code) and code != "000000",
             "ETF index_code 须为保留前导零的六位代码")
    if index["index_name"] == "":
        index["index_name"] = None
    _require(all(type(year) is int for year in index["years"]), "ETF 指数年份须为整数")
    for key in ("pe", "pb"):
        _require(index[key] is None or index[key] >= 0, f"ETF {key} 不得为负")
    if "total_return_cagr" in metrics:
        index["total_return_cagr"] = metrics["total_return_cagr"]
    result["index"] = index
    for name, value in valuations.items():
        # Reject missing inputs before a zero/default growth can pass as observed.
        inputs = metrics["scenarios"][name]
        for key in ("eps_growth", "terminal_growth"):
            _require(type(inputs[key]) in (int, float) and inputs[key] == value["assumptions"][key],
                     f"ETF {name} 缺少一致的 {key} 依据")
        _require(inputs["terminal_growth"] == value["perpetual_growth"], "ETF 永续增长口径冲突")
        # fundScenario in the pinned schema enforces DPS, perpetual and both null rates.
        _check_scenario(value, target, raw["hurdles"], grid, etf_scenario=name)
        result["scenarios"][name] = _pick(value, *_SCENARIO)
    return result


def _reit_quote(raw):
    fund, quote, price = raw["fund"], raw["quote"], raw["price"]
    code = raw["code"]
    _require(code == fund["code"] and (code[:3], fund["exchange"]) in
             {("508", "SSE"), ("180", "SZSE")}, "REIT 基金代码或交易所冲突")
    stamp = quote["timestamp"]
    if price is not None:
        _require(type(price) in (int, float) and price > 0 and stamp,
                 "REIT 现价无效或缺少观察时刻")
        observed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        _require(observed.tzinfo is not None, "REIT 报价时刻缺少时区")
        day = observed.astimezone(timezone(timedelta(hours=8))).date()
        _require(0 <= (date.fromisoformat(raw["as_of"]) - day).days <= 4,
                 "REIT 报价晚于估值日或超过四个自然日")
        _require(Decimal(str(price)) == Decimal(str(quote["price"])), "REIT 现价与报价不符")
    return {"symbol": code, "name": fund["name"], "currency": quote["currency"],
            "price": price, "quote_as_of": stamp}


def _reit_income(raw):
    income, price = raw["income"], raw["price"]
    if raw["status"] == "unavailable":
        _require(income == {} and raw["refusal"].strip(), "REIT 拒估须清空收入并保留原因")
        return {}
    result = {}
    for name in ("historical_paid", "annual_available", "forward_12m"):
        row = income[name]
        item = _pick(row, "per_unit", "rate", "period_start", "period_end", "status", "estimated")
        for key in ("basis", "reason"):
            if row.get(key) is not None:
                item[key] = row[key]
        amount = row["per_unit"]
        expected = amount / price if amount is not None and price is not None else None
        _require(row["rate"] == expected, f"REIT {name} 分派率与期间金额、有效现价不符")
        result[name] = item
    return result


def _reit_path(raw, name, grid):
    path = raw[name]
    result = _pick(path, "status", "irr", "hurdle_prices")
    for key in ("reason", "horizon", "solver_status"):
        if key in path:
            result[key] = path[key]
    if path["status"] != "conditional":
        _require(path["reason"].strip(), f"REIT {name} 缺少阻断或不适用原因")
        return result  # Schema requires both IRR and hurdle_prices to be null.

    if name == "five_year":
        assumptions = raw["assumptions"]
        rate = assumptions["exit_discount_rate"]
        _require(rate is not None and rate > -1 and path.get("exit_discount_rate", rate) == rate
                 and assumptions["exit_discount_source"].strip()
                 and assumptions["sale_allowed_source"].strip(), "REIT 五年出售依据不足或折现率冲突")
    if "cash_inflows" in path:
        terminal = "net_liquidation" if name == "lifecycle" else "fund_units_sale"
        exits = [(row["kind"], row["date"]) for row in path["cash_inflows"]
                 if row["kind"] in ("net_liquidation", "fund_units_sale")]
        _require(exits == [(terminal, path["horizon"])], f"REIT {name} 终点现金流不符")

    # Solver status constrains IRR only. Never derive an executable price from formula_price.
    prices = {}
    for key, entry in path["hurdle_prices"].items():
        price = entry["price"]
        _require(price is None or price >= 0, f"REIT {name} 费后价格为负")
        prices[key] = _pick(entry, "price", "cost_exceeds_value")
    _prices({key: entry["price"] for key, entry in prices.items()}, grid)
    result["hurdle_prices"] = prices
    return result


def _reit(raw, grid):
    fund, residual = raw["fund"], raw["residual_sensitivity"]
    shares = fund["shares"]
    _require(shares is None or (type(shares) is int and shares > 0), "REIT 份额须为正整数或空")
    result = {
        **_pick(raw, "as_of", "status", "gaps"),
        **_pick(fund, "exchange", "contract_term", "shares", "shares_as_of"),
        **_pick(residual, "reference_per_unit", "origin"),
        "income": _reit_income(raw),
        "lifecycle": _reit_path(raw, "lifecycle", grid),
        "five_year": _reit_path(raw, "five_year", grid),
        "assumptions": _pick(raw["assumptions"], "growth", "payout", "exit_discount_rate",
                             "payment_schedule"),
    }
    if "refusal" in raw:
        _require(raw["status"] == "unavailable", "REIT 拒估与输出状态冲突")
        result["refusal"] = raw["refusal"]
    appraisal = residual.get("official_appraisal")
    if appraisal is not None:
        result["appraisal_per_unit"] = appraisal["per_unit"]
    if residual["origin"] == "official_observation":
        _require(residual["reference_per_unit"] is not None and
                 residual["reference_per_unit"] == result.get("appraisal_per_unit"),
                 "REIT 官方残值基数与评估依据不符")
    recipe = raw.get("workbench", {}).get("recipe", {})
    if "model_version" in recipe:
        result["model_version"] = recipe["model_version"]
    return result


def _product(raw):
    _require(isinstance(raw, dict), "原件须为 JSON 对象")
    _require(not {"stock", "etf", "reit", "product", "schema"}.intersection(raw),
             "原件混入快照字段或产品对象")
    if raw.get("instrument_type") == "reit" or raw.get("schema_version") == "reit-valuation-3":
        _require(raw.get("instrument_type") == "reit" and raw.get("schema_version") == "reit-valuation-3",
                 "REIT 身份与原件版本冲突")
        _require(not {"target", "valuations", "etf_metrics", "valuation_basis"}.intersection(raw),
                 "REIT 原件混入股基字段")
        return "reit"
    _require(raw["schema_version"] == 2, "无法识别股基原件版本")
    basis = raw["valuation_basis"]
    if basis in ("statement_proxy", "core_estimate"):
        raise ExportError("unsupported", "basis_unsupported", f"当前契约不支持 {basis}")
    if (basis == "etf_index" or raw.get("instrument_type") == "etf" or raw.get("etf_metrics")
            or raw["driver_model"].get("profile") == "etf" or raw["industry"]["profile"] == "etf"):
        return "etf"
    _require(raw.get("instrument_type") in (None, "stock", "equity"), "证券类型冲突")
    target, metrics = raw["target"], raw["target_metrics"]
    _require(metrics["key"] == target["company"], "标的证券身份冲突")
    _require(metrics["price_currency"] == target["price_currency"] and
             metrics["currency"] == target["financial_currency"], "标的指标币种冲突")
    return "stock"


def project_envelope(raw, *, markdown: bytes, raw_bytes: bytes, markdown_path: str,
                     raw_path: str, producer_version: str) -> dict:
    """Project decoded JSON and its original, already decompressed bytes."""
    try:
        product = _product(raw)
        original = json.loads(raw_bytes.decode("utf-8"), object_pairs_hook=_unique_object)
        _require(_same_json(raw, original), "原件字节与输入 JSON 不一致或含非有限数")
        grid = _hurdles(original["hurdles"])
        if product == "reit":
            quote = _reit_quote(original)
            sources = original["input_sources"]
            projection = _reit(original, grid)
        else:
            _require(original["engine_version"] == producer_version, "生产者与引擎版本不符")
            target = original["target"]
            quote = {"symbol": target["company"], "name": target["name"],
                     "currency": target["price_currency"], "price": target["current_price"],
                     "quote_as_of": target["current_price_date"]}
            sources = original["cache_manifest"]
            projection = (_etf if product == "etf" else _stock)(original, target, grid)
        report = markdown.replace(b"\r\n", b"\n")
        _require(report.strip() and b"\r" not in report, "报告为空或换行不合法")
        envelope = {
            "schema": "xborder.export/1", "product": product, "producer_version": producer_version,
            **quote, "hurdles": original["hurdles"],
            "sources": _sources(sources),
            "caveats": _caveats(original["caveats"]),
            "artifacts": {
                "raw": {"path": raw_path, "sha256": sha256(raw_bytes)},
                "markdown": {"path": markdown_path, "sha256": sha256(report),
                             "sections": h2_sections(report)},
            },
            product: projection,
        }
        _check_disclosures(original, sources)
        if "profile_audit" in original:
            from .export_profile import verify

            _require(product == "stock", "配方仅适用于股票")
            envelope.update(schema=export_contract.V2, profile_audit=verify(original, report))
            validator = export_contract.export_validator(export_contract.V2)
        else:
            validator = export_contract.export_validator()
        error = next(validator.iter_errors(envelope), None)
        if error:
            raise ExportError("error", "validation_error", f"{error.json_path}: {error.message}")
        return envelope
    except RuntimeError as exc:
        code = "dependency_error" if "requires" in str(exc) else "validation_error"
        raise ExportError("error", code, str(exc)) from exc
    except (KeyError, TypeError, ValueError, AttributeError, ArithmeticError) as exc:
        raise ExportError("error", "validation_error", f"导出数据无效或缺失字段 {exc}") from exc


@dataclass(frozen=True, slots=True)
class ExportRequest:
    symbol: str
    json_path: str | PathLike[str]
    out_path: str | PathLike[str]
    offline: bool = False
    refresh: bool = False
    profile: dict | None = None


@dataclass(frozen=True, slots=True)
class ExportResult:
    exit_code: int
    receipt: dict


def _preflight(request):
    from .export_publish import package_target

    if not isinstance(request, ExportRequest):
        raise ExportError("error", "invalid_request", "需要 ExportRequest 请求对象")
    if not isinstance(request.symbol, str) or not request.symbol.strip():
        raise ExportError("error", "invalid_request", "证券代码须为非空字符串")
    if not all(isinstance(path, (str, PathLike)) for path in (request.json_path, request.out_path)):
        raise ExportError("error", "invalid_request", "输出路径须为字符串或路径对象")
    if type(request.offline) is not bool or type(request.refresh) is not bool:
        raise ExportError("error", "invalid_request", "offline 和 refresh 须为布尔值")
    if request.offline and request.refresh:
        raise ExportError("error", "invalid_request", "offline 和 refresh 互斥")
    package_target(request.json_path, request.out_path)
    if request.profile is None:
        return
    try:
        profile = request.profile
        frozen = json.loads(json.dumps(profile, allow_nan=False))
        if not isinstance(profile, dict) or not _same_json(profile, frozen):
            raise ValueError("需要 JSON 对象")
    except (TypeError, ValueError, RecursionError) as exc:
        raise ExportError("error", "invalid_profile", f"配方不是有效 JSON 对象：{exc}") from exc
    from .export_profile import validate

    validate(frozen, request.symbol)
    return frozen


def _result(status, product=None, symbol=None, *, warnings=None, error_code=None, message=None):
    published = error_code is None
    artifacts = {"envelope": "envelope.json", "markdown": "report.md", "raw": "bundle.json"}
    receipt = {
        "status": status, "product": product, "symbol": symbol, "producer_version": __version__,
        "published": published, "artifacts": artifacts if published else None,
        "warnings": warnings or [], "error_code": error_code, "message": message,
    }
    usage = status == "unsupported" or error_code in ("invalid_request", "invalid_profile", "invalid_path", "unit_mismatch")
    return ExportResult(0 if published else 2 if usage else 1, receipt)


def _failure(exc, product=None, symbol=None):
    return _result(exc.status, product, symbol, error_code=exc.error_code, message=exc.message)


def _calculate(company, peers, settings, profile=None):
    if company.key == "C38U.SI":
        from . import sg_reit

        args = _report_options(company, settings)
        args.sensitivity_hurdle, args.buy_hurdle, args.sell_hurdle = (
            settings.sensitivity_hurdle, settings.buy_hurdle, settings.sell_hurdle)
        payload = sg_reit.load(args)
        return payload, sg_reit.report(payload)
    if company.key in ("BRK-B", "508091.SS"):
        from .reference_report import load_reference, render

        payload = load_reference(_report_options(company, settings), company.key, settings, company=company)
        return payload, render(payload)
    return _standard_report(company, peers, settings, profile)


def _report_options(company, settings):
    return SimpleNamespace(company=company.key, offline=settings.offline, refresh=settings.force_refresh,
                           assumptions=None, residual_per_unit=None, growth_from_quarters=False)


def _standard_report(company, peers, settings, profile=None):
    if company.is_reit:
        from . import reit_report, reit_workbench

        payload = reit_workbench.load(_report_options(company, settings), company)
        return payload, reit_report.render_reit_report(payload)

    from .cli import report_result
    from .pipeline import build_bundle

    options = {"export_profile": profile} if profile is not None else {}
    bundle = build_bundle(company, settings, auto_peers=peers, **options)
    payload, markdown = report_result(bundle)
    if profile is not None:
        from .export_profile import audit, disclosure

        payload["profile_audit"] = audit(payload, profile)
        return payload, markdown + "\n\n" + disclosure(payload["profile_audit"])
    return payload, markdown


def _identity(company):
    if (company.key == "G3B.SI" and company.is_etf and not company.is_reit
            and company.market == "SG" and company.exchange == "SGX"):
        return "etf", company.key
    if company.is_reit or company.is_etf:
        code, _, suffix = company.key.partition(".")
        exchange = {"SS": "SSE", "SZ": "SZSE"}.get(suffix)
        if company.market != "A" or not exchange or company.exchange != exchange:
            raise ExportError("error", "identity_error", "基金市场、代码与交易所不一致")
        from .ah_quotes import fund_listing
        listing, venue = fund_listing(company.key)
        if venue != exchange or company.is_reit != (listing == code):
            raise ExportError("error", "identity_error", "基金类别与交易所不一致")
        return ("reit" if company.is_reit else "etf"), listing
    if company.instrument_type != "equity":
        raise ExportError("unsupported", "product_unsupported", "不支持该证券类型")
    return "stock", company.key


def _check_identity(company, product, symbol, original, envelope):
    if (envelope["product"] != product or envelope["symbol"] != symbol
            or envelope["currency"] != company.price_currency
            or (product == "reit" and envelope["reit"]["exchange"] != company.exchange)
            or (product == "stock" and original["target_metrics"]["market"] != company.market)):
        raise ExportError("error", "identity_error", "导出原件与选定证券的身份或报价币种不一致")


@research_snapshot()
def export(request: ExportRequest) -> ExportResult:
    """Resolve and calculate once, publishing only a verified complete package."""
    product = symbol = None
    try:
        profile = _preflight(request)
        from .autoprovider import resolve_target
        from .config import settings_for
        from .export_publish import publish_package

        settings = settings_for(offline=request.offline, force_refresh=request.refresh)
        try:
            company, peers = resolve_target(request.symbol.strip(), settings)
        except ValueError as exc:
            raise ExportError("error", "identity_error", str(exc)) from exc
        from .export_fund import ROUTES as FUNDS
        from .export_fund import project_fund

        symbol = "508091" if company.key == "508091.SS" else company.key
        if symbol in FUNDS:
            product, market, exchange, currency, *_ = FUNDS[symbol]
        else:
            product, symbol = _identity(company)
        if profile is not None and product != "stock":
            raise ExportError("unsupported", "profile_unsupported", "配方仅适用于股票")
        if symbol in FUNDS and ((company.market, company.exchange, company.price_currency) != (market, exchange, currency)
                                or company.is_etf != (product == "etf") or company.is_reit != (product == "reit")):
            raise ExportError("error", "identity_error", "基金市场、类型、交易所或币种冲突")
        from .export_reference import ROUTES, project_reference

        requested = request.symbol.strip().upper()
        expected = {"BRK.B": "BRK-B", "508091.SS": "508091"}.get(requested, requested)
        expected = next((s for s in FUNDS if expected == s.split(".")[0]), expected)
        if (expected in ROUTES or expected in FUNDS) and expected != symbol:
            raise ExportError("error", "identity_error", "参考证券与解析结果冲突")
        if symbol in ROUTES and profile is not None:
            raise ExportError("unsupported", "profile_unsupported", "参考包不支持配方")
        payload, report = _calculate(company, peers, settings, deepcopy(profile))
        if not _same_json(profile, payload.get("profile_audit", {}).get("requested")):
            raise ExportError("error", "override_not_applied", "导出原件与请求配方不一致")
        json_text = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)
        markdown = report.replace("\r\n", "\n").encode("utf-8")
        if payload.get("research", {}).get("capability") == "scenario_grid":
            from .export_grid import project_grid
            raw = json_text.encode("utf-8")
            envelope = project_grid(raw, markdown)
            _require(product == envelope["product"] and symbol == envelope["symbol"]
                     and company.price_currency == envelope["currency"], "导出身份不符")
            published = publish_package(envelope, markdown=markdown, raw=raw,
                                        json_path=request.json_path, out_path=request.out_path)
            result = _result("ok", product, symbol, warnings=published["warnings"])
            result.receipt.update(schema=envelope["schema"], reference=False,
                                  envelope_sha256=published["envelope_sha256"])
            return result
        standalone = payload.get("schema_version") == "reference-report-1"
        fund = symbol in FUNDS and not (symbol == "508091" and payload.get("schema_version") == "reit-valuation-3")
        if (fund or standalone or (symbol in ROUTES and product != "reit")
                or (payload.get("quality") or {}).get("reference") is True):
            # Match report --json's UTF-8 text writer, including native newline bytes.
            raw = json_text.replace("\n", linesep).encode("utf-8")
            envelope = project_fund(raw, markdown) if fund else project_reference(raw, markdown)
            if (product != envelope["product"] or symbol != envelope["symbol"]
                    or company.price_currency != envelope["currency"]
                    or (symbol == "BRK-B" and (company.market, company.exchange) != ("US", "NYSE"))):
                raise ExportError("error", "identity_error", "参考原件与证券身份或币种不符")
            published = publish_package(envelope, markdown=markdown, raw=raw,
                                        json_path=request.json_path, out_path=request.out_path)
            warnings = [envelope["meaning"], *envelope["quality"]["limitations"], *published["warnings"]]
            result = _result("ok", product, symbol, warnings=warnings)
            result.receipt.update(reference=envelope["quality"]["reference"], schema=envelope["schema"])
            return result
        raw = json_text.encode("utf-8")
        original = json.loads(raw)
        envelope = project_envelope(original, markdown=markdown, raw_bytes=raw,
                                    markdown_path="report.md", raw_path="bundle.json",
                                    producer_version=__version__)
        _check_identity(company, product, symbol, original, envelope)
        detail = envelope[product]
        warnings = [c["user_text"] for c in envelope["caveats"]]
        if product == "reit":
            status = detail["status"]
            warnings.extend(detail["gaps"])
            if "refusal" in detail:
                warnings.append(detail["refusal"])
        else:
            status = "ok" if "base" in detail["scenarios"] else "unvalued"
            warnings.extend(detail["model_failure"])
        published = publish_package(envelope, markdown=markdown, raw=raw,
                                    json_path=request.json_path, out_path=request.out_path)
        warnings.extend(published["warnings"])
        if profile is not None:
            warnings.extend(envelope["profile_audit"]["warnings"])
        result = _result(status, product, symbol, warnings=warnings)
        # Keep the closed v1/v2 envelope schema. Full records travel in the
        # original bundle and the optional receipt field.
        notices = [c for c in original["caveats"] if c["code"] in ("AH_SOURCE", "AH_SKIP")]
        if notices:
            result.receipt["caveats"] = notices
        if profile is not None:
            result.receipt["profile_hash"] = envelope["profile_audit"]["profile_hash"]
            result.receipt["envelope_sha256"] = published["envelope_sha256"]
        return result
    except QuoteUnavailable as exc:
        failure = exc.failure(symbol)
        result = _result("error", product, symbol, error_code=failure["code"], message=failure["message"])
        result.receipt["caveats"] = failure["caveats"]
        return result
    except ExportError as exc:
        return _failure(exc, product, symbol)
    except Exception as exc:
        logging.getLogger(__name__).exception("XBorder 导出计算失败")
        return _result("error", product, symbol, error_code="calculation_error",
                       message=str(exc) or type(exc).__name__)
