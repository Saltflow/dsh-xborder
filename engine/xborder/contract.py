"""Public extraction contract shared with the DSH research adapter."""

from .business import MODEL_INPUTS, required_inputs

RATIOS = {
    "tax_rate",
    "nim",
    "credit_loss_rate",
    "minimum_capital_ratio",
    "combined_ratio",
    "investment_yield",
    "csm_release_rate",
    "curtailment",
    "utilization",
    "take_rate",
    "product_availability",
    "payout",
}
QUANTITIES = {
    "volume",
    "trade_volume",
    "oil_volume",
    "gas_volume",
    "reserves",
    "reserve_additions",
    "capacity",
    "fuel_volume",
    "users",
    "paying_users",
    "channel_inventory_change",
    "sell_through_volume",
    "output_volume",
    "shares_issued",
    "shares_bought",
}
UNIT_PRICES = {
    "price",
    "unit_cost",
    "trade_price",
    "trade_unit_cost",
    "freight_rate",
    "arpu_monthly",
    "ad_revenue_per_user",
    "subscription_price",
    "spend_per_user",
    "product_price",
    "conversion_unit_cost",
}


def unit_for(key, profile=""):
    if key in RATIOS:
        return "ratio"
    if key in QUANTITIES:
        return "units"
    if key == "terminal_multiple":
        return "multiple"
    if profile == "oil_gas" and key in {
        "oil_price",
        "gas_price",
        "unit_cost",
        "trade_price",
        "trade_unit_cost",
    }:
        return "USD/boe"
    if key in UNIT_PRICES:
        return "currency/unit"
    return {
        "freight_tonne_km": "tonne-km",
        "capacity_tonne_km": "tonne-km",
        "price_per_tonne_km": "currency/tonne-km",
        "unit_cost_per_tonne_km": "currency/tonne-km",
        "throughput_tonnes": "tonnes",
        "capacity_tonnes": "tonnes",
        "handling_fee": "currency/tonne",
        "unit_handling_cost": "currency/tonne",
        "coal_per_unit": "tonnes/unit",
        "energy_per_unit": "MWh/unit",
        "energy_price": "currency/MWh",
        "capacity_mw": "MW",
        "utilization_hours": "hours",
        "tariff": "currency/kWh",
        "coal_consumption_t_mwh": "tonnes/MWh",
        "coal_price": "currency/tonne",
        "unit_opex_mwh": "currency/MWh",
        "fx": "currency/USD",
    }.get(key, "currency")


