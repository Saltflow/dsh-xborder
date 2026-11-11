"""Deterministic annual operating paths and a reconciled financing ledger.

Inputs are explicitly supplied paths, never ticker-specific constants. Monetary
inputs use reporting-currency units (not millions); oil/gas prices and unit costs
use USD per boe, converted by the supplied reporting-currency/USD path.
"""

import calendar
import math
from copy import deepcopy
from datetime import date, timedelta

from .research_context import ResearchGap, validate_context


def bounded(value, lo, hi, name):
    if not lo <= value <= hi:
        raise ResearchGap(
            "invalid_assumption", f"{name}: expected [{lo}, {hi}], got {value}"
        )
    return value


def active_fraction(year, start=None, end=None):
    begin, finish = date(year, 1, 1), date(year + 1, 1, 1)
    if start:
        begin = max(begin, date.fromisoformat(start))
    if end:
        finish = min(finish, date.fromisoformat(end))
    return max(0, (finish - begin).days) / (366 if calendar.isleap(year) else 365)


def operating(profile, p, previous, operating_fraction=1.0, period_fraction=1.0):
    """Return pre-tax revenues/costs and funding requirements before ownership."""
    tax = bounded(p["tax_rate"], 0, 1, "tax_rate")
    revenue = cost = asset_funding = liability_funding = noncash_income = (
        noncash_expense
    ) = required_capital = 0.0
    extra = {}
    if profile == "railway":
        if p["freight_tonne_km"] > p["capacity_tonne_km"]:
            raise ResearchGap(
                "capacity_constraint", "rail freight exceeds available capacity"
            )
        revenue = p["freight_tonne_km"] * p["price_per_tonne_km"]
        cost = p["freight_tonne_km"] * p["unit_cost_per_tonne_km"]
    elif profile == "ports":
        if p["throughput_tonnes"] > p["capacity_tonnes"]:
            raise ResearchGap(
                "capacity_constraint", "port throughput exceeds available capacity"
            )
        revenue = p["throughput_tonnes"] * p["handling_fee"]
        cost = p["throughput_tonnes"] * p["unit_handling_cost"]
    elif profile == "coal_chemical":
        if p["output_volume"] > p["capacity"]:
            raise ResearchGap(
                "capacity_constraint", "chemical output exceeds available capacity"
            )
        revenue = p["output_volume"] * p["product_price"]
        cost = p["output_volume"] * (
            p["coal_per_unit"] * p["coal_price"]
            + p["energy_per_unit"] * p["energy_price"]
            + p["conversion_unit_cost"]
        )
    elif profile == "coal":
        if p["volume"] * period_fraction > p["reserves"]:
            raise ResearchGap(
                "resource_constraint", "coal output exceeds available reserves"
            )
        revenue = p["volume"] * p["price"] + p["trade_volume"] * p["trade_price"]
        cost = p["volume"] * p["unit_cost"] + p["trade_volume"] * p["trade_unit_cost"]
        extra["closing_reserves"] = (
            p["reserves"] + (p["reserve_additions"] - p["volume"]) * period_fraction
        )
    elif profile == "oil_gas":
        volume = p["oil_volume"] + p["gas_volume"]
        if volume * period_fraction > p["reserves"] or p["fx"] <= 0:
            raise ResearchGap("resource_constraint", "invalid oil/gas reserves or FX")
        revenue = (
            p["oil_volume"] * p["oil_price"]
            + p["gas_volume"] * p["gas_price"]
            + p["trade_volume"] * p["trade_price"]
        ) * p["fx"]
        cost = (volume * p["unit_cost"] + p["trade_volume"] * p["trade_unit_cost"]) * p[
            "fx"
        ] + p["resource_tax"]
        extra["closing_reserves"] = (
            p["reserves"] + (p["reserve_additions"] - volume) * period_fraction
        )
    elif profile in {"coal_power", "hydro", "wind", "solar", "nuclear"}:
        bounded(p["utilization_hours"], 0, 8784, "utilization_hours")
        curtailed = bounded(p.get("curtailment", 0), 0, 1, "curtailment")
        generation = (
            p["capacity_mw"]
            * p["utilization_hours"]
            * (1 - curtailed)
            * operating_fraction
        )
        revenue = generation * 1000 * p["tariff"]
        cost = generation * p["unit_opex_mwh"]
        if profile == "coal_power":
            cost += generation * p["coal_consumption_t_mwh"] * p["coal_price"]
        extra["generation_mwh"] = generation * period_fraction
    elif profile == "bank":
        bounded(p["credit_loss_rate"], 0, 1, "credit_loss_rate")
        revenue = (previous["earning_assets"] + p["earning_assets"]) / 2 * p["nim"] + p[
            "fee_income"
        ]
        cost = p["loans"] * p["credit_loss_rate"]
        noncash_expense = cost
        asset_funding = p["earning_assets"] - previous["earning_assets"]
        required_capital = p["risk_weighted_assets"] * p["minimum_capital_ratio"]
    elif profile == "insurance_pc":
        investment = (
            (previous["investment_assets"] + p["investment_assets"])
            / 2
            * p["investment_yield"]
        )
        revenue = p["earned_premium"] + investment
        cost = p["earned_premium"] * p["combined_ratio"]
        asset_funding = p["investment_assets"] - previous["investment_assets"]
        liability_funding = p["insurance_liability_change"]
        required_capital = p["required_capital"]
        extra["investment_income"] = investment * period_fraction
    elif profile == "insurance_life":
        bounded(p["csm_release_rate"], 0, 1, "csm_release_rate")
        if "closing_csm" in previous and not math.isclose(
            previous["closing_csm"], p["opening_csm"], rel_tol=1e-7, abs_tol=1e-6
        ):
            raise ResearchGap(
                "csm_reconciliation", "opening CSM does not equal previous closing CSM"
            )
        release = (p["opening_csm"] + p["new_business_csm"] * period_fraction) * p[
            "csm_release_rate"
        ]
        investment = (
            (previous["investment_assets"] + p["investment_assets"])
            / 2
            * p["investment_yield"]
        )
        revenue, cost = release + investment, p["liability_interest"]
        noncash_income = release
        asset_funding = p["investment_assets"] - previous["investment_assets"]
        liability_funding = p["insurance_liability_change"]
        required_capital = p["required_capital"]
        extra.update(
            closing_csm=p["opening_csm"]
            + (p["new_business_csm"] - release) * period_fraction,
            csm_release=release * period_fraction,
            investment_income=investment * period_fraction,
        )
    elif profile == "shipping":
        bounded(p["utilization"], 0, 1, "utilization")
        revenue = p["capacity"] * p["utilization"] * p["freight_rate"]
        cost = p["fuel_volume"] * p["fuel_price"] + p["lease_cost"]
    elif profile == "telecom":
        revenue = p["users"] * p["arpu_monthly"] * 12 + p["enterprise_revenue"]
        cost = p["service_cost"]
    elif profile == "internet":
        bounded(p["take_rate"], 0, 1, "take_rate")
        revenue = (
            p["users"] * p["ad_revenue_per_user"]
            + p["paying_users"] * p["subscription_price"]
            + p["transaction_volume"] * p["take_rate"]
        )
        cost = p["service_cost"] + p["research_cost"] + p["marketing_cost"]
    elif profile == "gaming":
        bounded(p["product_availability"], 0, 1, "product_availability")
        revenue = p["paying_users"] * p["spend_per_user"] * p["product_availability"]
        cost = p["service_cost"] + p["research_cost"] + p["marketing_cost"]
    elif profile in {"pharma", "beverage", "appliances"}:
        # Manufacturer revenue follows shipments, including channel build/destocking.
        sold = (
            p["volume"]
            if profile == "pharma"
            else p["sell_through_volume"] + p["channel_inventory_change"]
        )
        if sold < 0:
            raise ResearchGap(
                "invalid_assumption", "destocking exceeds consumer demand"
            )
        if profile in {"beverage", "appliances"}:
            channel = (
                previous["channel_inventory"]
                + p["channel_inventory_change"] * period_fraction
            )
            if channel < 0:
                raise ResearchGap(
                    "channel_inventory",
                    "channel destocking exceeds available inventory",
                )
            extra["channel_inventory"] = channel
            extra["shipments"] = sold * period_fraction
        revenue = sold * p["price"]
        cost = sold * p["unit_cost"] + p.get("research_cost", 0) + p["marketing_cost"]
    else:
        raise ResearchGap("model_unsupported", profile)
    if (
        profile in {"coal", "oil_gas"}
        and "closing_reserves" in previous
        and not math.isclose(
            p["reserves"], previous["closing_reserves"], rel_tol=1e-7, abs_tol=1e-6
        )
    ):
        raise ResearchGap(
            "reserve_reconciliation",
            "opening reserves must equal prior closing reserves",
        )
    revenue *= period_fraction
    cost *= period_fraction
    pretax = (
        revenue
        - cost
        - (p["opex"] + p["depreciation"] + p["interest"]) * period_fraction
    )
    # No automatic tax credit for losses; a separate tax-loss model is not assumed.
    income = pretax - max(0, pretax) * tax
    cashflow = (
        income
        + (
            -noncash_income
            + noncash_expense
            + p["depreciation"]
            - p["capex"]
            - p["working_capital_change"]
        )
        * period_fraction
        - asset_funding
        + liability_funding
    )
    return {
        "revenue": revenue,
        "net_income": income,
        "fcf": cashflow,
        "net_asset_change": income - cashflow,
        "required_capital": required_capital,
        "pretax_income": pretax,
        **extra,
    }


