"""Orchestration: raw providers -> validated seven-year company histories."""

from __future__ import annotations

import json
import logging
import math
from typing import Iterable

from .cache import Cache, DataUnavailable
from .config import MANUAL_DIR, Settings
from .fx import fixed_rate
from .models import (
    SHARE_ANOMALY_MARKER,
    Company,
    CompanyHistory,
    FiscalYear,
    MarketYear,
)
from .providers.eastmoney import EastmoneyProvider
from .providers.manual import load_manual_csv
from .providers.sec import SecProvider
from .providers.stockanalysis import StockAnalysisProvider
from .providers.yahoo import YahooProvider
from .universe import DUAL_LISTINGS, candidates_for, get_company

logger = logging.getLogger(__name__)


class ResearchRepository:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.cache = Cache(offline=settings.offline, force=settings.force_refresh)
        self.eastmoney = EastmoneyProvider(self.cache)
        self.sec = SecProvider(self.cache)
        self.stockanalysis = StockAnalysisProvider(self.cache)
        self.yahoo = YahooProvider(self.cache)
        self._histories: dict[str, CompanyHistory] = {}

    # ------------------------------------------------------------------
    # Fundamentals
    # ------------------------------------------------------------------
    def _primary_fundamentals(
        self, company: Company
    ) -> tuple[list[FiscalYear], dict[str, str]]:
        if company.market == "A":
            return self.eastmoney.fetch_a(company)
        if company.market == "HK":
            return self.eastmoney.fetch_hk(company)
        if company.market == "US":
            return self.sec.fetch(company)
        if company.market == "JP":
            if company.sec_ticker:
                return self.sec.fetch(company)
            return self.stockanalysis.fetch(company)
        if company.market == "SG":
            return self.stockanalysis.fetch(company)
        raise DataUnavailable(f"unsupported market: {company.market}")

    def _manual_rows(self, company: Company) -> list[FiscalYear]:
        if company.key == "D05.SI":
            return load_manual_csv(MANUAL_DIR / "dbs_2019_2020.csv")
        return []

    @staticmethod
    def _merge_manual(
        primary: list[FiscalYear], manual: list[FiscalYear]
    ) -> list[FiscalYear]:
        by_year: dict[int, FiscalYear] = {row.year: row for row in primary}
        for row in manual:
            existing = by_year.get(row.year)
            if existing is None:
                by_year[row.year] = row
                continue
            # Manual is authoritative only for fields it actually supplies.
            for field in (
                "revenue",
                "net_income",
                "eps",
                "bvps",
                "equity",
                "shares",
                "dps",
                "roe",
                "payout",
            ):
                value = getattr(row, field)
                if value is not None:
                    setattr(existing, field, value)
            existing.sources.update(row.sources)
            existing.flags.extend(row.flags)
        return sorted(by_year.values(), key=lambda item: item.period_end)

    # ------------------------------------------------------------------
    # Market data
    # ------------------------------------------------------------------
    def _market_year(
        self,
        company: Company,
        year: FiscalYear,
        chart,
    ) -> MarketYear | None:
        bar = chart.at(year.period_end)
        if bar is None:
            return None
        fx = fixed_rate(company.price_currency, company.financial_currency)
        price_fin = bar.close * fx if fx is not None else None
        # Prefer company-reported per-share metrics: they already reflect
        # preferred dividends / other equity instruments and avoid mixing a
        # period-end share count with a weighted-average EPS.
        pe = price_fin / year.eps if price_fin is not None and year.eps and year.eps > 0 else None
        pb = price_fin / year.bvps if price_fin is not None and year.bvps and year.bvps > 0 else None
        dividend_yield = (
            year.dps / price_fin
            if year.dps is not None and price_fin is not None and price_fin > 0
            else None
        )
        return MarketYear(
            year=year.year,
            period_end=year.period_end,
            price=bar.close,
            price_currency=company.price_currency,
            price_fin=price_fin,
            financial_currency=company.financial_currency,
            fx=fx,
            pe=pe,
            pb=pb,
            dividend_yield=dividend_yield,
            adj_close=bar.adj_close,
        )

    @staticmethod
    def _current_fx(price_currency: str, financial_currency: str) -> tuple[float | None, str]:
        rate = fixed_rate(price_currency, financial_currency)
        if rate is None:
            return None, f"统一固定汇率表缺少 {price_currency} 或 {financial_currency}"
        cny = fixed_rate(price_currency, "CNY")
        basis = f"固定换算：1 {price_currency} = {cny:g} CNY。"
        if financial_currency not in {price_currency, "CNY"}:
            basis += f"1 {financial_currency} = {fixed_rate(financial_currency, 'CNY'):g} CNY。"
        return rate, basis + "买入、分红和期末价值均使用同一张表。"

    @staticmethod
    def _market_gaps(years: list[FiscalYear], market: dict[int, MarketYear]) -> list[str]:
        gaps = []
        for year in years:
            point = market.get(year.year)
            if point is None:
                gaps.append(f"FY{year.year} 缺少期末已收盘行情，年末市价与倍数留空")
            elif point.fx is None:
                gaps.append(f"FY{year.year} 缺少相应币种的固定换算率，保留原币收盘价，财报币价格与倍数留空")
        return gaps

    @staticmethod
    def _reconcile_annual_shares(
        years: list[FiscalYear], current_shares: float | None
    ) -> list[str]:
        """Flag implausible historical share counts without overwriting them.

        Eastmoney occasionally returns the balance-sheet share-capital *amount*
        (or another capital line) where a share count is expected: CNOOC A
        showed 75.18bn as the FY2025 year-end count against a 47.53bn current
        total and a 47.50bn EPS-implied count.  A >20% deviation from the
        current total shares that is *not* corroborated by the EPS-implied
        count is a field/definition mismatch; the original year-end value is
        kept and marked as anomalous.  Current shares are *not* proof that the
        historical field is wrong, so they are never substituted here.
        Cross-period metrics depending on those share counts are suspended
        downstream (``SHARE_ANOMALY_MARKER``); the report itself still runs.
        """

        if not current_shares or current_shares <= 0:
            return []
        flags: list[str] = []
        for year in years:
            if not year.shares or year.shares <= 0:
                continue
            deviation = year.shares / current_shares - 1.0
            if abs(deviation) <= 0.20:
                continue
            eps_implied = (
                year.net_income / year.eps
                if year.net_income and year.eps and year.eps > 0
                else None
            )
            corroborated = (
                eps_implied is not None
                and eps_implied > 0
                and abs(year.shares / eps_implied - 1.0) <= 0.20
            )
            if corroborated:
                flags.append(
                    f"FY{year.year}: 年报期末股本 {year.shares / 1e9:.2f}bn 与当前总股本 "
                    f"{current_shares / 1e9:.2f}bn 偏差 {deviation * 100:+.1f}%（>20%），"
                    "与 EPS 隐含股本接近仍不能证明真实股本变动；保留原值，未回退；"
                    "跨期市值/每股比较需注意"
                )
                continue
            marker = (
                f"FY{year.year}: 年报期末股本 {year.shares / 1e9:.2f}bn 与当前总股本 "
                f"{current_shares / 1e9:.2f}bn 偏差 {deviation * 100:+.1f}%（>20%），"
                "且未获 EPS 隐含股本佐证；保留原值，不使用该年股本及受影响的跨期指标"
                "（资本配置/发行摊薄），需核对期末股本字段口径"
            )
            year.flags.append(f"{SHARE_ANOMALY_MARKER}：{marker}")
            flags.append(marker)
        return flags

    @staticmethod
    def _canonical_ah_key(company: Company) -> str | None:
        """Return the A-share listing to use as the shared operating basis."""

        from .identity import identity_pairs, normalize_listing

        try:
            key = normalize_listing(company.key)
        except ValueError:
            return None
        for primary, alternate in identity_pairs().items():
            sides = {normalize_listing(primary), alternate}
            if key not in sides:
                continue
            for side in sides:
                if side != key and side.endswith((".SS", ".SZ")):
                    return side
        return None

    def _load_etf_history(self, company: Company) -> CompanyHistory:
        """ETF histories carry prices only; index PE/PB come from EtfProvider."""

        chart = self.yahoo.chart(company.yahoo, range_="10y")
        history = CompanyHistory(
            company=company,
            years=[],
            market={},
            current_price=chart.current_price,
            current_price_date=chart.current_date,
            current_price_fin=chart.current_price,
            fx_current=1.0,
            current_shares=None,
            adjusted_close={
                bar.date: bar.adj_close
                for bar in chart.bars
                if bar.adj_close is not None
            },
            source_notes={
                "price": (
                    f"Yahoo Finance chart: {chart.symbol}；adjusted close 用于"
                    "历史全收益，当前价用于估值"
                ),
                "valuation": (
                    "跟踪指数 7 个完整年度的 PE/PB/ROE 与 EPS 历史；"
                    "PE/PB/EPS 用价格指数，历史回报用 ETF adjusted close（含分红再投资）"
                ),
            },
            flags=[
                "ETF：不适用企业财务/行业驱动模型；估值按跟踪指数 7 年 PE/PB "
                "与 EPS 历史做三情景，并拆分估值扩张与利润改善；不是基金净值"
            ],
        )
        self._histories[company.key] = history
        return history

    def _load_from_canonical_ah(
        self,
        company: Company,
        canonical_company: Company,
        canonical_history: CompanyHistory,
    ) -> CompanyHistory:
        """Build one listing's history from the shared A-share operating basis.

        The same issuer's A/H reports can disagree on net profit, EPS, share
        counts and gross margin (provider/GAAP definitions).  Using one
        canonical operating history keeps the *operating basis* consistent in a
        comparison; market price, currency and market multiples are still
        computed separately for the selected listing.
        """

        from dataclasses import replace

        financial_company = replace(
            company,
            financial_currency=canonical_history.company.financial_currency,
            sector=canonical_history.company.sector,
            subsector=canonical_history.company.subsector,
        )
        years = canonical_history.years
        chart = self.yahoo.chart(company.yahoo, range_="10y")
        market: dict[int, MarketYear] = {}
        for year in years:
            point = self._market_year(financial_company, year, chart)
            if point is not None:
                market[year.year] = point
        fx_current, fx_note = self._current_fx(
            company.price_currency,
            financial_company.financial_currency,
        )
        current_price_fin = chart.current_price * fx_current if fx_current else None
        source_notes = dict(canonical_history.source_notes)
        source_notes["ah_operating_basis"] = (
            f"A/H 经营基础统一：财务/股本数据取 {canonical_company.key}"
            f"（{canonical_company.name}）；价格、币种与市场倍数按所选上市地 "
            f"{company.key} 单独计算"
        )
        source_notes["price"] = (
            f"Yahoo Finance chart: {chart.symbol} (monthly close, adjusted close, "
            f"dividends); current price date {chart.current_date.isoformat()}"
        )
        source_notes["fx"] = fx_note
        history = CompanyHistory(
            company=financial_company,
            years=years,
            market=market,
            current_price=chart.current_price,
            current_price_date=chart.current_date,
            current_price_fin=current_price_fin,
            fx_current=fx_current,
            current_shares=canonical_history.current_shares,
            interim_balances=canonical_history.interim_balances,
            cas_earnings=canonical_history.cas_earnings,
            ttm_revenue=canonical_history.ttm_revenue,
            ttm_net_income=canonical_history.ttm_net_income,
            latest_yoy_revenue=canonical_history.latest_yoy_revenue,
            latest_yoy_net_income=canonical_history.latest_yoy_net_income,
            adjusted_close={
                point.period_end: point.adj_close
                for point in market.values()
                if point.adj_close is not None
            },
            source_notes=source_notes,
            flags=[
                *canonical_history.flags,
                *self._market_gaps(years, market),
                f"A/H 经营基础统一：财务数据取 A 股 {canonical_company.key}；"
                f"价格/币种/市场倍数按 {company.key} 单独计算",
            ],
        )
        self._histories[company.key] = history
        return history

    def load_company(self, company: Company) -> CompanyHistory:
        if company.is_reit:
            raise DataUnavailable("REIT uses the data pipeline, not corporate annual financials")
        if company.key in self._histories:
            return self._histories[company.key]
        if company.is_etf:
            return self._load_etf_history(company)

        canonical_key = self._canonical_ah_key(company)
        if canonical_key is not None and canonical_key != company.key:
            try:
                canonical_company = get_company(canonical_key)
            except KeyError:
                canonical_company = None
            if canonical_company is not None:
                canonical_history = self.load_company(canonical_company)
                return self._load_from_canonical_ah(
                    company, canonical_company, canonical_history
                )

        primary, fundamentals_notes = self._primary_fundamentals(company)
        manual = self._manual_rows(company)
        years = self._merge_manual(primary, manual)
        if manual:
            fundamentals_notes["manual_supplement"] = "仅 D05.SI：本地 DBS 2019–2020 CSV；来源与字段见 CSV，未对其他证券应用"
        years = [year for year in years if year.revenue or year.net_income]
        years.sort(key=lambda year: year.period_end)
        if not years:
            raise DataUnavailable(f"no fundamentals for {company.key}")
        if company.market == "US":
            first_year = years[-1].year - self.settings.history_years + 1
            years = [year for year in years if year.year >= first_year]
        years = years[-self.settings.history_years :]
        if company.market == "SG":
            fundamentals_notes["financial_history"] = f"实际财年 {[row.year for row in years]}；期末 {[row.period_end.isoformat() for row in years]}；未补造缺年"

        currency = (company.financial_currency or "").strip().upper()
        chart = self.yahoo.chart(company.yahoo, range_="10y")
        market: dict[int, MarketYear] = {}
        fx_current = None
        current_price_fin = None
        for year in years:
            point = self._market_year(company, year, chart)
            if point is not None:
                market[year.year] = point
        if currency:
            fx_current, fx_note = self._current_fx(
                company.price_currency, currency
            )
            if fx_current:
                current_price_fin = chart.current_price * fx_current
        current_shares = None
        raw_current_shares = fundamentals_notes.get("current_shares")
        if raw_current_shares:
            try:
                current_shares = float(raw_current_shares)
                from math import isfinite
                if not isfinite(current_shares) or current_shares <= 0:
                    current_shares = None
            except ValueError:
                current_shares = None
        ttm_revenue = None
        ttm_net_income = None
        latest_yoy_revenue = None
        latest_yoy_net_income = None
        for field, target in (
            ("ttm_revenue", "ttm_revenue"),
            ("ttm_net_income", "ttm_net_income"),
            ("latest_yoy_revenue", "latest_yoy_revenue"),
            ("latest_yoy_net_income", "latest_yoy_net_income"),
        ):
            raw = fundamentals_notes.get(field)
            if raw not in (None, ""):
                try:
                    value = float(raw)
                except ValueError:
                    value = None
                if target == "ttm_revenue":
                    ttm_revenue = value
                elif target == "ttm_net_income":
                    ttm_net_income = value
                elif target == "latest_yoy_revenue":
                    latest_yoy_revenue = value
                else:
                    latest_yoy_net_income = value

        flags: list[str] = []
        if company.market == "US":
            actual = [year.year for year in years]
            missing = sorted(set(range(actual[-1] - self.settings.history_years + 1, actual[-1] + 1)) - set(actual))
            fundamentals_notes["financial_history"] = f"实际年度 {actual}；窗口缺年 {missing}；未补齐或外推"
            if missing:
                flags.append(f"[financial_insufficient] {fundamentals_notes['financial_history']}")
        flags.extend(self._reconcile_annual_shares(years, current_shares))
        anomalous_years = sorted(
            year.year
            for year in years
            if any(SHARE_ANOMALY_MARKER in item for item in year.flags)
        )
        if anomalous_years:
            flags.append(
                f"股本口径异常年份 {anomalous_years}：已保留年报原始股本，"
                "相关跨期指标（资本配置/发行摊薄）暂停使用；未用当前股本替换"
            )
        for year in years:
            for year_flag in year.flags:
                flags.append(f"FY{year.year}: {year_flag}")
        if (
            current_shares
            and years[-1].shares
            and abs(current_shares / years[-1].shares - 1.0) > 0.03
        ):
            flags.append(
                f"当前股本 {current_shares / 1e9:.2f}bn 与最新年报期末股本 "
                f"{years[-1].shares / 1e9:.2f}bn 相差 "
                f"{(current_shares / years[-1].shares - 1) * 100:+.1f}%；"
                "两套股数保留原值；分母选择与暂停条件见股数口径表，历史EPS保留披露值"
            )
        if len(years) < self.settings.history_years:
            flags.append(
                f"仅取得 {len(years)} 个财年数据（目标 {self.settings.history_years} 年），"
                "跨期比较需降权"
            )
        if company.price_currency != company.financial_currency:
            flags.append(
                f"价格币种 {company.price_currency} 与财报币种 {company.financial_currency} "
                f"不同；估值使用统一固定汇率换算股东现金与报价"
            )
        flags.extend(self._market_gaps(years, market))
        for year in years:
            if year.eps is None:
                flags.append(f"FY{year.year} 缺 EPS")
            if year.bvps is None:
                flags.append(f"FY{year.year} 缺 BVPS")
            if year.net_income is None:
                flags.append(f"FY{year.year} 缺归母净利润")

        # Split/dividend-adjusted total return needs a continuous adjusted series.
        source_notes = dict(fundamentals_notes)
        interim_balances = json.loads(source_notes.pop("interim_balances", "[]"))
        source_notes["price"] = (
            f"Yahoo Finance chart: {chart.symbol} (monthly close, adjusted close, dividends); "
            f"current price date {chart.current_date.isoformat()}"
        )
        if currency:
            source_notes["fx"] = fx_note
        else:
            source_notes["fx"] = "财报币种无法识别：未做汇率折算，价格/估值计算暂停"
            flags.append(
                "财报币种无法识别：保留资料展示，暂停涉及换汇的价格/估值计算"
            )
        history = CompanyHistory(
            company=company,
            years=years,
            market=market,
            current_price=chart.current_price,
            current_price_date=chart.current_date,
            current_price_fin=current_price_fin,
            fx_current=fx_current,
            current_shares=current_shares,
            interim_balances=interim_balances,
            cas_earnings=json.loads(source_notes.pop("cas_earnings", "[]")),
            ttm_revenue=ttm_revenue,
            ttm_net_income=ttm_net_income,
            latest_yoy_revenue=latest_yoy_revenue,
            latest_yoy_net_income=latest_yoy_net_income,
            adjusted_close={
                point.period_end: point.adj_close
                for point in market.values()
                if point.adj_close is not None
            },
            source_notes=source_notes,
            flags=flags,
        )
        self._histories[company.key] = history
        return history

    # ------------------------------------------------------------------
    # Peers
    # ------------------------------------------------------------------
    @staticmethod
    def _peer_score(
        target: Company,
        candidate: Company,
        covered_markets: set[str],
    ) -> float:
        score = 0.0
        if candidate.subsector == target.subsector:
            score += 3.0
        shared = set(candidate.business_tags) & set(target.business_tags)
        score += 0.5 * len(shared)
        if candidate.market not in covered_markets:
            score += 1.5
        if candidate.scale_hint_usd_bn and target.scale_hint_usd_bn:
            ratio = candidate.scale_hint_usd_bn / target.scale_hint_usd_bn
            score += max(0.0, 2.0 - abs(math.log10(ratio)))
        if candidate.key == target.dual_listing:
            score -= 10.0
        return score

    def _screen_candidates(
        self,
        target: Company,
        candidates: Iterable[Company],
        target_profile: str | None,
    ) -> tuple[list[Company], list[str]]:
        """Single final screening entry for every peer source.

        Static universe rows, ``AutoProvisioner`` discoveries and user-specified
        peers all pass through the same business-profile filter and issuer
        de-duplication.  A short bench is reported as-is; unrelated industries
        are never used to pad the peer table.
        """

        from .identity import issuer_key
        from .industry import mined_products, profile_family, profile_for

        notes: list[str] = []
        selected: list[Company] = []
        target_issuer = issuer_key(target)
        seen_issuers: set[str] = {target_issuer}
        target_family = profile_family(target_profile) if target_profile else None
        products = mined_products(target) if target_family == "mineral_mining" else None
        filtered: list[str] = []
        unknown: list[str] = []
        duplicates: list[str] = []
        for candidate in candidates:
            if candidate.key in (target.key, target.dual_listing):
                continue
            candidate_issuer = issuer_key(candidate)
            if candidate_issuer in seen_issuers:
                duplicates.append(candidate.key)
                continue
            if target_family is not None:
                try:
                    candidate_profile = profile_for(candidate)
                except (ValueError, KeyError):
                    candidate_profile = None
                if candidate_profile is None:
                    unknown.append(candidate.key)
                    continue
                if profile_family(candidate_profile) != target_family:
                    filtered.append(f"{candidate.name}({candidate_profile})")
                    continue
                if products is not None and products.isdisjoint(mined_products(candidate)):
                    filtered.append(f"{candidate.name}(主营矿产品不一致或缺少证据)")
                    continue
            seen_issuers.add(candidate_issuer)
            selected.append(candidate)
        if filtered:
            notes.append("已排除行业不匹配的候选：" + "、".join(filtered[:10]))
        if unknown:
            notes.append("已排除无法确认行业的候选：" + "、".join(unknown[:10]))
        if duplicates:
            notes.append("已按发行人（A/H 同一公司）去重：" + "、".join(sorted(duplicates)[:10]))
        return selected, notes

    def select_peers(
        self,
        target: Company,
        explicit: Iterable[str] | None = None,
        auto_peers: Iterable[Company] | None = None,
    ) -> tuple[list[Company], list[str]]:
        from .industry import PROFILE_LABELS, profile_for
        from .universe import curated_profile_peers

        if target.is_etf:
            return [], [
                "ETF 不做个股同行比较：其估值按跟踪指数 7 年 PE/PB 与 EPS 历史"
                "做三情景；同行股池会把基金与单只股票混为一谈。"
            ]

        def profile_of(company: Company) -> str | None:
            try:
                return profile_for(company)
            except (ValueError, KeyError):
                return None

        notes: list[str] = []
        rule_based = False
        candidates: list[Company] = []
        if target.market == "SG" and not explicit and not auto_peers:
            from .providers.sg import SG_PEER_CANDIDATES, peer_industry_basis, resolve_sg
            identified = target if target.identity_metadata else resolve_sg(target.key, self.cache)
            fields = identified.identity_metadata.get("company_page", {})
            evidence = fields.get("Industry URL") or "来源未披露行业候选链接"
            keys = [c.key for c in candidates_for(target) if c.market == "SG"] + list(SG_PEER_CANDIDATES)
            seeds = [key for key in dict.fromkeys(keys) if key != target.key][:12]
            selected, failures = [], []
            seen = {identified.name.casefold()}
            isins = {identified.identity_metadata.get("isin")} - {None}
            for seed in seeds:
                try:
                    candidate = resolve_sg(seed, self.cache)
                    meta = candidate.identity_metadata
                    page = meta.get("company_page", {})
                    basis = peer_industry_basis(fields, page)
                    if not basis:
                        failures.append(f"{seed} 排除：公司页行业 {page.get('Sector')} / {page.get('Industry')} 与目标不一致；{meta['source_notes']['identity_sources']}")
                        continue
                    if candidate.key == target.key or candidate.name.casefold() in seen or meta.get("isin") in isins:
                        continue
                    seen.add(candidate.name.casefold())
                    if meta.get("isin"):
                        isins.add(meta["isin"])
                    reason = (f"SGX 公司页逐证核验；{basis}；SIC={meta.get('sic')}；"
                              f"{meta['source_notes']['identity_sources']}")
                    meta["peer_evidence"] = dict(basis=reason)
                    meta["source_notes"]["peer_selection"] = reason
                    selected.append(candidate)
                except (ValueError, DataUnavailable) as exc:
                    failures.append(f"{seed} 核验失败：{exc}")
            selected = selected[:5]
            notes = [f"SGX 内置池及手工补充清单候选逐公司页核验 {len(seeds)}/12；通过 {len(selected)} 家。"
                     f"目标行业：{fields.get('Industry')}，{evidence}；美股行业页不用于 SG 同行，未扫描全市场。"]
            notes.extend(c.identity_metadata["source_notes"]["peer_selection"] for c in selected)
            notes.extend(failures)
            if len(selected) < 3:
                notes.append(f"[peers_insufficient] SGX 可核验同行仅 {len(selected)} 家；缺少更多可靠同市场候选，未用跨市场公司补齐。")
            return selected, notes
        if target.market == "US" and not explicit and not auto_peers:
            from .providers.us_peers import discover_us_peers
            return discover_us_peers(target, self.cache)
        if explicit:
            notes.append("用户显式指定同行；候选仍经过统一业务筛选与发行人去重。")
            for key in explicit:
                try:
                    candidates.append(get_company(key))
                except KeyError:
                    notes.append(f"警告：无法解析显式同行 {key!r}，已跳过。")
        elif auto_peers:
            candidates = list(auto_peers)
            notes.append(
                f"动态发现 {len(candidates)} 家候选同行；候选进入统一业务筛选与发行人去重。"
            )
        else:
            rule_based = True
            candidates = candidates_for(target)
            notes.append(f"从 {len(candidates)} 家内置同行业候选中筛选。")

        target_profile = profile_of(target)
        screened, screen_notes = self._screen_candidates(
            target, candidates, target_profile
        )
        notes.extend(screen_notes)

        if not screened and not explicit and not auto_peers:
            # Identity-only issuers (e.g. CGN 01816.HK) have no same-profile
            # company in the fixed pool; add curated same-profile companies.
            curated, curated_notes = curated_profile_peers(
                target, target_profile or ""
            )
            curated_screened, curated_screen_notes = self._screen_candidates(
                target, curated, target_profile
            )
            notes.extend(curated_notes)
            notes.extend(curated_screen_notes)
            if curated_screened:
                notes.append(
                    "内置同业池无同 profile 可比公司，补充本地行业资料中的同 profile 公司"
                    f"（{PROFILE_LABELS.get(target_profile or '', target_profile)}）。"
                )
                screened = curated_screened

        if not screened:
            notes.append(
                "警告：没有通过统一业务筛选的可比公司；本次不做同行比较，"
                "不以无关行业公司凑数。"
            )
            return [], notes

        if rule_based:
            remaining = list(screened)
            selected: list[Company] = []
            covered = {target.market}
            while remaining and len(selected) < 5:
                scored = [
                    (self._peer_score(target, candidate, covered), candidate)
                    for candidate in remaining
                ]
                scored.sort(key=lambda item: (-item[0], item[1].key))
                score, best = scored[0]
                selected.append(best)
                remaining.remove(best)
                covered.add(best.market)
                notes.append(
                    f"选中 {best.name}（{best.market}，{best.subsector}），"
                    f"规则得分 {score:.2f}"
                )
                if len(selected) >= 3 and len(covered) >= 4:
                    break
        else:
            selected = screened[:5]
            if len(screened) > 5:
                notes.append(f"候选 {len(screened)} 家，按来源顺序保留前 5 家。")
            else:
                notes.append(f"通过统一筛选的同业务候选 {len(screened)} 家。")
        if len(selected) < 3:
            notes.append(
                f"警告：仅 {len(selected)} 家同业务可比公司可纳入，低于 3 家；"
                "同行比较的统计意义有限。"
            )
        return selected, notes

    def load_bundle(
        self,
        target_key: str | Company,
        explicit_peers: Iterable[str] | None = None,
        auto_peers: Iterable[Company] | None = None,
    ) -> tuple[CompanyHistory, list[CompanyHistory], list[str]]:
        target_company = (
            target_key if isinstance(target_key, Company) else get_company(target_key)
        )
        target = self.load_company(target_company)
        peer_companies, selection_notes = self.select_peers(
            target_company, explicit_peers, auto_peers
        )
        if target_company.market == "US":
            target.source_notes.update(target_company.identity_metadata.get("source_notes", {}))
        elif target_company.market == "SG":
            for key, value in target_company.identity_metadata.get("source_notes", {}).items():
                target.source_notes.setdefault(key, value)
        if auto_peers:
            selection_notes.insert(
                0,
                f"自动识别行业：{target_company.subsector}（{target_company.sector}）",
            )
        peers: list[CompanyHistory] = []
        for company in peer_companies:
            try:
                peers.append(self.load_company(company))
            except Exception as exc:  # noqa: BLE001 - a missing peer must not kill report
                logger.warning("peer %s failed: %s", company.key, exc)
                selection_notes.append(f"警告：{company.name} 数据加载失败（{exc}），已从同行表剔除。")
        if not target_company.is_etf and len(peers) < 3:
            selection_notes.append(
                ("[peers_insufficient] " if target_company.market == "SG" else "")
                + f"警告：仅成功加载 {len(peers)} 家同行，低于 3 家；跨市场比较的统计意义有限。"
            )
        return target, peers, selection_notes

    # ------------------------------------------------------------------
    # Dual listing
    # ------------------------------------------------------------------
    def dual_listing_snapshot(self, company: Company) -> dict[str, object] | None:
        info = DUAL_LISTINGS.get(company.key)
        if not info:
            return None
        chart = self.yahoo.chart(info["yahoo"], range_="10y")
        fx, fx_note = self._current_fx(info["price_currency"], company.financial_currency)
        price_fin = chart.current_price * fx if fx is not None else None
        target = self._histories.get(company.key)
        if target is None:
            target = self.load_company(company)
        premium = (
            target.current_price_fin / price_fin - 1.0
            if price_fin and target.current_price_fin is not None
            and target.current_price_date == chart.current_date else None
        )
        return {
            "name": info["name"],
            "key": info["key"],
            "price": chart.current_price,
            "price_currency": info["price_currency"],
            "price_fin": price_fin,
            "fx": fx,
            "a_share_premium": premium,
            "fx_source": fx_note,
            "date": chart.current_date.isoformat(),
        }
