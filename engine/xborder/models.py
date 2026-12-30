"""Core data model for the cross-market research plugin.

All monetary values are stored in the company's *financial reporting*
currency.  Market prices are stored in the price currency and, where it
differs, also converted into the financial currency with the fixed investment FX
rate shared across all forecast and comparison periods.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from .config import Settings

# Marker placed on years whose reported share count is internally inconsistent.
# Such years keep their original value (current shares must not overwrite it);
# cross-period metrics that depend on shares are suspended instead.
SHARE_ANOMALY_MARKER = "股本口径异常"

# Equity valuation uses a two-stage perpetual DDM: explicit 7-year DPS growth
# followed by a Gordon terminal value.  No exit P/E or P/B is an input.
PERPETUAL_GROWTH = 0.025


@lru_cache(maxsize=1)
def _split_evidence():
    path = Path(__file__).resolve().parents[1] / "data/manual/split_basis.csv"
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {(r["symbol"], r["provider"], r["period_end"]): r for r in csv.DictReader(f)}



@dataclass(frozen=True)
class Company:
    """Static metadata for one listed security."""

    key: str
    name: str
    name_en: str
    market: str
    exchange: str
    sector: str
    subsector: str
    financial_currency: str
    price_currency: str
    fiscal_year_end: str
    yahoo: str
    description: str
    business_tags: tuple[str, ...] = ()
    eastmoney: str | None = None
    sec_ticker: str | None = None
    stockanalysis: str | None = None
    dual_listing: str | None = None
    scale_hint_usd_bn: float | None = None
    # "equity" for operating companies, "etf" for exchange-traded funds.  ETFs
    # deliberately do not use the company driver/statement models.
    instrument_type: str = "equity"
    # Source-backed issuer and selected-security metadata, separate from models.
    identity_metadata: dict[str, Any] = field(default_factory=dict, compare=False)

    @property
    def is_financial(self) -> bool:
        return self.sector == "financial"

    @property
    def is_etf(self) -> bool:
        return self.instrument_type == "etf"

    @property
    def is_reit(self) -> bool:
        return self.instrument_type == "reit"


@dataclass
class FiscalYear:
    """One fiscal year of reported / normalized fundamentals."""

    year: int
    period_end: date
    currency: str
    revenue: float | None = None
    net_income: float | None = None
    eps: float | None = None
    bvps: float | None = None
    equity: float | None = None
    shares: float | None = None
    cfo: float | None = None
    depreciation: float | None = None
    investment_income_cash: float | None = None
    total_equity: float | None = None
    capex: float | None = None
    fcf: float | None = None
    cash: float | None = None
    debt: float | None = None
    dps: float | None = None
    dividends_paid: float | None = None
    buybacks: float | None = None
    roe: float | None = None
    net_margin: float | None = None
    gross_margin: float | None = None
    payout: float | None = None
    fcf_conversion: float | None = None
    filing_date: date | None = None
    sources: dict[str, str] = field(default_factory=dict)
    flags: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.roe_evidence and self.sources.get("net_income", "").startswith("SEC EDGAR"):
            self.sources["roe_evidence"] = json.dumps(dict(status="unavailable", scope=None,
                reason="legacy_sec_scope_unverified", selected=None, roe=None,
                candidates=dict(profit=self.net_income, equity=self.equity, previous_roe=self.roe),
                source="SEC EDGAR旧快照（原标签及URL未知）", as_of=self.period_end.isoformat(),
                user_text=f"FY{self.year} 旧SEC快照缺少利润/权益归属配对证据，ROE不可得；须重新取数核验。",
                affected=["历史ROE", "归一化ROE", "再投资率", "股权估值"]), ensure_ascii=False)
        if self.fcf is None and self.cfo is not None and self.capex is not None:
            self.fcf = self.cfo - abs(self.capex)
        if self.net_margin is None and self.revenue and self.net_income is not None:
            self.net_margin = self.net_income / self.revenue
        if self.roe_evidence and self.roe_evidence.get("status") != "paired":
            self.roe = None
        if self.roe is None and not self.roe_evidence and self.equity and self.net_income is not None:
            self.roe = self.net_income / self.equity
        if self.bvps is None and self.equity and self.shares:
            self.bvps = self.equity / self.shares
        if self.eps is None and self.net_income is not None and self.shares:
            self.eps = self.net_income / self.shares
        if self.payout is None and self.dps is not None and self.eps:
            self.payout = self.dps / self.eps
        if (
            self.fcf_conversion is None
            and self.fcf is not None
            and self.net_income not in (None, 0)
        ):
            self.fcf_conversion = self.fcf / self.net_income

    @property
    def roe_evidence(self) -> dict:
        return json.loads(self.sources.get("roe_evidence") or "{}")

    def refresh_cash_derivatives(self) -> None:
        """Call after replacing cash-flow inputs, before any model or serialization."""
        self.fcf = self.cfo - abs(self.capex) if self.cfo is not None and self.capex is not None else None
        self.fcf_conversion = self.fcf / self.net_income if self.fcf is not None and self.net_income not in (None, 0) else None
        self.sources["cash_derivatives"] = json.dumps(dict(formula="FCF=CFO-abs(capex); fcf_conversion=FCF/net_income",
            period_end=self.period_end.isoformat(), currency=self.currency,
            inputs=dict(cfo=self.cfo, capex=self.capex, net_income=self.net_income),
            affected=["fcf", "fcf_conversion"], reason="补数后同步刷新派生字段"), ensure_ascii=False)

    @property
    def label(self) -> str:
        return f"FY{self.year}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "year": self.year,
            "period_end": self.period_end.isoformat(),
            "currency": self.currency,
            "revenue": self.revenue,
            "net_income": self.net_income,
            "eps": self.eps,
            "bvps": self.bvps,
            "equity": self.equity,
            "shares": self.shares,
            "cfo": self.cfo,
            "capex": self.capex,
            "depreciation": self.depreciation,
            "investment_income_cash": self.investment_income_cash,
            "total_equity": self.total_equity,
            "fcf": self.fcf,
            "cash": self.cash,
            "debt": self.debt,
            "net_debt": self.debt - self.cash if self.debt is not None and self.cash is not None else None,
            "debt_status": json.loads(self.sources.get("debt_evidence") or "{}").get("status",
                "debt_known" if self.debt is not None else "debt_unavailable"),
            "dps": self.dps,
            "dividends_paid": self.dividends_paid,
            "buybacks": self.buybacks,
            "roe": self.roe,
            "roe_evidence": self.roe_evidence,
            "net_margin": self.net_margin,
            "gross_margin": self.gross_margin,
            "payout": self.payout,
            "fcf_conversion": self.fcf_conversion,
            "filing_date": self.filing_date.isoformat() if self.filing_date else None,
            "sources": dict(self.sources),
            "flags": list(self.flags),
        }


@dataclass
class MarketYear:
    """Year-end market observation for one fiscal year."""

    year: int
    period_end: date
    price: float
    price_currency: str
    price_fin: float | None
    financial_currency: str
    fx: float | None
    pe: float | None = None
    pb: float | None = None
    dividend_yield: float | None = None
    adj_close: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "year": self.year,
            "period_end": self.period_end.isoformat(),
            "price": self.price,
            "price_currency": self.price_currency,
            "price_fin": self.price_fin,
            "financial_currency": self.financial_currency,
            "fx": self.fx,
            "pe": self.pe,
            "pb": self.pb,
            "dividend_yield": self.dividend_yield,
            "adj_close": self.adj_close,
        }


@dataclass
class CompanyHistory:
    """Seven-year fundamental and market history for one company."""

    company: Company
    years: list[FiscalYear]
    market: dict[int, MarketYear]
    current_price: float
    current_price_date: date
    current_price_fin: float | None
    fx_current: float | None
    current_shares: float | None = None
    ttm_revenue: float | None = None
    ttm_net_income: float | None = None
    latest_yoy_revenue: float | None = None
    latest_yoy_net_income: float | None = None
    adjusted_close: dict[date, float] = field(default_factory=dict)
    source_notes: dict[str, str] = field(default_factory=dict)
    flags: list[str] = field(default_factory=list)

    interim_balances: list[dict[str, Any]] = field(default_factory=list)
    cas_earnings: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.years.sort(key=lambda y: y.period_end)
        if len(self.years) > 7:
            self.years = self.years[-7:]

    @property
    def latest(self) -> FiscalYear:
        return self.years[-1]

    @property
    def first(self) -> FiscalYear:
        return self.years[0]

    def series(self, field_name: str) -> list[float]:
        values: list[float] = []
        for year in self.years:
            value = getattr(year, field_name)
            if value is not None:
                values.append(float(value))
        return values

    def split_basis(self, year: FiscalYear) -> dict | None:
        """Match the reported share unit, never infer a split from a change in shares."""
        key = (self.company.key, str(self.source_notes.get("provider")), year.period_end.isoformat())
        row = _split_evidence().get(key)
        if not row or row["as_of"] > self.current_price_date.isoformat():
            return None
        prior, ratio = float(row["shares"]), float(row["ratio"])
        if year.shares == prior * ratio:
            return None  # the filing already restated this comparative
        matched = year.shares == prior and year.eps == float(row["eps"])
        return dict(row, divisor=ratio if matched else None)

    def comparable(self, year: FiscalYear, field: str):
        value = getattr(year, field, None)
        if value is None or field not in ("eps", "bvps", "dps", "shares"):
            return value
        basis = self.split_basis(year)
        if not basis:
            return value
        divisor = basis["divisor"]
        if not divisor:
            return None
        return value * divisor if field == "shares" else value / divisor

    def cagr(self, field_name: str) -> float | None:
        """CAGR across the available observations (N points -> N-1 periods)."""
        pairs = [
            (year.period_end, float(value))
            for year in self.years
            if (value := self.comparable(year, field_name)) is not None
        ]
        if len(pairs) < 2:
            return None
        first, last = pairs[0], pairs[-1]
        if first[1] <= 0 or last[1] <= 0:
            return None
        periods = (last[0] - first[0]).days / 365.25
        if periods <= 0:
            return None
        return (last[1] / first[1]) ** (1.0 / periods) - 1.0

    def average(self, field_name: str) -> float | None:
        if field_name == "roe" and self.parent_roe_unavailable:
            return None
        values = self.series(field_name)
        return sum(values) / len(values) if values else None

    @property
    def parent_roe_unavailable(self) -> bool:
        return any(y.roe_evidence and (y.roe_evidence.get("status") != "paired"
                   or y.roe_evidence.get("scope") != "parent") for y in self.years)

    def median(self, field_name: str) -> float | None:
        values = sorted(self.series(field_name))
        if not values:
            return None
        mid = len(values) // 2
        if len(values) % 2:
            return values[mid]
        return (values[mid - 1] + values[mid]) / 2.0

    @property
    def tsr(self) -> float | None:
        """Annualized total return from the first to the last fiscal year-end."""
        points = [
            (year.period_end, self.market[year.year].adj_close)
            for year in self.years
            if year.year in self.market and self.market[year.year].adj_close
        ]
        if len(points) < 2:
            return None
        start, end = points[0], points[-1]
        periods = (end[0] - start[0]).days / 365.25
        if periods <= 0 or start[1] <= 0:
            return None
        return (end[1] / start[1]) ** (1.0 / periods) - 1.0

    @property
    def price_return(self) -> float | None:
        points = [
            (year.period_end, self.market[year.year].price)
            for year in self.years
            if year.year in self.market
        ]
        if len(points) < 2:
            return None
        start, end = points[0], points[-1]
        periods = (end[0] - start[0]).days / 365.25
        if periods <= 0 or start[1] <= 0:
            return None
        return (end[1] / start[1]) ** (1.0 / periods) - 1.0

    @property
    def market_cap_fin(self) -> float | None:
        shares = self.valuation_shares
        if shares and self.current_price_fin is not None:
            return shares * self.current_price_fin
        return None

    @property
    def valuation_shares(self) -> float | None:
        from .shares import share_basis
        if not self.years:
            return None
        return share_basis(self)["selected_value"]

    def to_dict(self, *, debt_used=False) -> dict[str, Any]:
        from .history_status import history_status
        from .caveats import input_caveats
        from .shares import share_basis
        status = history_status(self.company, self.years)
        return {
            "company": self.company.key,
            **({"identity": {**self.company.identity_metadata, **status}} if self.company.identity_metadata else {}),
            **status,
            "name": self.company.name,
            "current_price": self.current_price,
            "current_price_date": self.current_price_date.isoformat() if self.current_price is not None else None,
            "current_price_fin": self.current_price_fin,
            "current_shares": self.current_shares,
            "valuation_shares": self.valuation_shares,
            "share_basis": share_basis(self) if self.years else None,
            "share_source": share_basis(self)["share_source"] if self.years else None,
            "as_of": share_basis(self)["as_of"] if self.years else None,
            "caveats": [] if self.company.is_etf else input_caveats(self, debt_used),
            "ttm_revenue": self.ttm_revenue,
            "ttm_net_income": self.ttm_net_income,
            "latest_yoy_revenue": self.latest_yoy_revenue,
            "latest_yoy_net_income": self.latest_yoy_net_income,
            "price_currency": self.company.price_currency,
            "financial_currency": self.company.financial_currency,
            "fx_current": self.fx_current,
            "years": [year.to_dict() for year in self.years],
            "split_basis": [basis for year in self.years if (basis := self.split_basis(year))],
            "comparable_per_share": {
                str(y.year): {k: self.comparable(y, k) for k in ("eps", "dps", "bvps")}
                for y in self.years if self.split_basis(y)
            },
            "market": [self.market[y.year].to_dict() for y in self.years if y.year in self.market],
            "tsr": self.tsr,
            "source_notes": dict(self.source_notes),
            "interim_balances": self.interim_balances,
            "flags": list(self.flags),
        }


@dataclass
class Assumptions:
    """Base-case drivers plus low/high scenario values."""

    sector: str
    base: dict[str, float]
    low: dict[str, float]
    high: dict[str, float]
    rationale: dict[str, str] = field(default_factory=dict)
    fixed: dict[str, float] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def scenario(self, name: str) -> dict[str, float]:
        if name == "base":
            return dict(self.base)
        if name == "low":
            return dict(self.low)
        if name == "high":
            return dict(self.high)
        raise ValueError(f"unknown scenario: {name}")


@dataclass
class ProjectionYear:
    year: int
    revenue: float | None
    net_income: float | None
    eps: float | None
    dps: float | None
    bvps: float | None
    fcf: float | None
    shares: float | None
    equity: float | None


@dataclass
class Projection:
    scenario: str
    label: str
    years: list[ProjectionYear]
    assumptions: dict[str, float]
    bridge: dict[str, object] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    perpetual_growth: float = PERPETUAL_GROWTH
    # "fcff" for non-financial companies (enterprise cash flow, net debt
    # deducted), "dps" for financials / data-limited companies.
    cash_flow_basis: str = "dps"
    net_debt: float | None = None
    # "perpetual" (Gordon terminal) or "exhaustible" (finite reserve tail).
    terminal_mode: str = "perpetual"
    cash_flow_tail: list[ProjectionYear] = field(default_factory=list)
    reserve_start_mmboe: float | None = None
    reserve_life_years: float | None = None
    reserve_end_mmboe: float | None = None
    reserve_tail_years: float = 0.0
    reserve_tail_cash_flow: float = 0.0


@dataclass
class ValuationResult:
    scenario: str
    label: str
    projection: Projection
    hurdle_prices: dict[float, float | None]
    current_irr: float | None
    current_price: float
    current_price_fin: float
    implied_growth: float | None
    implied_exit_multiple: float | None
    implied_roe: float | None
    warnings: list[str] = field(default_factory=list)
    price_currency: str = ""
    financial_currency: str = ""
    fx_current: float = 1.0
    hurdle_prices_quote: dict[float, float | None] = field(default_factory=dict)
    implied_discount_rate: float | None = None
    buy_price_quote: float | None = None
    sell_price_quote: float | None = None
    sensitivity_price_quote: float | None = None
    zone: str = "unknown"
    distance: float | None = None
    distance_kind: str = "unknown"
    horizon_sensitivity: dict | None = None
    share_sensitivity: dict | None = None


@dataclass
class ReportBundle:
    target: CompanyHistory
    peers: list[CompanyHistory]
    assumptions: Assumptions
    valuations: dict[str, ValuationResult]
    selection_notes: list[str]
    generated_at: date
    data_notes: list[str]
    risks: list[str]
    model_failure: list[str]
    dual_listing: dict[str, object] | None = None
    sensitivity: list[dict[str, object]] = field(default_factory=list)
    heatmap: dict[str, object] | None = None
    events: dict[str, object] = field(default_factory=dict)
    diagnostics: dict[str, object] = field(default_factory=dict)
    cache_manifest: list[dict[str, object]] = field(default_factory=list)
    caveats: list[dict[str, object]] = field(default_factory=list)
    industry: dict[str, object] = field(default_factory=dict)
    driver_model: dict[str, object] = field(default_factory=dict)
    cross_check: dict[str, object] = field(default_factory=dict)
    etf_metrics: dict[str, object] = field(default_factory=dict)
    workbench: dict[str, object] = field(default_factory=dict)
    valuation_basis: str = "model"
    hurdles: dict = field(default_factory=lambda: Settings().hurdles)
    forecast_years: int = Settings.forecast_years
    availability_policy: str = ""
    quality: dict = field(default_factory=dict)

    @property
    def debt_used_by_model(self):
        from .providers.debt import debt_used_by_model
        model = self.driver_model or {"projections": {k: v.projection for k, v in self.valuations.items()}}
        return debt_used_by_model(model, self.industry)

    def __post_init__(self):
        from .caveats import bank_tax_caveat, cache_caveats, input_caveats, source_fields
        from .history import capital_allocation
        debt_used = self.debt_used_by_model
        old_debt_text = {c["user_text"] for c in self.caveats if c.get("code") == "D01"}
        self.model_failure = [text for text in self.model_failure if text not in old_debt_text]
        self.caveats = [c for c in self.caveats if c.get("code") not in ("A02", "A03", "A06", "A07", "H01", "G01", "D01", "C01", "SEC_ROE_SCOPE")]
        receipts = [] if self.target.company.is_etf else [*input_caveats(self.target, debt_used), *capital_allocation(self.target)["caveats"]]
        if self.industry.get("profile") == "holding" and self.industry["tier2"].get("caveats"):
            receipts = [c for c in receipts if c["code"] != "D01"]
        cash_receipts = [c for c in self.driver_model.get("caveats", []) if c.get("action") == "assume_cash"]
        if cash_receipts:
            receipts = [c for c in receipts if c["code"] != "A03"] + cash_receipts
        for item in [*cache_caveats(self.cache_manifest), *[c for c in self.assumptions.diagnostics.get("caveats", []) if c.get("code") not in ("A02", "A03", "A07", "H01", "D01", "SEC_ROE_SCOPE")], *receipts]:
            if item not in self.caveats:
                self.caveats.append(item)
        self.caveats = [{**c, **source_fields(c.get("source"))} for c in self.caveats]
        refusals = [c for c in receipts if c.get("action") == "pause_valuation"]
        if refusals and not self.availability_policy:
            reason = " ".join(c["user_text"] for c in refusals)
            self.valuations, self.sensitivity, self.heatmap, self.cross_check = {}, [], {}, {}
            self.workbench = {}
            self.valuation_basis = "unavailable"
            self.driver_model = {"profile": self.driver_model.get("profile") or self.industry.get("profile"),
                                 "debt_used_by_model": debt_used, "status": "unavailable", "reason": reason, "scenarios": {}}
            self.model_failure = [reason]
        self.caveats = [c for c in self.caveats if c.get("code") != "R04"] + bank_tax_caveat(self)
        self.caveats = [c for c in self.caveats if c.get("code") != "R05"] + self.industry.get("tier2", {}).get("caveats", [])
        self.caveats = [c for c in self.caveats if c.get("code") not in ("B01", "B02", "B03", "B04")] + [
            c for c in self.driver_model.get("caveats", []) if c.get("code") in ("B01", "B02", "B03", "B04")]
        from .share_tolerance import attach_price_disclosure
        attach_price_disclosure(self)
        from .tech_usability import attach as attach_tech_usability
        attach_tech_usability(self)
        from .usability import attach as attach_usability
        attach_usability(self)


def cagr_from_values(values: Iterable[float], periods: int) -> float | None:
    values = list(values)
    if len(values) < 2 or periods <= 0 or values[0] <= 0 or values[-1] <= 0:
        return None
    return (values[-1] / values[0]) ** (1.0 / periods) - 1.0
