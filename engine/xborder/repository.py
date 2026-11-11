"""Orchestration: raw providers -> validated seven-year company histories."""

from __future__ import annotations

import logging
import math
from datetime import date
from pathlib import Path
from typing import Iterable

from .cache import Cache, DataUnavailable
from .config import MANUAL_DIR, Settings
from .models import Company, CompanyHistory, FiscalYear, MarketYear
from .providers.eastmoney import EastmoneyProvider
from .providers.manual import load_manual_csv
from .providers.sec import SecProvider
from .providers.stockanalysis import StockAnalysisProvider
from .providers.yahoo import YahooProvider
from .universe import COMPANIES, DUAL_LISTINGS, candidates_for, get_company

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
        fx = self.yahoo.fx_rate(
            company.price_currency, company.financial_currency, year.period_end
        )
        price_fin = bar.close * fx
        # Prefer company-reported per-share metrics: they already reflect
        # preferred dividends / other equity instruments and avoid mixing a
        # period-end share count with a weighted-average EPS.
        pe = price_fin / year.eps if year.eps and year.eps > 0 else None
        pb = price_fin / year.bvps if year.bvps and year.bvps > 0 else None
        dividend_yield = (
            year.dps / price_fin
            if year.dps is not None and price_fin > 0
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

    def load_company(self, company: Company) -> CompanyHistory:
        if company.key in self._histories:
            return self._histories[company.key]

        primary, fundamentals_notes = self._primary_fundamentals(company)
        years = self._merge_manual(primary, self._manual_rows(company))
        years = [year for year in years if year.revenue or year.net_income]
        years.sort(key=lambda year: year.period_end)
        if not years:
            raise DataUnavailable(f"no fundamentals for {company.key}")
        years = years[-self.settings.history_years :]

        chart = self.yahoo.chart(company.yahoo, range_="10y")
        market: dict[int, MarketYear] = {}
        for year in years:
            point = self._market_year(company, year, chart)
            if point is not None:
                market[year.year] = point

        fx_current = self.yahoo.fx_rate(
            company.price_currency, company.financial_currency, chart.current_date
        )
        current_price_fin = chart.current_price * fx_current
        current_shares = None
        raw_current_shares = fundamentals_notes.get("current_shares")
        if raw_current_shares:
            try:
                current_shares = float(raw_current_shares)
            except ValueError:
                current_shares = None
        if not current_shares:
            current_shares = years[-1].shares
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
                "前瞻每股指标使用当前股本，历史EPS仍为年报口径，需注意可比性"
            )
        if len(years) < self.settings.history_years:
            flags.append(
                f"仅取得 {len(years)} 个财年数据（目标 {self.settings.history_years} 年），"
                "跨期比较需降权"
            )
        if company.price_currency != company.financial_currency:
            flags.append(
                f"价格币种 {company.price_currency} 与财报币种 {company.financial_currency} "
                f"不同；估值按期末/当前汇率折算，汇率变动会影响本币回报"
            )
        for year in years:
            if year.year not in market:
                flags.append(f"FY{year.year} 缺少年末价格，PE/PB/股息率留空")
            if year.eps is None:
                flags.append(f"FY{year.year} 缺 EPS")
            if year.bvps is None:
                flags.append(f"FY{year.year} 缺 BVPS")
            if year.net_income is None:
                flags.append(f"FY{year.year} 缺归母净利润")

        # Split/dividend-adjusted total return needs a continuous adjusted series.
        source_notes = dict(fundamentals_notes)
        source_notes["price"] = (
            f"Yahoo Finance chart: {chart.symbol} (monthly close, adjusted close, dividends); "
            f"current price date {chart.current_date.isoformat()}"
        )
        source_notes["fx"] = (
            f"Yahoo Finance FX (USD cross); {company.price_currency}->"
            f"{company.financial_currency} current rate {fx_current:.4f}"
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

    def select_peers(
        self,
        target: Company,
        explicit: Iterable[str] | None = None,
    ) -> tuple[list[Company], list[str]]:
        if explicit:
            companies = [COMPANIES[key] for key in explicit]
            notes = ["用户显式指定同行，跳过硬编码的自动筛选。"]
            return companies, notes

        candidates = candidates_for(target)
        remaining = list(candidates)
        selected: list[Company] = []
        covered = {target.market}
        notes: list[str] = [
            f"从 {len(candidates)} 家同行业候选中，按子行业、业务标签、市场规模和"
            "市场分散度自动选择 3–5 家。"
        ]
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
        if auto_peers or target_company.key not in COMPANIES:
            peer_companies = list(auto_peers or [])
            selection_notes = [
                f"自动识别行业：{target_company.subsector}（{target_company.sector}）",
                f"从同行业板块动态发现 {len(peer_companies)} 家候选同行；"
                "数据不足或重复上市的同行会在加载时剔除。",
            ]
            if not peer_companies:
                selection_notes.append(
                    "警告：未发现可用的动态同行；本次仅做公司自身分析，"
                    "同行比较的统计意义有限。"
                )
            if explicit_peers:
                peer_companies = [get_company(key) for key in explicit_peers]
                selection_notes.append("用户显式指定同行，覆盖动态同行。")
        else:
            peer_companies, selection_notes = self.select_peers(
                target_company, explicit_peers
            )
        from .identity import issuer_key
        peers: list[CompanyHistory] = []
        seen_issuers = {issuer_key(target_company)}
        for company in peer_companies:
            identity = issuer_key(company)
            if identity in seen_issuers:
                continue
            seen_issuers.add(identity)
            try:
                peers.append(self.load_company(company))
            except Exception as exc:  # noqa: BLE001 - a missing peer must not kill report
                logger.warning("peer %s failed: %s", company.key, exc)
                selection_notes.append(f"警告：{company.name} 数据加载失败（{exc}），已从同行表剔除。")
        if len(peers) < 3:
            selection_notes.append(
                f"警告：仅成功加载 {len(peers)} 家同行，低于 3 家；跨市场比较的统计意义有限。"
            )
        return target, peers, selection_notes

    # ------------------------------------------------------------------
    # Dual listing
    # ------------------------------------------------------------------
    def dual_listing_snapshot(self, company: Company) -> dict[str, object] | None:
        info = DUAL_LISTINGS.get(company.key)
        if not info and company.dual_listing:
            from .identity import known_company
            alternate = known_company(company.dual_listing)
            if alternate:
                info = {"key": alternate.key, "name": alternate.name,
                        "yahoo": alternate.yahoo, "price_currency": alternate.price_currency}
        if not info:
            return None
        chart = self.yahoo.chart(info["yahoo"], range_="10y")
        fx = self.yahoo.fx_rate(
            info["price_currency"], company.financial_currency, chart.current_date
        )
        price_fin = chart.current_price * fx
        target = self._histories.get(company.key)
        if target is None:
            target = self.load_company(company)
        premium = target.current_price_fin / price_fin - 1.0 if price_fin else None
        return {
            "name": info["name"],
            "key": info["key"],
            "price": chart.current_price,
            "price_currency": info["price_currency"],
            "price_fin": price_fin,
            "fx": fx,
            "selected_listing_premium": premium,
            "a_share_premium": premium if company.market == "A" else (1 / (1 + premium) - 1 if premium is not None else None),
            "date": chart.current_date.isoformat(),
        }
