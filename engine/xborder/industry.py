"""Sector-aware operating KPI panels.

Tier 1 is intentionally cheap: gross margin is taken from the same seven-year
fundamental history already used by the valuation, and is never inferred from a
single report.  Tier 2 is a small auditable layer: bank ratios come from the
Eastmoney F10 main-indicator table; coal/oil/insurance/nuclear values come from
explicitly sourced annual-report or transaction data.  Missing values stay
missing and are shown as partial coverage.

Curation safety: a local curated profile may be older than the company's
current industry metadata.  It is still preferred for modelling continuity, but
``profile_conflict`` surfaces the disagreement explicitly instead of silently
overriding newer industry information.
"""

from __future__ import annotations

import statistics
from functools import lru_cache
from math import isfinite
from typing import Any

import yaml

from .config import PROJECT_ROOT
from .mineral import resource_activity
from .models import Company, CompanyHistory

INDUSTRY_DATA = PROJECT_ROOT / "data" / "industry_kpis.yaml"

PROFILE_LABELS = {
    "mineral_mining": "固体矿产开采",
    "resource_downstream": "资源加工与服务",
    "coal": "煤炭",
    "oil_gas": "油气",
    "coal_power": "煤电",
    "renewables": "风光",
    "hydro": "水电",
    "nuclear_platform": "核电平台",
    "nuclear": "核电运营",
    "bank": "银行",
    "insurance": "保险",
    "shipping": "航运",
    "telecom": "电信",
    "internet": "互联网",
    "gaming": "游戏",
    "otc": "OTC",
    "external_medicine": "外用药",
    "baijiu": "白酒/饮料",
    "appliances": "家电",
    "generic": "通用",
}

# Industry metadata keywords only; never security codes or company names.
INDUSTRY_PROFILE_RULES = {
    "bank": ("银行", "城商行", "retail_bank", "corporate_bank", "megabank"),
    "insurance": ("保险", "insurance"),
    "coal": ("煤炭", "煤矿"),
    "oil_gas": ("综合油气", "综合石油", "综合性油气"),
    "nuclear": ("核电",),
    "hydro": ("水电",),
    "coal_power": ("火电", "煤电"),
    "renewables": ("风电", "光伏", "新能源发电"),
    "shipping": ("航运", "海运"),
    "telecom": ("电信", "通信运营"),
    "internet": ("互联网", "互动媒体"),
    "gaming": ("游戏",),
    "otc": ("中药", "非处方药"),
    "external_medicine": ("外用药",),
    "baijiu": ("白酒", "啤酒", "饮料", "beer", "beverages"),
    "appliances": ("家电", "家用电器"),
    "generic": ("电子", "半导体", "集成电路", "通信设备", "通信传输设备",
                "光学元件", "光模块", "光器件", "软件", "计算机设备", "算力"),
}
UNKNOWN_INDUSTRIES = {
    "", "other", "unknown", "unclassified", "generic", "none", "null", "n/a", "--", "-",
    "未知", "行业未知", "未分类", "行业未分类", "不明确", "其他", "其它",
}
FINANCIAL_PROXY_NOTE = "财务代理，未使用专用经营模型"

BANK_FIELDS = (
    ("net_interest_margin", "净息差", "NET_INTEREST_MARGIN"),
    ("npl_ratio", "不良率", "NONPERLOAN"),
    ("provision_ratio", "拨贷比", "LOAN_PROVISION_RATIO"),
    ("core_tier1", "核心一级资本充足率（CET1）", "HXYJBCZL"),
    ("tier1", "一级资本充足率", "FIRST_ADEQUACY_RATIO"),
    ("roe", "加权ROE", "ROEJQ"),
)

MAX_YEARS = 7

# Profiles that describe the same underlying business for peer/industry
# comparison purposes.  ``nuclear_platform`` (pre-listing nuclear assets) and
# ``nuclear`` (listed nuclear operator) are both nuclear comparables.
PROFILE_FAMILY = {
    "nuclear_platform": "nuclear",
}


def profile_family(profile: str) -> str:
    return PROFILE_FAMILY.get(profile, profile)


