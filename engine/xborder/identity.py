"""Security identity is independent of business-model selection."""

import re
from dataclasses import replace

from .models import Company
from .universe import COMPANIES, DUAL_LISTINGS


def identity_pairs():
    pairs = {
        primary: normalize_listing(info["key"])
        for primary, info in DUAL_LISTINGS.items()
    }
    for company in COMPANIES.values():
        if company.dual_listing:
            pairs.setdefault(company.key, normalize_listing(company.dual_listing))
    pairs["003816.SZ"] = "1816.HK"
    return pairs


def normalize_listing(raw: str) -> str:
    value = raw.strip().upper().replace(" ", "")
    if re.fullmatch(r"\d{6}", value):
        suffix = (
            "SS"
            if value.startswith(("6", "9"))
            else "BJ"
            if value.startswith(("4", "8"))
            else "SZ"
        )
        return f"{value}.{suffix}"
    if re.fullmatch(r"\d{6}\.(SH|SS|SZ|BJ)", value):
        return value.replace(".SH", ".SS")
    if re.fullmatch(r"\d{1,5}(\.HK)?", value):
        return value.removesuffix(".HK").lstrip("0").zfill(4) + ".HK"
    if re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,19}", value):
        return value
    raise ValueError(f"invalid listing: {raw!r}")


def known_company(raw: str) -> Company | None:
    key = normalize_listing(raw)
    if key in COMPANIES:
        return COMPANIES[key]
    for primary, alternate in identity_pairs().items():
        if primary not in COMPANIES or alternate != key:
            continue
        base = COMPANIES[primary]
        hk = key.endswith(".HK")
        return replace(
            base,
            key=key,
            market="HK" if hk else "A",
            exchange="HKEX" if hk else "SSE" if key.endswith(".SS") else "SZSE",
            yahoo=key,
            eastmoney=key.replace(".SS", ".SH"),
            price_currency="HKD" if hk else "CNY",
            dual_listing=primary,
        )
    # Identity facts only; these entries do not assign a valuation profile.
    if key in {"1816.HK", "003816.SZ"}:
        hk = key.endswith(".HK")
        return Company(
            key=key,
            name="中广核电力",
            name_en="CGN Power",
            market="HK" if hk else "A",
            exchange="HKEX" if hk else "SZSE",
            sector="energy",
            subsector="nuclear",
            financial_currency="CNY",
            price_currency="HKD" if hk else "CNY",
            fiscal_year_end="12-31",
            yahoo=key,
            eastmoney=key,
            description="CGN Power listed security",
            dual_listing="003816.SZ" if hk else "1816.HK",
        )
    return None


def issuer_key(company: Company) -> str:
    if company.identity_metadata.get("issuer_id"):
        return company.identity_metadata["issuer_id"]
    key = normalize_listing(company.key)
    for primary, alternate in identity_pairs().items():
        if key in {normalize_listing(primary), alternate}:
            return "issuer:" + normalize_listing(primary)
    if key in {"1816.HK", "003816.SZ"}:
        return "issuer:003816.SZ"
    return "issuer:" + key


def identity_payload(company: Company) -> dict:
    if company.identity_metadata:
        from copy import deepcopy
        from .history_status import history_status
        return {**deepcopy(company.identity_metadata), **history_status(company)}
    selected = normalize_listing(company.key)
    listings = {selected}
    for primary, alternate in identity_pairs().items():
        if selected in {normalize_listing(primary), alternate}:
            listings.update({normalize_listing(primary), alternate})
    return {
        "issuer_id": issuer_key(company),
        "canonical_name": company.name,
        "name_en": company.name_en,
        "listings": sorted(listings),
        "listing": {
            "ticker": normalize_listing(company.key),
            "exchange": company.exchange,
            "quote_currency": company.price_currency,
        },
    }