def contract():
    return {
        "schema_version": 1,
        "required_top_level": [
            "schema_version",
            "as_of",
            "identity",
            "financial_currency",
            "years",
            "sources",
            "evidence",
            "segments",
            "opening",
            "finance",
            "quote",
            "transactions",
            "terminal_basis",
        ],
        "identity": "Host identity object, plus evidence_ids proving issuer, listing and currency. Never change selected ticker.",
        "sources": "Host-owned report bodies; use their ids. Host preserves original bodies and hashes.",
        "evidence": "[{id,source_id,quote,locator,period}]. quote must be a literal substring of the supplied source text.",
        "segments": "[{id,evidence_ids,basis:'proportionate',ownership,opening,paths:{low:{parameter:path},base:{...},high:{...}},commercial_date?,asset_granularity?,transaction_id?,transaction_role?}]. Each segment evidence describes one operating business. Split insurance life/P&C, generation types, and mixed businesses. Identity alone is not business evidence.",
        "path": "{values:[one finite number per forecast year],unit,basis:actual|guidance|historical_estimate|assumption,rationale,evidence_ids,year_basis?:[basis per year],guidance_years?:[disclosed forecast years],sample_periods?:[historical sample periods],estimation_method?}. Forecast bases can only be guidance/historical_estimate/assumption, never actual. Guidance must have an explicit year horizon; use year_basis to distinguish short-term guidance from later assumptions. Historical estimates require real sample periods and methodology. No missing numeric inputs may be replaced by zero. A documented not-applicable item can explicitly be zero with evidence and rationale. Historical observations must not be portrayed as future actuals. Mark future paths as guidance or assumption. Do not create financial estimates without stating the assumptions and source basis.",
        "models": {
            name: {key: unit_for(key, name) for key in required_inputs(name)}
            for name in MODEL_INPUTS
        },
        "opening": "{date,basis:actual|estimate,rationale,cash,debt,equity,shares,other_net_assets,evidence_ids}; date must equal as_of; explicitly bridge older disclosed balances to the research date, label estimates and retain evidence. reporting-currency units, not millions. cash+other_net_assets-debt=equity. Proportionate parent-equivalent basis must reconcile to disclosed financials; don't invent reconciliation.",
        "segment_opening": "Every segment requires equity on its unweighted 100% ownership basis; beverage/appliance segments also require channel_inventory units; bank also requires earning_assets; insurers require investment_assets. All values refer to opening.date. Forecast begins with the remaining current calendar year (next year when as_of is December 31), then consecutive years. Operating flow inputs are annualized rates prorated by remaining days/ownership period; year-end asset stocks, capital requirements, equity_allocation and insurance_liability_change are period balances/changes and are not prorated. Supply closing reserves and CSM consistent with that prorating. Financial rates are annualized; commissioning only prorates production, not construction costs. equity_allocation paths are parent-attributable capital allocated from corporate balances, not additional external financing.",
        "finance": "{low:{parameter:path},base:{...},high:{...}} with exactly new_debt,debt_repayment,equity_cash,shares_issued,buyback_cash,shares_bought,payout,head_office_cost,intersegment_revenue,intersegment_cost,intersegment_cashflow,terminal_multiple. Intersegment cashflow elimination is separate from revenue/cost and net-profit elimination; unrealized profit is not automatically cash. Finance paths are explicit future-period amounts, including remaining first-year costs and eliminations; show any modelling limitation. Transaction funding must not also appear in financing paths.",
        "quote": "{price,date,fx_quote_to_fin,units_per_share,evidence_ids}; fx is reporting currency / quote currency. Evidence must identify the quotation date and selected security.",
        "transactions": "[{id,status:closed|pending,close_date or scenario_dates:{low,base,high},placement_date,opening_includes_transaction,opening_includes_placement,cash_consideration,acquired_cash,goodwill,equity_consideration,retained_earnings_effect,assumed_debt,acquired_net_assets,purchase_shares,placement_cash,placement_shares,evidence_ids,listed_history:[],asset_history:[],pro_forma_history:[]}]. Separate histories contain sourced observations, never concatenate them. acquired_net_assets is the signed change in other net assets excluding cash, debt and goodwill. Disposals are negative asset/debt/cash changes and cash sale proceeds are negative cash_consideration. Net assets + acquired_cash + goodwill - assumed_debt - cash_consideration must equal equity_consideration + retained_earnings_effect. Explicitly source share consideration, goodwill and any disposal gain/common-control equity adjustment; do not infer balancing figures or zeros. All transaction amounts are parent-attributable; segment opening equity is 100% basis. pending transactions are separate pro forma projections. transaction_role acquired/disposed controls entry and exit of linked segments.",
        "power": "commercial_date (ISO full date) and asset_granularity unit/project/fleet required. Annual utilization is full-year operating hours; simulation prorates for commissioning/closing, never pre-prorate paths.",
        "units": "All money in financial_currency units except explicitly USD/boe inputs. oil_volume, gas_volume and oil/gas trade_volume all use boe. Beverage/appliance sell_through_volume is consumer demand; manufacturer shipments equal sell-through plus channel_inventory_change, and opening channel inventory must support destocking. Use the exact unit vocabulary. Interest, depreciation, capex and opex are separate; do not include them again in unit cost or combined ratio.",
        "terminal_basis": "sum_of_parts. Financial segment terminal values use closing segment equity times its terminal_multiple; operating segments use attributable income times their terminal_multiple. Residual corporate net assets are at book value minus corporate earnings costs capitalized at the finance terminal_multiple. Explicitly reconcile segment opening equities to corporate balances; do not invent allocations.",
        "failure": "If essential source, identity, business or numerical inputs cannot be established, return {gaps:[specific reasons], evidence:[verified items], segments:[verified partial segments]}. Do not generate plausible values to satisfy the schema.",
    }