def mined_products(company: Company) -> set[str]:
    products = _curated_company(company).get("mined_products")
    if products:
        return set(products)
    # The industry leaf identifies a peer's main product. A commodity merely
    # mentioned in its corporate description may instead be a consumable.
    leaf = (company.subsector or "").lower()
    names = {"gold": ("黄金", "金矿", "gold"), "copper": ("铜", "copper"),
             "potash": ("钾", "potash"), "iron": ("铁矿", "iron ore"),
             "phosphate": ("磷矿", "phosphate"), "lithium": ("锂", "lithium"),
             "uranium": ("铀", "uranium"), "bauxite": ("铝土", "bauxite"),
             "silver": ("银矿", "silver"), "limestone": ("石灰石", "limestone")}
    return {product for product, labels in names.items() if any(label in leaf for label in labels)}


def _normalize_key(key: str) -> str:
    text = str(key or "").upper()
    if text.endswith(".HK"):
        code = text[:-3].zfill(5)
        return f"{code}.HK"
    return text


def _metadata_profile(company: Company) -> str | None:
    """Profile implied by the company's own sector/subsector metadata."""

    text = str(company.subsector or "").strip().casefold()
    if text in UNKNOWN_INDUSTRIES:
        return None
    if text in PROFILE_LABELS and text != "generic":
        return text
    activity = resource_activity(text, company.description)
    if activity:
        return activity
    matches = [key for key, terms in INDUSTRY_PROFILE_RULES.items()
               if key != "generic" and any(t in text for t in terms)]
    if len(matches) > 1:
        # Conflicting specialized profiles still require clarification.
        return None
    if matches:
        return matches[0]
    if any(term in text for term in INDUSTRY_PROFILE_RULES["generic"]):
        return "generic"
    # A meaningful source industry without a dedicated profile is not unknown.
    return "generic"


def profile_for(company: Company) -> str:
    classification = company.identity_metadata.get("classification", {})
    if classification.get("basis") and classification.get("profile") in PROFILE_LABELS:
        return classification["profile"]
    # Reuse sourced local business metadata; never refetch its report here.
    curated = _curated_company(company).get("profile")
    if curated in PROFILE_LABELS and curated != "generic":
        return curated
    metadata = _metadata_profile(company)
    if metadata is not None:
        return metadata
    raise ValueError(f"主营行业无法明确识别：{company.subsector!r}；请补充行业资料")


def profile_conflict(company: Company) -> dict[str, Any] | None:
    """Explicitly report a curated-vs-metadata profile disagreement.

    ``profile_for`` keeps the curated profile first for modelling continuity,
    but a newer company industry metadata value that points at a different
    business must be surfaced, not silently overridden.  Returns ``None`` when
    there is no curated profile, no identifiable metadata, or both agree.
    """

    curated = _curated_company(company).get("profile")
    if curated not in PROFILE_LABELS or curated == "generic":
        return None
    metadata = _metadata_profile(company)
    if metadata is None or metadata == curated:
        return None
    return {
        "curated": curated,
        "metadata": metadata,
        "curated_label": PROFILE_LABELS.get(curated, curated),
        "metadata_label": PROFILE_LABELS.get(metadata, metadata),
        "message": "本地画像与行业元数据冲突，需复核",
    }


def curated_company_entry(key: str) -> dict[str, Any] | None:
    """Return one curated company entry for ``key`` (any A/H/curated ticker)."""

    from .identity import normalize_listing

    try:
        normalized = normalize_listing(key)
    except ValueError:
        normalized = str(key).strip().upper()
    companies = _curated_data().get("companies") or {}
    for raw_key, entry in companies.items():
        if not isinstance(entry, dict):
            continue
        try:
            candidate = normalize_listing(str(raw_key))
        except ValueError:
            candidate = str(raw_key).strip().upper()
        if candidate == normalized or str(raw_key).strip().upper() == str(key).strip().upper():
            return {"key": candidate, **entry}
    return None