def transaction_date(tx, scenario):
    return (
        tx["close_date"] if tx["status"] == "closed" else tx["scenario_dates"][scenario]
    )


def simulate(ctx, scenario="base", include_pending=False):
    opening = ctx["opening"]
    as_of = date.fromisoformat(ctx["as_of"])
    future_start = (as_of + timedelta(days=1)).isoformat()
    cash, debt, equity, shares, other = (
        opening[k] for k in ("cash", "debt", "equity", "shares", "other_net_assets")
    )
    if not math.isclose(cash + other - debt, equity, rel_tol=1e-7, abs_tol=1e-5):
        raise ResearchGap(
            "opening_reconciliation", "cash + other net assets - debt must equal equity"
        )
    prior = {s["id"]: deepcopy(s.get("opening", {})) for s in ctx["segments"]}
    txs = {tx["id"]: tx for tx in ctx.get("transactions", [])}
    segment_equity = {}
    for s in ctx["segments"]:
        tx = txs.get(s.get("transaction_id"))
        not_acquired = (
            tx
            and s.get("transaction_role") == "acquired"
            and not tx["opening_includes_transaction"]
        )
        segment_equity[s["id"]] = (
            0 if not_acquired else s["opening"]["equity"] * s["ownership"]
        )
    rows = []
    for index, year in enumerate(ctx["years"]):
        f = {
            key: curve["values"][index]
            for key, curve in ctx["finance"][scenario].items()
        }
        bounded(f["payout"], 0, 1, "payout")
        for key in (
            "new_debt",
            "debt_repayment",
            "equity_cash",
            "shares_issued",
            "buyback_cash",
            "shares_bought",
            "terminal_multiple",
        ):
            if f[key] < 0:
                raise ResearchGap("invalid_financing", f"{key} must be nonnegative")
        if (f["shares_bought"] > 0) != (f["buyback_cash"] > 0):
            raise ResearchGap(
                "invalid_financing", "repurchases require both cash and shares"
            )
        ni = revenue = fcf = asset_change = capital = 0.0
        details = []
        for segment in ctx["segments"]:
            p = {
                key: curve["values"][index]
                for key, curve in segment["paths"][scenario].items()
            }
            tx = txs.get(segment.get("transaction_id"))
            if segment.get("transaction_id") and tx is None:
                raise ResearchGap("missing_transaction", segment["id"])
            start, end = segment.get("commercial_date"), None
            ownership_start = None
            if tx:
                closing = transaction_date(tx, scenario)
                if tx["status"] == "pending" and not include_pending:
                    if segment.get("transaction_role") == "acquired":
                        continue
                elif segment.get("transaction_role") == "disposed":
                    end = closing
                else:
                    start = max(start or closing, closing)
                    ownership_start = closing
                if (
                    date.fromisoformat(closing).year == year
                    and not tx["opening_includes_transaction"]
                ):
                    if segment.get("transaction_role") == "acquired":
                        segment_equity[segment["id"]] += (
                            segment["opening"]["equity"] * segment["ownership"]
                        )
            fraction = active_fraction(
                year, max(future_start, ownership_start or future_start), end
            )
            operating_time = active_fraction(
                year, max(future_start, start or future_start), end
            )
            if fraction == 0:
                if (
                    tx
                    and segment.get("transaction_role") == "disposed"
                    and (tx["status"] == "closed" or include_pending)
                ):
                    segment_equity[segment["id"]] = 0
                continue
            result = operating(
                segment["profile"],
                p,
                prior[segment["id"]],
                operating_time / fraction,
                fraction,
            )
            prior[segment["id"]] = {**p, **result}
            weight = segment["ownership"]
            revenue += result["revenue"] * weight
            ni += result["net_income"] * weight
            fcf += result["fcf"] * weight
            asset_change += result["net_asset_change"] * weight
            capital += result["required_capital"] * segment["ownership"]
            details.append(
                {
                    "segment_id": segment["id"],
                    "model_id": segment["profile"] + ":1",
                    "ownership": segment["ownership"],
                    "active_fraction": fraction,
                    "parameters": p,
                    "attributable_income": result["net_income"] * weight,
                    **result,
                }
            )
            segment_equity[segment["id"]] += (
                result["net_income"] * weight + p["equity_allocation"]
            )
            if (
                tx
                and segment.get("transaction_role") == "disposed"
                and date.fromisoformat(transaction_date(tx, scenario)).year == year
                and (tx["status"] == "closed" or include_pending)
            ):
                segment_equity[segment["id"]] = 0
        adjustments = (
            f["head_office_cost"] + f["intersegment_revenue"] - f["intersegment_cost"]
        )
        revenue -= f["intersegment_revenue"]
        ni -= adjustments
        cash_adjustment = f["head_office_cost"] + f["intersegment_cashflow"]
        fcf -= cash_adjustment
        asset_change += cash_adjustment - adjustments
        tx_equity = tx_shares = 0.0
        for tx in txs.values():
            if tx["status"] == "pending" and not include_pending:
                continue
            closing = date.fromisoformat(transaction_date(tx, scenario))
            if closing.year == year and not tx["opening_includes_transaction"]:
                cash += tx["acquired_cash"] - tx["cash_consideration"]
                debt += tx["assumed_debt"]
                other += tx["acquired_net_assets"] + tx["goodwill"]
                tx_equity += tx["equity_consideration"] + tx["retained_earnings_effect"]
                tx_shares += tx["purchase_shares"]
            if date.fromisoformat(tx["placement_date"]).year == year and not tx.get(
                "opening_includes_placement", False
            ):
                cash += tx["placement_cash"]
                tx_equity += tx["placement_cash"]
                tx_shares += tx["placement_shares"]
        cash += (
            fcf
            + f["new_debt"]
            - f["debt_repayment"]
            + f["equity_cash"]
            - f["buyback_cash"]
        )
        debt += f["new_debt"] - f["debt_repayment"]
        other += asset_change
        equity += ni + tx_equity + f["equity_cash"] - f["buyback_cash"]
        shares += tx_shares + f["shares_issued"] - f["shares_bought"]
        if debt < -1e-6 or shares <= 0:
            raise ResearchGap(
                "invalid_financing", "negative debt or nonpositive shares"
            )
        requested = max(0, ni) * f["payout"]
        # Capital in a different business is not an implicit bank/insurance injection.
        capacities = {}
        for detail in details:
            available = max(0, detail["attributable_income"])
            if detail["model_id"].split(":")[0] in {
                "bank",
                "insurance_pc",
                "insurance_life",
            }:
                available = min(
                    available,
                    max(
                        0,
                        segment_equity[detail["segment_id"]]
                        - detail["required_capital"] * detail["ownership"],
                    ),
                )
            capacities[detail["segment_id"]] = available
        capacity = sum(capacities.values())
        dividend = min(requested, max(0, cash), max(0, equity - capital), capacity)
        cash -= dividend
        equity -= dividend
        segment_capital_gap = 0.0
        for detail in details:
            allocated = (
                dividend * capacities[detail["segment_id"]] / capacity
                if capacity
                else 0
            )
            segment_equity[detail["segment_id"]] -= allocated
            detail["closing_equity"] = segment_equity[detail["segment_id"]]
            detail["capital_gap"] = max(
                0,
                detail["required_capital"] * detail["ownership"]
                - detail["closing_equity"],
            )
            segment_capital_gap += detail["capital_gap"]
        residual = cash + other - debt - equity
        if not math.isclose(residual, 0, abs_tol=max(1e-5, abs(equity) * 1e-8)):
            raise ResearchGap(
                "ledger_reconciliation", f"balance sheet residual: {residual}"
            )
        rows.append(
            {
                "year": year,
                "discount_years": (date(year, 12, 31) - as_of).days / 365.25,
                "revenue": revenue,
                "net_income": ni,
                "fcf": fcf,
                "cash": cash,
                "debt": debt,
                "other_net_assets": other,
                "equity": equity,
                "shares": shares,
                "eps": ni / shares,
                "bvps": equity / shares,
                "dps": dividend / shares,
                "dividends": dividend,
                "required_capital": capital,
                "funding_gap": max(0, -cash),
                "capital_gap": max(0, capital - equity, segment_capital_gap),
                "dividend_shortfall": requested - dividend,
                "balance_residual": residual,
                "segments": details,
                "financing": f,
            }
        )
    terminal_multiple = ctx["finance"][scenario]["terminal_multiple"]["values"][-1]
    # Equity is limited-liability. Losses are retained above; a negative earnings
    # multiple is not a valid terminal valuation and is reported as a gap.
    terminal_parts = []
    for item in rows[-1]["segments"]:
        profile = item["model_id"].split(":")[0]
        metric = (
            item["closing_equity"]
            if profile in {"bank", "insurance_pc", "insurance_life"}
            else item["attributable_income"]
        )
        terminal_parts.append(
            {
                "segment_id": item["segment_id"],
                "basis": "pb"
                if profile in {"bank", "insurance_pc", "insurance_life"}
                else "pe",
                "metric": metric,
                "multiple": item["parameters"]["terminal_multiple"],
                "value": metric * item["parameters"]["terminal_multiple"],
            }
        )
    corporate_net_assets = equity - sum(segment_equity.values())
    corporate_earnings_cost = (
        rows[-1]["financing"]["head_office_cost"]
        + rows[-1]["financing"]["intersegment_revenue"]
        - rows[-1]["financing"]["intersegment_cost"]
    )
    total_value = (
        sum(p["value"] for p in terminal_parts)
        + corporate_net_assets
        - corporate_earnings_cost * terminal_multiple
    )
    terminal = (
        None
        if any(p["metric"] < 0 for p in terminal_parts) or total_value < 0
        else total_value / shares
    )
    valid = terminal is not None and not any(
        r["funding_gap"] or r["capital_gap"] for r in rows
    )
    return {
        "scenario": scenario,
        "years": rows,
        "terminal_value": terminal,
        "terminal_multiple": terminal_multiple,
        "terminal_basis": ctx["terminal_basis"],
        "terminal_parts": terminal_parts,
        "corporate_net_assets": corporate_net_assets,
        "status": "ok" if valid else "funding_or_terminal_gap",
    }


