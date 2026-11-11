"""Curated cross-market company universe and peer-selection rules.

The universe is deliberately small and auditable.  Peer selection is
rule-based (subsector similarity, market diversification, scale proximity),
not a black-box semantic match.  A user can add companies in this file
without touching the valuation engine.
"""

from __future__ import annotations

from .models import Company

SECTOR_LABELS = {
    "energy": "能源（煤炭 / 油气 / 电力）",
    "financial": "金融（银行）",
    "consumer": "消费（白酒 / 啤酒 / 品牌饮料）",
    "generic": "通用经营模型（自动识别行业）",
}

COMPANIES: dict[str, Company] = {
    # ------------------------------------------------------------------
    # Energy
    # ------------------------------------------------------------------
    "601088.SS": Company(
        key="601088.SS",
        name="中国神华",
        name_en="China Shenhua Energy",
        market="A",
        exchange="SSE",
        sector="energy",
        subsector="coal",
        financial_currency="CNY",
        price_currency="CNY",
        fiscal_year_end="12-31",
        yahoo="601088.SS",
        eastmoney="601088.SH",
        dual_listing="01088.HK",
        description=(
            "以煤炭生产销售为核心，配套电力、铁路、港口和煤化工的一体化能源企业；"
            "A/H 两地上市。2025–2026 年推进控股股东煤炭资产注入，股本与可比口径发生变化。"
        ),
        business_tags=("coal", "power", "rail", "port", "coal_chemical", "integrated"),
        scale_hint_usd_bn=45,
    ),
    "601898.SS": Company(
        key="601898.SS",
        name="中煤能源",
        name_en="China Coal Energy",
        market="A",
        exchange="SSE",
        sector="energy",
        subsector="coal",
        financial_currency="CNY",
        price_currency="CNY",
        fiscal_year_end="12-31",
        yahoo="601898.SS",
        eastmoney="601898.SH",
        dual_listing="01898.HK",
        description="煤炭开采、洗选、煤化工及煤矿装备制造；A/H 两地上市，业务结构较神华更偏上游。",
        business_tags=("coal", "coal_chemical", "mining_equipment"),
        scale_hint_usd_bn=25,
    ),
    "601225.SS": Company(
        key="601225.SS",
        name="陕西煤业",
        name_en="Shaanxi Coal Industry",
        market="A",
        exchange="SSE",
        sector="energy",
        subsector="coal",
        financial_currency="CNY",
        price_currency="CNY",
        fiscal_year_end="12-31",
        yahoo="601225.SS",
        eastmoney="601225.SH",
        description="陕西动力煤龙头，资源禀赋好、吨煤成本低，并参股铁路与新能源项目。",
        business_tags=("coal", "rail", "low_cost"),
        scale_hint_usd_bn=20,
    ),
    "0883.HK": Company(
        key="0883.HK",
        name="中国海洋石油",
        name_en="CNOOC",
        market="HK",
        exchange="HKEX",
        sector="energy",
        subsector="oil_gas",
        financial_currency="CNY",
        price_currency="HKD",
        fiscal_year_end="12-31",
        yahoo="0883.HK",
        eastmoney="0883.HK",
        dual_listing="600938.SS",
        description="中国最大海上原油及天然气生产商，上游油气资产为主，成本曲线具全球竞争力；H/A 两地上市。",
        business_tags=("oil", "gas", "upstream", "offshore"),
        scale_hint_usd_bn=100,
    ),
    "0857.HK": Company(
        key="0857.HK",
        name="中国石油",
        name_en="PetroChina",
        market="HK",
        exchange="HKEX",
        sector="energy",
        subsector="oil_gas",
        financial_currency="CNY",
        price_currency="HKD",
        fiscal_year_end="12-31",
        yahoo="0857.HK",
        eastmoney="0857.HK",
        dual_listing="601857.SS",
        description="上下游一体化的油气巨头，上游勘探开发、炼化、销售与天然气管道业务并存；H/A 两地上市。",
        business_tags=("oil", "gas", "integrated", "refining", "downstream"),
        scale_hint_usd_bn=250,
    ),
    # ------------------------------------------------------------------
    # Financials
    # ------------------------------------------------------------------
    "600036.SS": Company(
        key="600036.SS",
        name="招商银行",
        name_en="China Merchants Bank",
        market="A",
        exchange="SSE",
        sector="financial",
        subsector="bank",
        financial_currency="CNY",
        price_currency="CNY",
        fiscal_year_end="12-31",
        yahoo="600036.SS",
        eastmoney="600036.SH",
        dual_listing="03968.HK",
        description="中国领先的零售银行，财富管理与信用卡业务突出；A/H 两地上市，ROE 与估值长期高于国有大行。",
        business_tags=("retail_bank", "wealth_management", "credit_card", "china"),
        scale_hint_usd_bn=150,
    ),
    "000001.SZ": Company(
        key="000001.SZ",
        name="平安银行",
        name_en="Ping An Bank",
        market="A",
        exchange="SZSE",
        sector="financial",
        subsector="bank",
        financial_currency="CNY",
        price_currency="CNY",
        fiscal_year_end="12-31",
        yahoo="000001.SZ",
        eastmoney="000001.SZ",
        description="平安集团旗下全国性股份制银行，零售转型与对公业务并重，资产质量与集团协同是主要变量。",
        business_tags=("retail_bank", "corporate_bank", "china"),
        scale_hint_usd_bn=80,
    ),
    "D05.SI": Company(
        key="D05.SI",
        name="星展集团",
        name_en="DBS Group Holdings",
        market="SG",
        exchange="SGX",
        sector="financial",
        subsector="bank",
        financial_currency="SGD",
        price_currency="SGD",
        fiscal_year_end="12-31",
        yahoo="D05.SI",
        stockanalysis="https://stockanalysis.com/quote/sgx/D05/financials/",
        description="新加坡及亚洲领先的商业银行，零售、机构与财富管理均衡，数字化与高 ROE 是其估值溢价来源。",
        business_tags=("retail_bank", "institutional_bank", "wealth_management", "asia"),
        scale_hint_usd_bn=25,
    ),
    "8306.T": Company(
        key="8306.T",
        name="三菱日联金融集团",
        name_en="Mitsubishi UFJ Financial Group",
        market="JP",
        exchange="TSE",
        sector="financial",
        subsector="bank",
        financial_currency="JPY",
        price_currency="JPY",
        fiscal_year_end="03-31",
        yahoo="8306.T",
        sec_ticker="MUFG",
        description="日本最大金融集团之一，商业银行、信托、证券与海外业务并重；日本利率正常化是近年核心变量。",
        business_tags=("megabank", "japan", "overseas", "wealth_management"),
        scale_hint_usd_bn=70,
    ),
    # ------------------------------------------------------------------
    # Consumer
    # ------------------------------------------------------------------
    "600519.SS": Company(
        key="600519.SS",
        name="贵州茅台",
        name_en="Kweichow Moutai",
        market="A",
        exchange="SSE",
        sector="consumer",
        subsector="baijiu",
        financial_currency="CNY",
        price_currency="CNY",
        fiscal_year_end="12-31",
        yahoo="600519.SS",
        eastmoney="600519.SH",
        description="中国高端酱香型白酒龙头，品牌与产地壁垒极强，飞天茅台批价与渠道库存是核心经营指标。",
        business_tags=("baijiu", "premium", "brand", "china"),
        scale_hint_usd_bn=25,
    ),
    "000858.SZ": Company(
        key="000858.SZ",
        name="五粮液",
        name_en="Wuliangye Yibin",
        market="A",
        exchange="SZSE",
        sector="consumer",
        subsector="baijiu",
        financial_currency="CNY",
        price_currency="CNY",
        fiscal_year_end="12-31",
        yahoo="000858.SZ",
        eastmoney="000858.SZ",
        description="浓香型白酒龙头，普五为核心大单品，品牌力仅次于茅台，渠道改革与产品结构升级是关键。",
        business_tags=("baijiu", "premium", "brand", "china"),
        scale_hint_usd_bn=12,
    ),
    "600809.SS": Company(
        key="600809.SS",
        name="山西汾酒",
        name_en="Shanxi Xinghuacun Fen Wine",
        market="A",
        exchange="SSE",
        sector="consumer",
        subsector="baijiu",
        financial_currency="CNY",
        price_currency="CNY",
        fiscal_year_end="12-31",
        yahoo="600809.SS",
        eastmoney="600809.SH",
        description="清香型白酒龙头，全国化扩张与产品结构升级驱动增长，区域酒企向全国品牌跃迁的代表。",
        business_tags=("baijiu", "premium", "brand", "china", "nationalization"),
        scale_hint_usd_bn=8,
    ),
    "0291.HK": Company(
        key="0291.HK",
        name="华润啤酒",
        name_en="China Resources Beer",
        market="HK",
        exchange="HKEX",
        sector="consumer",
        subsector="beer",
        financial_currency="CNY",
        price_currency="HKD",
        fiscal_year_end="12-31",
        yahoo="0291.HK",
        eastmoney="0291.HK",
        description="中国最大啤酒企业之一，雪花为核心品牌，高端化（喜力）与关厂提效是主要利润驱动。",
        business_tags=("beer", "mass_market", "premiumization", "china"),
        scale_hint_usd_bn=5,
    ),
    "KO": Company(
        key="KO",
        name="可口可乐",
        name_en="The Coca-Cola Company",
        market="US",
        exchange="NYSE",
        sector="consumer",
        subsector="beverages",
        financial_currency="USD",
        price_currency="USD",
        fiscal_year_end="12-31",
        yahoo="KO",
        sec_ticker="KO",
        description="全球品牌饮料龙头，浓缩液与特许经营模式带来高利润率与稳定现金流，是品牌消费品的全球对照。",
        business_tags=("beverages", "brand", "global", "franchise"),
        scale_hint_usd_bn=45,
    ),
}