def curated_profile_entries(profile: str) -> list[dict[str, Any]]:
    """Curated companies sharing one profile family, for peer selection."""

    family = profile_family(profile)
    entries: list[dict[str, Any]] = []
    companies = _curated_data().get("companies") or {}
    for key, entry in companies.items():
        if not isinstance(entry, dict):
            continue
        entry_profile = entry.get("profile")
        if not entry_profile or profile_family(str(entry_profile)) != family:
            continue
        entries.append({"key": str(key), **entry})
    return entries


def _number(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _stats(points: list[dict[str, Any]]) -> dict[str, Any]:
    values = [point["value"] for point in points if point.get("value") is not None]
    if not values:
        return {
            "latest": None,
            "median": None,
            "trimmed_mean": None,
            "coverage": f"0/{len(points)}",
            "status": "missing",
        }
    ordered = sorted(values)
    trimmed = ordered
    if len(ordered) >= 5:
        trimmed = ordered[1:-1]
    return {
        "latest": points[-1]["value"] if points[-1].get("value") is not None else None,
        "median": statistics.median(values),
        "trimmed_mean": statistics.fmean(trimmed),
        "coverage": f"{len(values)}/{len(points)}",
        "status": "ok" if len(values) == len(points) else "partial",
    }


def _gross_margin_series(history: CompanyHistory) -> list[dict[str, Any]]:
    points: list[dict[str, Any]] = []
    for year in history.years:
        value = year.gross_margin
        if value is not None and value > -1:
            points.append(
                {
                    "period": f"FY{year.year}",
                    "year": year.year,
                    "value": value,
                    "source": year.sources.get("gross_margin", "financial statements"),
                }
            )
    return points


def _peer_median(peers: list[CompanyHistory], section: str = "gross_margin") -> list[dict[str, Any]]:
    by_year: dict[int, list[float]] = {}
    for peer in peers:
        if peer.company.is_financial:
            continue
        for point in _gross_margin_series(peer):
            by_year.setdefault(point["year"], []).append(point["value"])
    return [
        {
            "period": f"FY{year}",
            "year": year,
            "value": statistics.median(values),
        }
        for year, values in sorted(by_year.items())
        if values
    ]


def _margin_definition(company: Company) -> str:
    """Which statement line supplies the denominator-side cost of sales."""

    if company.market == "HK":
        return "hk_operating_expense"
    if company.market == "A":
        return "a_share_operating_cost"
    return "statement_gross_margin"


MARGIN_DEFINITION_LABELS = {
    "a_share_operating_cost": (
        "A股营业成本口径（毛利=营业总收入-营业成本，营业成本含折旧摊销）"
    ),
    "hk_operating_expense": (
        "港股营运支出口径（毛利=营运收入-营运支出；是否含折旧摊销/销售/减值需按公司逐项核对）"
    ),
    "statement_gross_margin": "报表披露毛利率口径",
}


def gross_margin_panel(
    target: CompanyHistory, peers: list[CompanyHistory]
) -> dict[str, Any]:
    if target.company.is_financial:
        return {
            "key": "gross_margin",
            "label": "毛利率",
            "unit": "%",
            "points": [],
            "peer_median": [],
            "latest": None,
            "median": None,
            "trimmed_mean": None,
            "coverage": "0/0",
            "status": "not_applicable",
            "reason": "金融企业没有可比的销售毛利率，使用 Tier2 行业指标。",
        }
    points = _gross_margin_series(target)[-MAX_YEARS:]
    stats = _stats(points)
    definitions = sorted(
        {
            _margin_definition(item.company)
            for item in [target, *peers]
            if not item.company.is_financial
        }
    )
    return {
        "key": "gross_margin",
        "label": "毛利率",
        "unit": "%",
        "points": points,
        "peer_median": _peer_median(peers),
        **stats,
        "source": "financial statements / Eastmoney F10 gross margin",
        "definition": _margin_definition(target.company),
        "definitions": definitions,
        "note": "毛利率是 Tier1 代理变量；不能替代桶油成本、吨煤成本或 COR。",
    }


def _annual_bank_rows(provider: Any, company: Company, quarterly=False) -> list[dict[str, Any]]:
    from .providers.eastmoney import A_MAIN

    secucode = company.eastmoney or company.key
    if secucode.endswith(".SS"):
        secucode = f"{secucode[:-3]}.SH"
    rows = provider._a_report(A_MAIN, secucode)
    if quarterly:
        return rows
    annual = [
        row
        for row in rows
        if str(row.get("REPORT_DATE", ""))[5:10] == "12-31"
    ]
    annual.sort(key=lambda row: str(row.get("REPORT_DATE", "")))
    return annual[-MAX_YEARS:]


def bank_panel(provider: Any, company: Company, as_of=None) -> dict[str, Any]:
    from .identity import identity_payload, issuer_key, known_company
    from .util import parse_date
    source_company, reuse = company, []
    try:
        if company.market == "HK":
            candidates = [known_company(key) for key in identity_payload(company).get("listings", [])
                          if key.endswith((".SS", ".SZ"))]
            candidates = [c for c in candidates if c and issuer_key(c) == issuer_key(company)]
            if len(candidates) != 1:
                raise ValueError("未核实唯一的同发行人A股经营资料映射；H股NIM年度序列不可用")
            source_company = candidates[0]
            if source_company.financial_currency != company.financial_currency:
                raise ValueError("A/H财报币种不一致，经营指标口径未核实，不能复用")
        from .bank_operating import indexed, operating_inputs
        all_rows = list(indexed(_annual_bank_rows(provider, source_company, quarterly=True), as_of).values())
        rows = [r for r in all_rows if str(r.get("REPORT_DATE", ""))[5:10] == "12-31"][-MAX_YEARS:]
        if source_company is not company:
            code = (source_company.eastmoney or source_company.key).replace(".SS", ".SH")
            if not rows or any(r.get("SECUCODE") != code for r in rows):
                raise ValueError("A股经营来源返回的证券身份不匹配，不能复用")
            if any(r.get("_source", {}).get(k) for r in rows for k in ("stale", "refresh_failed")):
                raise ValueError("A股经营指标来源已过期或刷新失败，不能复用为当前经营证据")
            eligible = []
            for row in rows:
                notice = parse_date(str(row.get("NOTICE_DATE") or "")[:10])
                updated = parse_date(str(row.get("UPDATE_DATE") or "")[:10])
                if as_of and notice and notice <= as_of and (not updated or updated <= as_of):
                    eligible.append(row)
            rows = eligible
            if not any(_number(r.get("NET_INTEREST_MARGIN")) is not None for r in rows):
                raise ValueError("A股来源缺少报价日前已披露且可核验日期的NIM年度序列，不能复用")
            dates = [str(r["REPORT_DATE"])[:10] for r in rows]
            text = (f"使用 A 股报表口径的经营指标：{company.key} 与 {source_company.key} 为同一登记发行人；"
                    f"复用 {dates[0]} 至 {dates[-1]} 的NIM、不良率、拨贷比、资本充足率及ROE可得字段。"
                    "H股证券代码不适用于A股F10查询；报价、币种及估值仍按所选H股独立计算，未换算A股估值填入H股。")
            reuse = [dict(code="R05", severity="warning", action="reuse_issuer_operating_metrics", status="reused",
                trigger="hk_listing_on_a_share_kpi_endpoint", user_text=text,
                reason="已登记同发行人A/H关系且财报币种一致，来源证券及披露日期通过核验；仅复用经营指标",
                original_input=company.key, replacement_input=source_company.key,
                source="Eastmoney F10 RPT_F10_FINANCE_MAINFINADATA；发行人依据：XBorder A/H身份登记（登记日期未知）",
                as_of=dates[-1], issuer_id=issuer_key(company),
                observations=[{k: r.get(k) for k in ("SECUCODE", "ORG_CODE", "REPORT_DATE", "NOTICE_DATE", "UPDATE_DATE", "_source",
                              *(field for _, _, field in BANK_FIELDS))} for r in rows],
                affected=["NIM", "不良率", "拨贷比", "资本充足率", "ROE", "三情景经营参数"])]
    except Exception as error:  # provider/cache/network failures stay explicit
        return {
            "key": "bank",
            "label": "银行",
            "status": "unavailable",
            "reason": f"F10 主要指标不可用：{error}",
            "selected_security": company.key, "source_security": source_company.key,
            "metrics": [],
        }
    metrics: list[dict[str, Any]] = []
    for key, label, field in BANK_FIELDS:
        points = []
        for row in rows:
            value = _number(row.get(field))
            if isinstance(row.get(field), bool) or (value is not None and not isfinite(value)):
                value = None
            if value is None:
                points.append(dict(period=f"FY{str(row.get('REPORT_DATE', ''))[:4]}",
                                   year=int(str(row["REPORT_DATE"])[:4]), value=None,
                                   period_end=str(row["REPORT_DATE"])[:10], field=field))
                continue
            # F10 ratio fields are percentage points; panels store fractions.
            value = value / 100.0
            points.append(
                {
                    "period": f"FY{str(row.get('REPORT_DATE', ''))[:4]}",
                    "year": int(str(row.get("REPORT_DATE", ""))[:4]),
                    "value": value,
                    "period_end": str(row.get("REPORT_DATE") or "未知")[:10],
                    "notice_date": str(row.get("NOTICE_DATE") or "未知")[:10],
                    "field": field,
                }
            )
        stats = _stats(points)
        metrics.append(
            {
                "key": key,
                "label": label,
                "unit": "%",
                "points": points,
                **stats,
                "source": "Eastmoney F10 RPT_F10_FINANCE_MAINFINADATA",
                "field": field,
            }
        )
    from .bank_capital import inputs_from_row
    from .providers.eastmoney import A_INCOME
    income, income_error = [], None
    try:
        income = provider._a_report(A_INCOME, (source_company.eastmoney or source_company.key).replace(".SS", ".SH"))
    except Exception as error:
        income_error = f"信用减值来源失败：{error}"
    operating = operating_inputs(all_rows, income, as_of, income_error)
    for key, label, points in (("credit_cost", "年化信用成本率（集团减值代理）", operating["credit"][-28:]),
                               ("nim_quarter_proxy", "单季NIM等权近似（非披露值）", operating["nim"][-8:])):
        metrics.append(dict(key=key, label=label, unit="%", points=points, **_stats(points),
                            source=operating["source"], note=operating["policy"]))
    return {
        "key": "bank",
        "label": "银行",
        "status": "ok" if metrics else "missing",
        "metrics": metrics,
        "caveats": reuse,
        "capital_inputs": inputs_from_row(rows[-1] if rows else {}),
        "operating_inputs": operating,
        "selected_security": company.key, "source_security": source_company.key,
        "notes": [
            "核心一级资本CET1使用HXYJBCZL；一级资本使用FIRST_ADEQUACY_RATIO，分别展示，缺失保持未知。",
            "集团信用减值/平均贷款为信用成本代理；存款专属利息成本不可得，不以集团利息支出替代。",
        ],
    }


@lru_cache(maxsize=1)
def _curated_data() -> dict[str, Any]:
    if not INDUSTRY_DATA.exists():
        return {}
    with open(INDUSTRY_DATA, encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    minerals = INDUSTRY_DATA.with_name("mineral_kpis.yaml")
    if minerals.exists():
        with minerals.open(encoding="utf-8") as handle:
            data.setdefault("companies", {}).update(yaml.safe_load(handle)["companies"])
    return data


def _curated_company(company: Company) -> dict[str, Any]:
    data = _curated_data().get("companies", {}) or {}
    from .identity import issuer_key, known_company, normalize_listing

    key = issuer_key(company)
    for candidate_key, value in data.items():
        candidate = known_company(candidate_key)
        candidate_issuer = issuer_key(candidate) if candidate else "issuer:" + normalize_listing(candidate_key)
        if candidate_issuer == key:
            return value
    return {}


def _metrics_from_curated(
    entry: dict[str, Any], status_fallback: str = "partial"
) -> list[dict[str, Any]]:
    metrics: list[dict[str, Any]] = []
    for key, raw in (entry.get("metrics") or {}).items():
        points = []
        for point in raw.get("points") or []:
            value = _number(point.get("value"))
            if value is None:
                continue
            if raw.get("unit") == "%" and abs(value) > 1:
                value = value / 100.0
            points.append(
                {
                    "period": str(point.get("period") or ""),
                    "value": value,
                    "source": point.get("source"),
                }
            )
        stats = _stats(points)
        stats["coverage"] = f"{len(points)}/{MAX_YEARS}"
        if len(points) < MAX_YEARS:
            stats["status"] = "partial"
        elif stats["status"] == "ok":
            stats["status"] = status_fallback
        metrics.append(
            {
                "key": key,
                "label": raw.get("label") or key,
                "unit": raw.get("unit") or "",
                "points": points,
                **stats,
                "source": points[0]["source"] if points and points[0].get("source") else None,
            }
        )
    return metrics


def _nuclear_panel(company: Company) -> dict[str, Any]:
    entry = _curated_company(company)
    anchors = []
    for key, raw in (entry.get("anchors") or {}).items():
        value = _number(raw.get("value"))
        if value is None:
            continue
        anchors.append(
            {
                "key": key,
                "label": raw.get("label") or key,
                "unit": raw.get("unit") or "",
                "value": value,
                "source": raw.get("source"),
            }
        )
    projects = []
    for raw in entry.get("projects") or []:
        capacity = _number(raw.get("capacity_mw"))
        utilization = _number(raw.get("utilization_hours"))
        projects.append(
            {
                **raw,
                "id": raw.get("id"),
                "project": raw.get("project"),
                "unit": raw.get("unit"),
                "owner": raw.get("owner"),
                "ownership_pct": _number(raw.get("ownership_pct")),
                "capacity_mw": capacity,
                "status": raw.get("status"),
                "commercial_date": raw.get("commercial_date"),
                "tariff_cny_kwh": _number(raw.get("tariff_cny_kwh")),
                "tariff_basis": raw.get("tariff_basis"),
                "utilization_hours": utilization,
                "utilization_year": raw.get("utilization_year"),
                "load_factor": (
                    utilization / 8760.0
                    if utilization is not None and utilization > 0
                    else None
                ),
                "source": raw.get("source"),
            }
        )
    return {
        "key": "nuclear_platform",
        "label": "核电平台",
        "status": entry.get("status") or "pre_listing",
        "mode": "pre_listing",
        "anchors": anchors,
        "projects": projects,
        "transaction": entry.get("transaction") or {},
        "cashflow_policy": entry.get("cashflow_policy") or {},
        "metrics": [],
        "notes": entry.get("notes") or [],
    }


def _curated_panel(company: Company, profile: str) -> dict[str, Any]:
    entry = _curated_company(company)
    if not entry:
        return {
            "key": profile,
            "label": PROFILE_LABELS.get(profile, profile),
            "status": "source_pending",
            "metrics": [],
            "notes": ["该行业的 7 年关键 KPI 尚未完成结构化回填。"],
        }
    return {
        "key": profile,
        "label": entry.get("label") or PROFILE_LABELS.get(profile, profile),
        "status": entry.get("status") or "partial",
        "metrics": _metrics_from_curated(entry, entry.get("status") or "partial"),
        **({"unit_sales_facts": entry["unit_sales_facts"]} if "unit_sales_facts" in entry else {}),
        **({"insurance_disclosures": entry["insurance_disclosures"]} if "insurance_disclosures" in entry else {}),
        **({"oil_disclosures": entry["oil_disclosures"]} if "oil_disclosures" in entry else {}),
        **({"coal_disclosures": entry["coal_disclosures"]} if "coal_disclosures" in entry else {}),
        **({"mineral_disclosures": entry["mineral_disclosures"]} if "mineral_disclosures" in entry else {}),
        "projects": entry.get("projects") or [],
        "units": entry.get("units") or [],
        "transaction": entry.get("transaction") or {},
        "cashflow_policy": entry.get("cashflow_policy") or {},
        "notes": entry.get("notes") or [],
    }


def build_industry_panel(
    target: CompanyHistory,
    peers: list[CompanyHistory],
    provider: Any | None = None,
) -> dict[str, Any]:
    """Build one report's Tier1 + Tier2 panel without changing valuation."""
    from .holding import holding_evidence, holding_panel
    from .identity import normalize_listing
    if holding_evidence(target):
        facts = _curated_data().get("holding_facts", {}).get(normalize_listing(target.company.key))
        return holding_panel(target, provider, facts, _curated_data()["holding_policy"])
    profile = profile_for(target.company)
    conflict = profile_conflict(target.company)
    tier1 = gross_margin_panel(target, peers)
    notes: list[str] = []
    if profile == "generic":
        notes.append(FINANCIAL_PROXY_NOTE)
    classification = target.company.identity_metadata.get("classification", {})
    if classification:
        notes.append(classification["proxy_note"])
    curated_entry = _curated_company(target.company)
    if curated_entry:
        profile_basis = "本地已整理业务资料"
        if conflict:
            profile_basis = (
                "本地已整理业务资料（与行业元数据冲突，需复核："
                f"{conflict['curated_label']} vs {conflict['metadata_label']}）"
            )
            notes.append(
                f"画像冲突：本地画像为{conflict['curated_label']}，"
                f"公司行业元数据为{conflict['metadata_label']}；"
                "本次仍按本地画像计算，但该画像可能过时，需人工复核，不能视为已确认。"
            )
    else:
        profile_basis = classification.get("basis", "公司行业元数据")
        if profile == "generic" and not classification.get("basis"):
            terms = [term for term in INDUSTRY_PROFILE_RULES["generic"]
                     if term in target.company.subsector.casefold()]
            rule = f"关键词：{'、'.join(terms)}" if terms else "已识别行业无专用画像"
            profile_basis = f"公司行业元数据：{target.company.subsector}；{rule}"
    definitions = tier1.get("definitions") or []
    if {"a_share_operating_cost", "hk_operating_expense"} <= set(definitions):
        notes.append(
            "毛利率口径不一致："
            + "；".join(
                MARGIN_DEFINITION_LABELS[key]
                for key in ("a_share_operating_cost", "hk_operating_expense")
            )
            + "。本次未逐项对账，A/H 毛利率尚未完全调节一致；不同港股公司列示口径可能不同，"
            "同行中位数不可直接横比。"
        )
    if profile == "nuclear_platform":
        tier1 = {
            "key": "gross_margin",
            "label": "毛利率",
            "unit": "%",
            "points": [],
            "peer_median": [],
            "status": "not_comparable",
            "coverage": "0/0",
            "reason": "000958 是交易/上市前口径，旧上市公司毛利序列不适用于核电资产。",
        }
        tier2 = _nuclear_panel(target.company)
        notes.append("核电采用上市前评估值/交易桥接，不把旧东方能源历史当作核电历史。")
    elif profile == "bank" and provider is not None:
        tier2 = bank_panel(provider, target.company, target.current_price_date)
    else:
        tier2 = _curated_panel(target.company, profile)
    if profile == "insurance" and provider is not None and tier2.get("insurance_disclosures"):
        tier2["insurance_disclosures"] = provider.insurance_financials(
            target.company, tier2["insurance_disclosures"], target.current_price_date)
        notes.extend(tier2["insurance_disclosures"].get("acquisition_notes", []))
    if tier2.get("mineral_disclosures"):
        notes.append("采掘、产量、单位分配及许可期限的来源，按矿区列于工作台分部输入。")
    elif not any(tier2.get(key) for key in ("metrics", "anchors", "unit_sales_facts", "insurance_disclosures")):
        notes.append("Tier2 指标未形成可用序列；报告只展示 Tier1 与缺失标记。")
    return {
        "profile": profile,
        "profile_label": PROFILE_LABELS.get(profile, profile),
        "profile_basis": profile_basis,
        "profile_conflict": conflict,
        "tier1": tier1,
        "tier2": tier2,
        "notes": notes,
        "coverage": tier1.get("coverage"),
    }