def present_value(projection, rate):
    if projection["status"] != "ok":
        return None
    return (
        sum(r["dps"] / (1 + rate) ** r["discount_years"] for r in projection["years"])
        + projection["terminal_value"]
        / (1 + rate) ** projection["years"][-1]["discount_years"]
    )


def irr(projection, price):
    if projection["status"] != "ok":
        return None
    low, high = -0.95, 10.0
    if (
        present_value(projection, low) < price
        or present_value(projection, high) > price
    ):
        return None
    for _ in range(120):
        mid = (low + high) / 2
        if present_value(projection, mid) > price:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def run_context(raw, symbol=None, analysis=True):
    ctx = validate_context(raw, symbol)
    results = {s: simulate(ctx, s) for s in ("low", "base", "high")}
    pro_forma = (
        {s: simulate(ctx, s, True) for s in results}
        if any(t["status"] == "pending" for t in ctx.get("transactions", []))
        else {}
    )
    quote = ctx["quote"]
    scale = quote["units_per_share"] / quote["fx_quote_to_fin"]
    for collection in (results, pro_forma):
        for result in collection.values():
            result["hurdle_prices_quote"] = {
                str(r): None
                if present_value(result, r) is None
                else present_value(result, r) * scale
                for r in (0.05, 0.07, 0.09)
            }
            result["irr"] = irr(result, quote["price"] / scale)
    output = {
        "schema_version": 3,
        "generated_at": ctx["as_of"],
        "research_context": ctx,
        "status": "ok"
        if all(r["status"] == "ok" for r in results.values())
        else "partial",
        "valuation_basis": "proportionate_shareholder_cashflow_plus_terminal",
        "scenarios": results,
        "pro_forma": pro_forma,
        "limitations": [
            "Proportionate business ownership basis; not consolidated statutory financial statements.",
            "Sum-of-parts terminal: financial segment PB, operating segment PE, residual corporate net assets at book value minus capitalized corporate costs; all multiples are explicit assumptions.",
        ],
    }
    if analysis:
        output["sensitivity"] = build_sensitivity(ctx)
        output["transaction_matrix"] = transaction_matrix(ctx)
    return output


