"""Regression coverage for audit A09/A10/A11 and the CNOOC A/H data basis.

A09  CGN Power (01816.HK / 003816.SZ) peers must be nuclear/power companies
     from the curated industry data, never the fixed coal/oil energy pool; the
     same issuer's other listing is excluded and a short bench is reported.
A10  A curated local profile that disagrees with the company's industry
     metadata must be surfaced as ``profile_conflict`` + notes, not silently
     preferred.
A11  HK share counts must be validated against an independent field
     (revenue / per-share revenue), never against ``net_income / EPS`` itself;
     when no independent source exists the history must say so.
AH   Annual share counts that deviate >20% from the current total fall back to
     the current count with a warning when the EPS-implied count does not
     corroborate the field; a corroborated >20% change is kept and flagged.
     Gross margin comes from one formula with an explicit A/H definition flag.

All provider tests use synthetic rows; no network or real cache is required.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest
from xborder.cache import Cache, DataUnavailable
from xborder.config import settings_for
from xborder.identity import known_company
from xborder.industry import build_industry_panel, profile_conflict, profile_for
from xborder.models import Company, FiscalYear
from xborder.providers.eastmoney import (
    A_BALANCE,
    A_CASHFLOW,
    A_INCOME,
    A_MAIN,
    HK_BALANCE,
    HK_CASHFLOW,
    HK_INCOME,
    EastmoneyProvider,
)
from xborder.repository import ResearchRepository
from xborder.universe import COMPANIES

from tests.test_industry_panel import make_company, make_history

# Synthetic CNOOC-vintage rows: same issuer, same revenue/profit/EPS, but the
# A-share period-end share field is the known-bad capital amount (75.18bn).
REVENUE = 398_220_000_000.0
OPERATING_COST_A = 193_261_000_000.0
OPERATING_EXPENSE_HK = 87_919_000_000.0
DEPRECIATION_HK = 79_771_000_000.0
NET_INCOME = 122_082_000_000.0
NET_INCOME_TOTAL = 122_148_000_000.0
EPS = 2.57
CURRENT_SHARES = 47_529_953_984.0
PER_SHARE_REVENUE = 8.37829550885
A_SHARE_CAPITAL_FIELD = 75_180_000_000.0
EQUITY_HK = 802_750_000_000.0

REPORT_DATE = "2025-12-31 00:00:00"


# ---------------------------------------------------------------------------
# A09 peer selection
# ---------------------------------------------------------------------------
def test_cgn_h_peers_are_nuclear_not_coal_or_oil():
    repo = ResearchRepository(settings_for(offline=True))
    target = known_company("01816.HK")
    peers, notes = repo.select_peers(target)
    keys = {peer.key for peer in peers}

    assert keys == {"601985.SS", "000958.SZ"}
    # Same issuer's A-share listing is the same business, not a peer.
    assert "003816.SZ" not in keys
    # None of the fixed energy pool (coal/oil) may pad a nuclear comparison.
    energy_pool = set(COMPANIES) & {
        "601088.SS",
        "601898.SS",
        "601225.SS",
        "0883.HK",
        "0857.HK",
    }
    assert not keys & energy_pool
    assert {profile_for(peer) for peer in peers} <= {"nuclear", "nuclear_platform"}
    joined = "\n".join(notes)
    assert "003816.SZ" in joined and "同一发行人" in joined
    assert "已排除行业不匹配的候选" in joined
    assert not any("中国神华" in note for note in notes if "选中" in note)


def test_cgn_a_peers_exclude_its_h_listing():
    repo = ResearchRepository(settings_for(offline=True))
    target = known_company("003816.SZ")
    peers, notes = repo.select_peers(target)
    keys = {peer.key for peer in peers}

    assert {"601985.SS", "000958.SZ"} <= keys
    assert "1816.HK" not in keys
    assert "003816.SZ" not in keys
    assert not keys & {"601088.SS", "601898.SS", "601225.SS", "0883.HK", "0857.HK"}
    assert keys == {"601985.SS", "000958.SZ"}


def test_curated_peers_are_loadable_company_metadata():
    repo = ResearchRepository(settings_for(offline=True))
    peers, _ = repo.select_peers(known_company("01816.HK"))
    by_key = {peer.key: peer for peer in peers}
    cnoc = by_key["601985.SS"]
    assert (cnoc.market, cnoc.exchange) == ("A", "SSE")
    assert cnoc.eastmoney == "601985.SH"
    assert cnoc.yahoo == "601985.SS"
    cgn_platform = by_key["000958.SZ"]
    assert (cgn_platform.market, cgn_platform.exchange) == ("A", "SZSE")
    assert cgn_platform.sector == "energy"


def test_curated_universe_company_keeps_same_profile_peer_pool():
    repo = ResearchRepository(settings_for(offline=True))
    peers, _ = repo.select_peers(COMPANIES["601088.SS"])
    keys = {peer.key for peer in peers}
    # The same final business screen now applies to in-universe targets too:
    # only coal names pass; the old coal+oil pool is no longer used.
    assert keys == {"601898.SS", "601225.SS"}


def test_identity_only_target_without_comparable_reports_notes_instead_of_padding():
    target = Company(
        key="TEST.SS",
        name="无同业公司",
        name_en="No Peer Co",
        market="A",
        exchange="SSE",
        sector="generic",
        subsector="海运",
        financial_currency="CNY",
        price_currency="CNY",
        fiscal_year_end="12-31",
        yahoo="TEST.SS",
        description="synthetic identity-only target",
    )
    repo = ResearchRepository(settings_for(offline=True))
    peers, notes = repo.select_peers(target)
    assert peers == []
    joined = "\n".join(notes)
    assert "没有通过统一业务筛选" in joined
    assert "不以无关行业公司凑数" in joined


# ---------------------------------------------------------------------------
# A10 profile conflict between curated picture and company metadata
# ---------------------------------------------------------------------------
def test_profile_conflict_is_explicit_and_profile_contract_unchanged():
    cnooc = known_company("0883.HK")
    assert profile_conflict(cnooc) is None
    bank_like_cnooc = replace(cnooc, sector="financial", subsector="银行")

    # Contract used by build_driver_model: the curated profile stays first.
    assert profile_for(bank_like_cnooc) == "oil_gas"
    conflict = profile_conflict(bank_like_cnooc)
    assert conflict is not None
    assert conflict["curated"] == "oil_gas"
    assert conflict["metadata"] == "bank"
    assert "冲突" in conflict["message"] and "复核" in conflict["message"]

    history = make_history(bank_like_cnooc, [0.3] * 7)
    panel = build_industry_panel(history, [], provider=None)
    assert panel["profile"] == "oil_gas"
    assert panel["profile_conflict"] == conflict
    assert "冲突" in panel["profile_basis"]
    joined = "\n".join(panel["notes"])
    assert "画像冲突" in joined
    assert "需人工复核" in joined


def test_profile_conflict_absent_when_metadata_agrees_or_is_uncurated():
    cnooc = known_company("0883.HK")
    assert profile_conflict(cnooc) is None
    uncovered = make_company("999999.SZ", sector="energy", subsector="煤炭")
    assert profile_conflict(uncovered) is None


# ---------------------------------------------------------------------------
# A11 / AH: HK share count and gross margin must have independent sources
# ---------------------------------------------------------------------------
def _hk_statements():
    return {
        HK_INCOME: {
            "004025002": NET_INCOME,  # attributable profit
            "004025001": 66_000_000.0,  # minority interest
            "004001999": REVENUE,
            "004005001": OPERATING_EXPENSE_HK,
            "004007999": REVENUE - OPERATING_EXPENSE_HK,
            "004010008": DEPRECIATION_HK,
        },
        HK_BALANCE: {
            "004030999": EQUITY_HK,
            "004002010": 214_695_000_000.0,
        },
        HK_CASHFLOW: {
            "007004": 60_432_000_000.0,
            "003999": 209_042_000_000.0,
            "005005": 111_555_000_000.0,
        },
    }


def _hk_row(**overrides):
    row = {
        "REPORT_DATE": REPORT_DATE,
        "REPORT_TYPE": "2025/FY",
        "OPERATE_INCOME": REVENUE,
        "PER_OI": PER_SHARE_REVENUE,
        "BASIC_EPS": EPS,
        "HOLDER_PROFIT": NET_INCOME_TOTAL,
        "BPS": 16.889349404172,
        "ROE_AVG": 15.749488162921,
        "DIVI_RATIO": 19.3296108949,
        "GROSS_PROFIT": REVENUE - OPERATING_EXPENSE_HK,
        "GROSS_PROFIT_RATIO": (
            (REVENUE - OPERATING_EXPENSE_HK) / REVENUE * 100.0
        ),
        "NOTICE_DATE": REPORT_DATE,
    }
    row.update(overrides)
    return row


def _hk_provider(tmp_path, monkeypatch, rows, statements=None):
    provider = EastmoneyProvider(Cache(tmp_path))
    statements = statements or _hk_statements()
    monkeypatch.setattr(provider, "_hk_main", lambda code: list(rows), raising=False)
    monkeypatch.setattr(provider, "_hk_share_notes", lambda company, code: {})

    def fake_statement(report_name, code, period_end):
        by_date = statements.get(report_name, {})
        if period_end.isoformat() in by_date:
            return by_date[period_end.isoformat()]
        return by_date

    monkeypatch.setattr(provider, "_hk_statement", fake_statement, raising=False)
    return provider


def test_hk_shares_come_from_independent_per_share_revenue(tmp_path, monkeypatch):
    provider = _hk_provider(tmp_path, monkeypatch, [_hk_row()])
    years, _ = provider.fetch_hk(known_company("0883.HK"))
    latest = years[0]

    independent = REVENUE / PER_SHARE_REVENUE
    eps_implied = NET_INCOME / EPS
    assert latest.shares == pytest.approx(independent)
    # The old pseudo-check compared net_income/eps with itself.  The field now
    # comes from a different source, so the two values are allowed to differ.
    assert latest.shares != pytest.approx(eps_implied, rel=1e-9)
    assert "PER_OI" in latest.sources["shares"]
    assert not any("无法独立校验股数口径" in flag for flag in latest.flags)


def test_hk_shares_mismatch_is_a_real_cross_check_not_self_comparison(
    tmp_path, monkeypatch
):
    # Keep the independent PER_OI share count but report a 7% higher EPS-implied
    # count: a genuine independent check must fire here.
    wrong_eps = NET_INCOME / (REVENUE / PER_SHARE_REVENUE * 1.07)
    provider = _hk_provider(tmp_path, monkeypatch, [_hk_row(BASIC_EPS=wrong_eps)])
    years, _ = provider.fetch_hk(known_company("0883.HK"))
    latest = years[0]

    assert latest.shares == pytest.approx(REVENUE / PER_SHARE_REVENUE)
    joined = "\n".join(latest.flags)
    assert "差异>3%" in joined
    assert "独立字段" in joined


def test_hk_shares_without_independent_field_are_flagged_unverifiable(
    tmp_path, monkeypatch
):
    row = _hk_row()
    row.pop("PER_OI")
    provider = _hk_provider(tmp_path, monkeypatch, [row])
    years, _ = provider.fetch_hk(known_company("0883.HK"))
    latest = years[0]

    assert latest.shares == pytest.approx(NET_INCOME / EPS)
    joined = "\n".join(latest.flags)
    assert "无法独立校验股数口径" in joined
    assert "EPS" in joined
    assert "已校验" not in joined and "校验通过" not in joined
    assert "EPS" in latest.sources["shares"]


def test_hk_statement_fallback_marks_share_count_unverifiable(tmp_path, monkeypatch):
    provider = EastmoneyProvider(Cache(tmp_path))

    def no_main(code):
        raise DataUnavailable("no GMAININDICATOR for this HK bank")

    monkeypatch.setattr(provider, "_hk_main", no_main, raising=False)
    statements = {
        HK_INCOME: {
            "002001001": REVENUE,
            "002014002": NET_INCOME,
            "002027002": EPS,
        },
        HK_BALANCE: {"002009999": EQUITY_HK},
        HK_CASHFLOW: {"007004": 60_432_000_000.0},
    }

    def fake_statement(report_name, code, period_end):
        return statements.get(report_name, {})

    monkeypatch.setattr(provider, "_hk_statement", fake_statement, raising=False)
    years, notes = provider._fetch_hk_financial_from_statements(
        known_company("0883.HK"), "00883"
    )
    assert years
    for year in years:
        assert any("无法独立校验股数口径" in flag for flag in year.flags)
    assert notes["provider"] == "eastmoney_hk_statements"


def test_hk_gross_margin_is_one_formula_with_explicit_definition(
    tmp_path, monkeypatch
):
    provider = _hk_provider(tmp_path, monkeypatch, [_hk_row()])
    years, _ = provider.fetch_hk(known_company("0883.HK"))
    latest = years[0]

    expected = (REVENUE - OPERATING_EXPENSE_HK) / REVENUE
    assert latest.gross_margin == pytest.approx(expected)
    assert "营运支出" in latest.sources["gross_margin"]
    joined = "\n".join(latest.flags)
    # Same formula as A-share, different statement definition: both the
    # alternative incl-DD&A number and the A/H non-comparability are explicit.
    comparable = expected - DEPRECIATION_HK / REVENUE
    assert f"{comparable * 100:.2f}%" in joined
    assert "A/H" in joined and "尚未完全调节一致" in joined


def test_hk_gross_margin_indicator_disagreement_is_flagged(tmp_path, monkeypatch):
    row = _hk_row(GROSS_PROFIT_RATIO=60.0)
    provider = _hk_provider(tmp_path, monkeypatch, [row])
    years, _ = provider.fetch_hk(known_company("0883.HK"))
    latest = years[0]

    # The statement-derived value wins over the provider ratio.
    assert latest.gross_margin == pytest.approx(
        (REVENUE - OPERATING_EXPENSE_HK) / REVENUE
    )
    assert any("差异>0.5pp" in flag for flag in latest.flags)


# ---------------------------------------------------------------------------
# A-share provider + AH fallback
# ---------------------------------------------------------------------------
def _a_reports(*, xsml=51.4687860981, operating_cost=OPERATING_COST_A):
    main_row = {
        "REPORT_DATE": REPORT_DATE,
        "PARENTNETPROFIT": NET_INCOME,
        "TOTALOPERATEREVE": REVENUE,
        "EPSJB": EPS,
        "BPS": 16.889349404172,
        "TOTAL_SHARE": CURRENT_SHARES,
        "XSMLL": xsml,
        "ROEJQ": 15.749488162921,
        "NOTICE_DATE": REPORT_DATE,
    }
    income_row = {
        "REPORT_DATE": REPORT_DATE,
        "TOTAL_OPERATE_INCOME": REVENUE,
        "OPERATE_COST": operating_cost,
        "PARENT_NETPROFIT": NET_INCOME,
        "BASIC_EPS": EPS,
    }
    balance_row = {
        "REPORT_DATE": REPORT_DATE,
        "SHARE_CAPITAL": A_SHARE_CAPITAL_FIELD,
        "TOTAL_PARENT_EQUITY": 802_750_000_000.0,
        "MONETARYFUNDS": 214_695_000_000.0,
    }
    cashflow_row = {
        "REPORT_DATE": REPORT_DATE,
        "NETCASH_OPERATE": 209_042_000_000.0,
        "CONSTRUCT_LONG_ASSET": 111_555_000_000.0,
        "ASSIGN_DIVIDEND_PORFIT": 60_432_000_000.0,
    }
    return {
        A_MAIN: [main_row],
        A_INCOME: [income_row],
        A_BALANCE: [balance_row],
        A_CASHFLOW: [cashflow_row],
    }


def _a_provider(tmp_path, monkeypatch, **kwargs):
    provider = EastmoneyProvider(Cache(tmp_path))
    reports = _a_reports(**kwargs)
    monkeypatch.setattr(
        provider,
        "_a_report",
        lambda report_name, secucode, page_size=500: list(reports[report_name]),
        raising=False,
    )
    monkeypatch.setattr(provider, "_a_dividends", lambda code: {}, raising=False)
    return provider


def test_a_share_gross_margin_derived_from_statements_and_mismatch_flagged(
    tmp_path, monkeypatch
):
    provider = _a_provider(tmp_path, monkeypatch, xsml=40.0)
    years, _ = provider.fetch_a(known_company("600938.SS"))
    latest = years[-1]

    assert latest.gross_margin == pytest.approx(
        (REVENUE - OPERATING_COST_A) / REVENUE
    )
    assert "营业成本" in latest.sources["gross_margin"]
    assert any("差异>0.5pp" in flag for flag in latest.flags)


def test_a_share_flags_ah_margin_definition_and_bad_share_field(
    tmp_path, monkeypatch
):
    provider = _a_provider(tmp_path, monkeypatch)
    years, notes = provider.fetch_a(known_company("600938.SS"))
    latest = years[-1]

    assert latest.shares == pytest.approx(CURRENT_SHARES)
    assert "BPS" in latest.sources["shares"]
    assert float(notes["current_shares"]) == pytest.approx(CURRENT_SHARES)
    joined = "\n".join(latest.flags)
    assert "毛利率尚未完全调节一致" in joined
    assert "期末股本字段" in joined
    assert "EPS 隐含加权股本" not in joined


def test_repository_share_fallback_and_ah_alignment(tmp_path, monkeypatch):
    repo = ResearchRepository(settings_for(offline=True))
    a_years, a_notes = _a_provider(tmp_path, monkeypatch).fetch_a(
        known_company("600938.SS")
    )
    h_years, h_notes = _hk_provider(tmp_path, monkeypatch, [_hk_row()]).fetch_hk(
        known_company("0883.HK")
    )

    a_flags = repo._reconcile_annual_shares(
        a_years, float(a_notes["current_shares"])
    )
    h_flags = repo._reconcile_annual_shares(
        h_years, float(h_notes.get("current_shares") or h_years[-1].shares)
    )

    assert not a_flags
    assert not h_flags
    # The original year-end value is preserved; current shares never overwrite it.
    assert a_years[-1].shares == pytest.approx(CURRENT_SHARES)
    assert h_years[-1].shares == pytest.approx(CURRENT_SHARES)
    assert a_years[-1].shares == pytest.approx(h_years[-1].shares)

    # One formula, two statement definitions: the A/H margins stay separate but
    # each history carries its definition and the cross-market warning.
    assert a_years[-1].gross_margin == pytest.approx(
        (REVENUE - OPERATING_COST_A) / REVENUE
    )
    assert h_years[-1].gross_margin == pytest.approx(
        (REVENUE - OPERATING_EXPENSE_HK) / REVENUE
    )
    assert a_years[-1].gross_margin != pytest.approx(h_years[-1].gross_margin)
    assert any("A/H" in flag for flag in a_years[-1].flags)
    assert any("A/H" in flag for flag in h_years[-1].flags)


def test_repository_share_fallback_keeps_corroborated_share_change():
    repo = ResearchRepository(settings_for(offline=True))
    # Year-end 20bn against current 10bn, but EPS-implied shares are also 20bn:
    # This corroborates neither the date nor an actual placement/restructuring.
    years = [
        FiscalYear(
            year=2020,
            period_end=date(2020, 12, 31),
            currency="CNY",
            revenue=300.0,
            net_income=200.0,
            eps=10.0,
            shares=20.0,
        )
    ]
    flags = repo._reconcile_annual_shares(years, 10.0)
    assert years[0].shares == pytest.approx(20.0)
    assert flags and "未回退" in flags[0] and ">20%" in flags[0]
    assert "不能证明真实股本变动" in flags[0]


def test_repository_load_company_preserves_anomalous_share_field(
    tmp_path, monkeypatch
):
    repo = ResearchRepository(settings_for(offline=True))
    company = known_company("600938.SS")
    years = [
        FiscalYear(
            year=2025,
            period_end=date(2025, 12, 31),
            currency="CNY",
            revenue=REVENUE,
            net_income=NET_INCOME,
            eps=EPS,
            bvps=16.889349404172,
            equity=802_750_000_000.0,
            shares=A_SHARE_CAPITAL_FIELD,
            gross_margin=(REVENUE - OPERATING_COST_A) / REVENUE,
        )
    ]
    notes = {"current_shares": str(CURRENT_SHARES), "provider": "synthetic"}
    monkeypatch.setattr(
        repo, "_primary_fundamentals", lambda item: (years, notes), raising=False
    )

    class FakeChart:
        symbol = company.yahoo
        current_date = date(2026, 11, 12)
        current_price = 10.0

        def at(self, target):
            return None

    class FakeYahoo:
        def chart(self, symbol, range_="10y"):
            return FakeChart()

        def fx_rate(self, from_currency, to_currency, at=None):
            return 1.0

    repo.yahoo = FakeYahoo()
    history = repo.load_company(company)

    assert history.latest.shares == pytest.approx(A_SHARE_CAPITAL_FIELD)
    assert history.current_shares == pytest.approx(CURRENT_SHARES)
    assert any("股本口径异常" in flag and ">20%" in flag for flag in history.flags)
    assert any("未用当前股本替换" in flag for flag in history.flags)


# ---------------------------------------------------------------------------
# Industry panel keeps both A/H definitions visible
# ---------------------------------------------------------------------------
def test_industry_panel_flags_mixed_a_h_gross_margin_definitions():
    target = make_history(
        make_company("600938.SS", sector="energy", subsector="石油"),
        [0.5147] * 7,
    )
    peer = make_history(
        make_company(
            "0883.HK",
            sector="energy",
            subsector="oil_gas",
            financial_currency="CNY",
            price_currency="HKD",
        ),
        [0.7792] * 7,
    )
    panel = build_industry_panel(target, [peer], provider=None)
    definitions = panel["tier1"]["definitions"]
    assert {"a_share_operating_cost", "hk_operating_expense"} == set(definitions)
    joined = "\n".join(panel["notes"])
    assert "毛利率口径不一致" in joined
    assert "A股营业成本口径" in joined and "港股营运支出口径" in joined
    assert "不可直接横比" in joined


def test_industry_panel_no_cross_market_note_for_single_market():
    target = make_history(
        make_company("601088.SS", sector="energy", subsector="煤炭"), [0.3] * 7
    )
    peer = make_history(
        make_company("601225.SS", sector="energy", subsector="煤炭"), [0.25] * 7
    )
    panel = build_industry_panel(target, [peer], provider=None)
    assert "毛利率口径不一致" not in "\n".join(panel["notes"])