PEER_GROUPS: dict[str, list[str]] = {
    "energy": ["601088.SS", "601898.SS", "601225.SS", "0883.HK", "0857.HK"],
    "financial": ["600036.SS", "000001.SZ", "D05.SI", "8306.T"],
    "consumer": ["600519.SS", "000858.SZ", "600809.SS", "0291.HK", "KO"],
}

# Same-company cross-listing used for an A/H price-premium cross-check,
# never as an independent peer (that would double count the same business).
DUAL_LISTINGS: dict[str, dict[str, str]] = {
    "601088.SS": {
        "key": "01088.HK",
        "name": "中国神华 H",
        "yahoo": "1088.HK",
        "price_currency": "HKD",
    },
    "600036.SS": {
        "key": "03968.HK",
        "name": "招商银行 H",
        "yahoo": "3968.HK",
        "price_currency": "HKD",
    },
    "0883.HK": {
        "key": "600938.SS",
        "name": "中国海油 A",
        "yahoo": "600938.SS",
        "price_currency": "CNY",
    },
}


def get_company(key: str) -> Company:
    from .identity import known_company
    company = known_company(key)
    if company is None:
        raise KeyError(f"company identity not in registry: {key}")
    return company


def candidates_for(target: Company) -> list[Company]:
    keys = PEER_GROUPS[target.sector]
    return [COMPANIES[k] for k in keys if k != target.key and k != target.dual_listing]