def parameter_sensitivity(ctx, segment_id, key, factors=(0.9, 1.0, 1.1)):
    ctx = validate_context(ctx)
    rows = []
    for factor in factors:
        changed = deepcopy(ctx)
        segment = next(s for s in changed["segments"] if s["id"] == segment_id)
        path = segment["paths"]["base"][key]
        path["values"] = [v * factor for v in path["values"]]
        reflow_stocks(changed, "base")
        result = run_context(changed, analysis=False)["scenarios"]["base"]
        rows.append(
            {
                "factor": factor,
                "buy_price": result["hurdle_prices_quote"]["0.07"],
                "status": result["status"],
            }
        )
    return rows


AXES = {
    "railway": ("price_per_tonne_km", "unit_cost_per_tonne_km"),
    "ports": ("handling_fee", "unit_handling_cost"),
    "coal_chemical": ("product_price", "coal_price"),
    "coal": ("price", "unit_cost"),
    "oil_gas": ("oil_price", "unit_cost"),
    "coal_power": ("tariff", "coal_price"),
    "hydro": ("utilization_hours", "tariff"),
    "wind": ("utilization_hours", "tariff"),
    "solar": ("utilization_hours", "tariff"),
    "nuclear": ("utilization_hours", "tariff"),
    "bank": ("nim", "credit_loss_rate"),
    "insurance_pc": ("combined_ratio", "investment_yield"),
    "insurance_life": ("csm_release_rate", "investment_yield"),
    "shipping": ("freight_rate", "fuel_price"),
    "telecom": ("arpu_monthly", "users"),
    "internet": ("ad_revenue_per_user", "users"),
    "gaming": ("spend_per_user", "paying_users"),
    "pharma": ("price", "unit_cost"),
    "beverage": ("price", "unit_cost"),
    "appliances": ("price", "unit_cost"),
}


