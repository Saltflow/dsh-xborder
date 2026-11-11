"""Synthetic accounting fixtures, never production company data."""

import hashlib
from datetime import date

from xborder.business import required_inputs
from xborder.contract import unit_for

DESCRIPTIONS = {
    "railway": "铁路",
    "ports": "港口",
    "coal_chemical": "煤化工",
    "coal": "coal",
    "oil_gas": "oil_gas",
    "coal_power": "火电",
    "hydro": "水电",
    "wind": "风电",
    "solar": "光伏发电",
    "nuclear": "核电",
    "bank": "银行",
    "insurance_pc": "财产保险",
    "insurance_life": "人寿保险",
    "shipping": "航运",
    "telecom": "电信",
    "internet": "互联网",
    "gaming": "游戏",
    "pharma": "制药",
    "beverage": "白酒",
    "appliances": "家电",
}
VALUES = {
    "freight_tonne_km": 10,
    "capacity_tonne_km": 20,
    "price_per_tonne_km": 10,
    "unit_cost_per_tonne_km": 2,
    "throughput_tonnes": 10,
    "capacity_tonnes": 20,
    "handling_fee": 10,
    "unit_handling_cost": 2,
    "output_volume": 8,
    "product_price": 20,
    "coal_per_unit": 2,
    "energy_per_unit": 1,
    "energy_price": 1,
    "conversion_unit_cost": 2,
    "opex": 1,
    "depreciation": 1,
    "interest": 1,
    "tax_rate": 0.2,
    "capex": 1,
    "working_capital_change": 0,
    "equity_allocation": 0,
    "terminal_multiple": 10,
    "volume": 10,
    "sell_through_volume": 10,
    "price": 10,
    "unit_cost": 2,
    "trade_volume": 2,
    "trade_price": 10,
    "trade_unit_cost": 8,
    "reserves": 1000,
    "reserve_additions": 0,
    "oil_volume": 10,
    "oil_price": 10,
    "gas_volume": 5,
    "gas_price": 5,
    "fx": 1,
    "resource_tax": 1,
    "capacity_mw": 1,
    "utilization_hours": 1000,
    "tariff": 0.001,
    "coal_consumption_t_mwh": 0.1,
    "coal_price": 1,
    "unit_opex_mwh": 0.1,
    "curtailment": 0.1,
    "earning_assets": 100,
    "nim": 0.1,
    "fee_income": 10,
    "loans": 50,
    "credit_loss_rate": 0.01,
    "risk_weighted_assets": 80,
    "minimum_capital_ratio": 0.1,
    "earned_premium": 100,
    "combined_ratio": 0.8,
    "investment_assets": 100,
    "investment_yield": 0.04,
    "insurance_liability_change": 0,
    "required_capital": 10,
    "opening_csm": 100,
    "new_business_csm": 10,
    "csm_release_rate": 0.1,
    "liability_interest": 1,
    "capacity": 10,
    "utilization": 0.8,
    "freight_rate": 10,
    "fuel_volume": 1,
    "fuel_price": 1,
    "lease_cost": 1,
    "users": 10,
    "arpu_monthly": 1,
    "enterprise_revenue": 10,
    "service_cost": 1,
    "ad_revenue_per_user": 2,
    "paying_users": 5,
    "subscription_price": 5,
    "transaction_volume": 100,
    "take_rate": 0.1,
    "research_cost": 1,
    "marketing_cost": 1,
    "spend_per_user": 10,
    "product_availability": 1,
    "channel_inventory_change": 0,
}


def context(profile="coal", years=2):
    year = date.today().year
    text = (
        "Synthetic fixture. Synthetic issuer. "
        + DESCRIPTIONS[profile]
        + ". Numerical assumptions and opening balances are synthetic test inputs."
    )

    def path(key, value, model=""):
        return {
            "values": [value] * years,
            "unit": unit_for(key, model),
            "basis": "assumption",
            "evidence_ids": ["numbers"],
            "rationale": "synthetic fixture assumption",
        }

    paths = {
        s: {key: path(key, VALUES[key], profile) for key in required_inputs(profile)}
        for s in ("low", "base", "high")
    }
    if profile in {"coal", "oil_gas"}:
        for annual in paths.values():
            annual["reserves"]["values"] = [
                1000 - i * (10 if profile == "coal" else 15) for i in range(years)
            ]
    if profile == "insurance_life":
        for paths_for_scenario in paths.values():
            opening = 100
            for i in range(years):
                paths_for_scenario["opening_csm"]["values"][i] = opening
                opening = (opening + 10) * 0.9
    finance_keys = [
        "new_debt",
        "debt_repayment",
        "equity_cash",
        "shares_issued",
        "buyback_cash",
        "shares_bought",
        "head_office_cost",
        "intersegment_revenue",
        "intersegment_cost",
        "intersegment_cashflow",
        "payout",
        "terminal_multiple",
    ]
    return {
        "schema_version": 1,
        "as_of": date(year - 1, 12, 31).isoformat(),
        "years": list(range(year, year + years)),
        "identity": {
            "issuer_id": "synthetic",
            "canonical_name": "Synthetic issuer",
            "listing": {"ticker": "TEST", "exchange": "TEST", "quote_currency": "CNY"},
            "evidence_ids": ["identity"],
        },
        "financial_currency": "CNY",
        "sources": [
            {
                "id": "report",
                "url": "https://example.com/synthetic",
                "locator": "page 1",
                "published_at": date(year - 1, 12, 31).isoformat(),
                "text": text,
                "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
            }
        ],
        "evidence": [
            {
                "id": "business",
                "source_id": "report",
                "quote": DESCRIPTIONS[profile],
                "locator": "page 1",
                "period": str(year),
            },
            {
                "id": "identity",
                "source_id": "report",
                "quote": "Synthetic issuer",
                "locator": "page 1",
                "period": str(year),
            },
            {
                "id": "numbers",
                "source_id": "report",
                "quote": "Numerical assumptions and opening balances are synthetic test inputs.",
                "locator": "page 1",
                "period": str(year),
            },
        ],
        "segments": [
            {
                "id": "operating",
                "evidence_ids": ["business"],
                "basis": "proportionate",
                "ownership": 1,
                "opening": {
                    "equity": 1000,
                    "earning_assets": 100,
                    "investment_assets": 100,
                    "channel_inventory": 10,
                },
                "paths": paths,
                "commercial_date": f"{year - 10}-01-01",
                "asset_granularity": "fleet",
            }
        ],
        "opening": {
            "date": date(year - 1, 12, 31).isoformat(),
            "basis": "actual",
            "rationale": "Synthetic reconciled opening fixture",
            "cash": 1000,
            "debt": 0,
            "equity": 1000,
            "shares": 10,
            "other_net_assets": 0,
            "evidence_ids": ["numbers"],
        },
        "finance": {
            s: {
                key: path(
                    key,
                    0.5 if key == "payout" else 10 if key == "terminal_multiple" else 0,
                )
                for key in finance_keys
            }
            for s in paths
        },
        "quote": {
            "price": 10,
            "date": date(year - 1, 12, 31).isoformat(),
            "fx_quote_to_fin": 1,
            "units_per_share": 1,
            "evidence_ids": ["numbers"],
        },
        "transactions": [],
        "terminal_basis": "sum_of_parts",
    }
