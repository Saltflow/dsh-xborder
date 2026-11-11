"""Business vocabulary and model contracts; never inspect a security code."""

import re

BUSINESSES = {
    "coal": ("coal", "煤炭", "煤矿"),
    "oil_gas": (
        "oil_gas",
        "upstream",
        "oil and gas",
        "oil and natural gas",
        "crude oil",
        "oil and gas trading",
        "油气贸易",
        "原油贸易",
        "油气开采",
        "石油开采",
        "海上油气",
    ),
    "coal_power": ("coal_power", "coal-fired power", "火电", "燃煤发电"),
    "coal_chemical": ("coal_chemical", "coal chemical", "煤化工"),
    "railway": ("railway", "rail freight", "铁路", "鐵路"),
    "ports": ("ports", "port operation", "港口"),
    "hydro": ("hydro", "水电"),
    "wind": ("wind", "风电", "风力发电"),
    "solar": ("solar", "光伏发电", "太阳能发电"),
    "nuclear": ("nuclear", "核电"),
    "bank": ("bank", "retail_bank", "corporate_bank", "megabank", "银行"),
    "insurance_pc": ("insurance_pc", "财产保险", "财险", "property and casualty"),
    "insurance_life": ("insurance_life", "寿险", "人寿保险", "life insurance"),
    "shipping": ("shipping", "航运", "海运"),
    "telecom": ("telecom", "电信", "通信运营"),
    "internet": ("internet", "互联网", "广告平台"),
    "gaming": ("gaming", "游戏"),
    "pharma": ("pharma", "otc", "external_medicine", "医药", "制药", "中药"),
    "beverage": ("beverage", "beverages", "beer", "baijiu", "白酒", "啤酒", "饮料"),
    "appliances": ("appliances", "家电", "家用电器"),
}


def classify_business(description: str, tags=()) -> list[str]:
    text = description.casefold()
    tokens = {str(tag).casefold() for tag in tags}
    matches = []
    for profile, terms in BUSINESSES.items():
        if any(
            term in tokens
            or (
                term in text
                if not term.isascii()
                else re.search(r"(?<![a-z_])" + re.escape(term) + r"(?![a-z_])", text)
            )
            for term in terms
        ):
            matches.append(profile)
    if (
        "coal" in matches
        and any(p in matches for p in {"coal_power", "coal_chemical"})
        and not re.search(
            r"coal mining|coal production|煤炭开采|煤炭生產|煤炭生产", text
        )
    ):
        matches.remove("coal")
    return matches


def profile_from_company(company) -> str:
    # Legacy display adapter only. Actual research selects per evidenced segment.
    matches = classify_business(company.subsector, company.business_tags)
    if len(matches) != 1:
        return "unresolved"
    return matches[0]


COMMON = (
    "opex",
    "depreciation",
    "interest",
    "tax_rate",
    "capex",
    "working_capital_change",
    "equity_allocation",
    "terminal_multiple",
)
MODEL_INPUTS = {
    "railway": (
        "freight_tonne_km",
        "capacity_tonne_km",
        "price_per_tonne_km",
        "unit_cost_per_tonne_km",
    ),
    "ports": (
        "throughput_tonnes",
        "capacity_tonnes",
        "handling_fee",
        "unit_handling_cost",
    ),
    "coal_chemical": (
        "output_volume",
        "capacity",
        "product_price",
        "coal_per_unit",
        "coal_price",
        "energy_per_unit",
        "energy_price",
        "conversion_unit_cost",
    ),
    "coal": (
        "volume",
        "price",
        "unit_cost",
        "trade_volume",
        "trade_price",
        "trade_unit_cost",
        "reserves",
        "reserve_additions",
    ),
    "oil_gas": (
        "oil_volume",
        "oil_price",
        "gas_volume",
        "gas_price",
        "unit_cost",
        "fx",
        "resource_tax",
        "reserves",
        "reserve_additions",
        "trade_volume",
        "trade_price",
        "trade_unit_cost",
    ),
    "coal_power": (
        "capacity_mw",
        "utilization_hours",
        "tariff",
        "coal_consumption_t_mwh",
        "coal_price",
        "unit_opex_mwh",
    ),
    "hydro": (
        "capacity_mw",
        "utilization_hours",
        "tariff",
        "curtailment",
        "unit_opex_mwh",
    ),
    "wind": (
        "capacity_mw",
        "utilization_hours",
        "tariff",
        "curtailment",
        "unit_opex_mwh",
    ),
    "solar": (
        "capacity_mw",
        "utilization_hours",
        "tariff",
        "curtailment",
        "unit_opex_mwh",
    ),
    "nuclear": ("capacity_mw", "utilization_hours", "tariff", "unit_opex_mwh"),
    "bank": (
        "earning_assets",
        "nim",
        "fee_income",
        "loans",
        "credit_loss_rate",
        "risk_weighted_assets",
        "minimum_capital_ratio",
    ),
    "insurance_pc": (
        "earned_premium",
        "combined_ratio",
        "investment_assets",
        "investment_yield",
        "insurance_liability_change",
        "required_capital",
    ),
    "insurance_life": (
        "opening_csm",
        "new_business_csm",
        "csm_release_rate",
        "investment_assets",
        "investment_yield",
        "liability_interest",
        "insurance_liability_change",
        "required_capital",
    ),
    "shipping": (
        "capacity",
        "utilization",
        "freight_rate",
        "fuel_volume",
        "fuel_price",
        "lease_cost",
    ),
    "telecom": ("users", "arpu_monthly", "enterprise_revenue", "service_cost"),
    "internet": (
        "users",
        "ad_revenue_per_user",
        "paying_users",
        "subscription_price",
        "transaction_volume",
        "take_rate",
        "service_cost",
        "research_cost",
        "marketing_cost",
    ),
    "gaming": (
        "paying_users",
        "spend_per_user",
        "product_availability",
        "service_cost",
        "research_cost",
        "marketing_cost",
    ),
    "pharma": ("volume", "price", "unit_cost", "research_cost", "marketing_cost"),
    "beverage": (
        "sell_through_volume",
        "price",
        "unit_cost",
        "marketing_cost",
        "channel_inventory_change",
    ),
    "appliances": (
        "sell_through_volume",
        "price",
        "unit_cost",
        "research_cost",
        "marketing_cost",
        "channel_inventory_change",
    ),
}


def required_inputs(profile: str) -> tuple[str, ...]:
    if profile not in MODEL_INPUTS:
        raise ValueError(f"unsupported business: {profile}")
    return COMMON + MODEL_INPUTS[profile]