def reflow_stocks(ctx, scenario, include_pending=False):
    """Recompute dependent stock paths after an explicit sensitivity shock."""
    future = (date.fromisoformat(ctx["as_of"]) + timedelta(days=1)).isoformat()
    txs = {t["id"]: t for t in ctx.get("transactions", [])}
    for segment in ctx["segments"]:
        profile = segment["profile"]
        if profile not in {"coal", "oil_gas", "insurance_life"}:
            continue
        paths = segment["paths"][scenario]
        stock_key = "opening_csm" if profile == "insurance_life" else "reserves"
        stock = paths[stock_key]["values"][0]
        start, end = future, None
        tx = txs.get(segment.get("transaction_id"))
        if tx:
            if tx["status"] == "pending" and not include_pending:
                if segment["transaction_role"] == "acquired":
                    continue
            elif segment["transaction_role"] == "acquired":
                start = max(future, transaction_date(tx, scenario))
            else:
                end = transaction_date(tx, scenario)
        for i, year in enumerate(ctx["years"]):
            paths[stock_key]["values"][i] = stock
            fraction = active_fraction(year, start, end)
            if profile == "insurance_life":
                stock = (stock + paths["new_business_csm"]["values"][i] * fraction) * (
                    1 - paths["csm_release_rate"]["values"][i] * fraction
                )
            else:
                volume = (
                    paths["volume"]["values"][i]
                    if profile == "coal"
                    else paths["oil_volume"]["values"][i]
                    + paths["gas_volume"]["values"][i]
                )
                stock += (paths["reserve_additions"]["values"][i] - volume) * fraction


