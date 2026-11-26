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
    "fund": "ETF / 指数基金",
}

# Mainland exchange-traded funds: SSE 51/52/56/58 and SZSE 159xxx.  LOF
# 16/18 and REIT 50/508 prefixes are deliberately excluded: they are not ETFs.
ETF_CODE_PREFIXES = ("51", "52", "56", "58", "15")


def normalize_etf_code(raw: str) -> str | None:
    """Return the six-digit ETF code, or ``None`` for a non-ETF input."""

    digits = str(raw).strip().upper().split(".")[0]
    if len(digits) != 6 or not digits.isdigit():
        return None
    return digits if digits.startswith(ETF_CODE_PREFIXES) else None


def is_a_share_etf_code(raw: str) -> bool:
    return normalize_etf_code(raw) is not None


def etf_listing_key(raw: str) -> str:
    """Canonical ``510880.SS`` / ``159915.SZ`` key for an ETF code."""

    digits = normalize_etf_code(raw)
    if digits is None:
        raise ValueError(f"not an A-share ETF code: {raw}")
    return f"{digits}{'.SS' if digits.startswith('5') else '.SZ'}"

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

# Curated peers are built from data/industry_kpis.yaml entries, which already
# carry an explicit business profile.  They only supply the metadata the
# repository needs to load fundamentals; valuation still comes from the same
# providers as any other company.
_PROFILE_SECTORS = {
    "bank": "financial",
    "insurance": "financial",
    "coal": "energy",
    "oil_gas": "energy",
    "coal_power": "energy",
    "renewables": "energy",
    "hydro": "energy",
    "nuclear": "energy",
    "nuclear_platform": "energy",
}


def _company_from_curated(key: str, entry: dict) -> Company | None:
    """Build loadable company metadata from one curated industry entry."""

    from .identity import normalize_listing

    try:
        normalized = normalize_listing(key)
    except ValueError:
        return None
    profile = str(entry.get("profile") or "generic")
    label = str(entry.get("label") or normalized)
    if normalized.endswith(".HK"):
        market, exchange, price_currency = "HK", "HKEX", "HKD"
        eastmoney = normalized
    elif normalized.endswith((".SS", ".SZ")):
        market = "A"
        exchange = "SSE" if normalized.endswith(".SS") else "SZSE"
        price_currency = "CNY"
        eastmoney = normalized.replace(".SS", ".SH")
    else:
        return None
    return Company(
        key=normalized,
        name=label,
        name_en=label,
        market=market,
        exchange=exchange,
        sector=_PROFILE_SECTORS.get(profile, "generic"),
        subsector=profile,
        financial_currency=entry.get("financial_currency", "CNY"),
        price_currency=price_currency,
        fiscal_year_end="12-31",
        yahoo=normalized,
        eastmoney=eastmoney,
        description=f"本地行业资料中同 profile 公司（{profile}）",
        business_tags=(profile,),
    )


def curated_profile_peers(target: Company, profile: str) -> tuple[list[Company], list[str]]:
    """Same-profile peers from the curated industry data, not the fixed pool.

    Used for identity-only issuers (e.g. CGN Power 01816.HK/003816.SZ) whose
    sector-wide static pool only contains coal/oil companies.  The same issuer's
    other listing (A/H) and duplicates are excluded; a short bench is reported
    rather than padded with unrelated industries.
    """

    from .identity import issuer_key, known_company
    from .industry import PROFILE_LABELS, curated_profile_entries

    target_issuer = issuer_key(target)
    peers: list[Company] = []
    seen: set[str] = set()
    excluded: list[str] = []
    for entry in curated_profile_entries(profile):
        key = str(entry.get("key") or "")
        if not key:
            continue
        candidate = known_company(key)
        if candidate is None:
            candidate = _company_from_curated(key, entry)
        if candidate is None:
            continue
        if candidate.key == target.key:
            continue
        if issuer_key(candidate) == target_issuer:
            excluded.append(candidate.key)
            continue
        if candidate.key in seen:
            continue
        peers.append(candidate)
        seen.add(candidate.key)
    notes: list[str] = []
    if excluded:
        notes.append(
            "已排除同一发行人的 A/H 另一上市地或重复公司：" + "、".join(sorted(excluded))
        )
    if not peers:
        notes.append(
            "本地行业资料中没有其他与目标同一 profile（"
            f"{PROFILE_LABELS.get(profile, profile)}）的可比公司"
        )
    return peers, notes


def resolve_company(key: str) -> Company | None:
    """Unified entry point for tickers known in the universe *or* curated data.

    ``--peers`` used to go through ``get_company`` only, so a curated-only ticker
    such as 601985.SS raised KeyError even though automatic peer selection could
    build the same company from ``industry_kpis.yaml``.  Both paths now resolve
    through this function; the selected listing is preserved.
    """

    from .identity import known_company

    company = known_company(key)
    if company is not None:
        return company
    from .industry import curated_company_entry

    entry = curated_company_entry(key)
    if entry is None:
        return None
    return _company_from_curated(entry["key"], entry)


def get_company(key: str) -> Company:
    company = resolve_company(key)
    if company is None:
        raise KeyError(f"company not in universe: {key}")
    return company


def candidates_for(target: Company) -> list[Company]:
    keys = PEER_GROUPS.get(target.sector, [])
    return [COMPANIES[k] for k in keys if k != target.key and k != target.dual_listing]