def scenario_price(ctx, include_pending=False, eps_year=None):
    try:
        result = simulate(ctx, "base", include_pending)
        value = present_value(result, 0.07)
        row = next(
            (r for r in result["years"] if r["year"] == eps_year), result["years"][0]
        )
        return {
            "buy_price": None
            if value is None
            else value
            * ctx["quote"]["units_per_share"]
            / ctx["quote"]["fx_quote_to_fin"],
            "eps": row["eps"],
            "eps_year": row["year"],
            "status": result["status"],
        }
    except ResearchGap as error:
        return {
            "buy_price": None,
            "eps": None,
            "status": error.code,
            "reason": str(error),
        }


def build_sensitivity(ctx):
    grids = []
    factors = [0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3]
    for index, segment in enumerate(ctx["segments"]):
        x, y = AXES[segment["profile"]]
        cells = []
        for yf in factors:
            row = []
            for xf in factors:
                changed = deepcopy(ctx)
                paths = changed["segments"][index]["paths"]["base"]
                for key, factor in ((x, xf), (y, yf)):
                    paths[key]["values"] = [v * factor for v in paths[key]["values"]]
                reflow_stocks(changed, "base")
                row.append(scenario_price(changed))
            cells.append(row)
        grids.append(
            {
                "segment_id": segment["id"],
                "model_id": segment["profile"] + ":1",
                "x": x,
                "y": y,
                "factors": factors,
                "cells": cells,
                "basis": "explicit proportional path shocks; not historical percentiles",
            }
        )
    return grids


def transaction_matrix(ctx):
    matrices = []
    for index, tx in enumerate(ctx.get("transactions", [])):
        if tx["status"] != "pending":
            continue
        rows = []
        comparison_year = max(
            date.fromisoformat(d).year for d in tx["scenario_dates"].values()
        )
        for label, closing in tx["scenario_dates"].items():
            for factor in (0.9, 1.0, 1.1):
                changed = deepcopy(ctx)
                event = changed["transactions"][index]
                event["scenario_dates"]["base"] = closing
                event["placement_shares"] = tx["placement_shares"] * factor
                reflow_stocks(changed, "base", True)
                # Fixed placement proceeds: share variation implies a different issue price.
                rows.append(
                    {
                        "date_case": label,
                        "close_date": closing,
                        "placement_shares": event["placement_shares"],
                        "placement_cash": event["placement_cash"],
                        "share_factor": factor,
                        **scenario_price(changed, True, comparison_year),
                    }
                )
        matrices.append(
            {
                "transaction_id": tx["id"],
                "basis": "scenario closing dates x 0.9/1.0/1.1 placement shares at fixed cash proceeds; illustrative sensitivity",
                "cells": rows,
            }
        )
    return matrices
