"""Power Assets FY25 and 2026H1. Sources and dated disposal in industry_kpis.yaml."""
import json
from dataclasses import replace
from datetime import date

import pytest
from xborder.cli import _bundle_json
from xborder.config import Settings
from xborder.drivers import build_driver_model
from xborder.holding import holding_evidence
from xborder.industry import build_industry_panel
from xborder.providers.hk_statements import Statement
from xborder.report import render_report
from xborder.valuation import evaluate
from xborder.workbench import calculate

from tests.test_workbench import bundle, recipe


class Disclosures:
    def _hk_statement(self, table, code, end, *, interim):
        assert (code, end, interim) == ("00006", date(2026, 6, 30), True)
        values = {"004011202": 1295e6, "004011203": 1870e6, "004010007": 11286e6,
                  "004025002": 14704e6, "004002010": 45268e6, "004011010": 815e6,
                  "004020001": 1948e6, "005002": 2027e6, "003999": 453e6}
        return Statement(values, dict(status="ok", complete=True, accounting_standard="HK", currency="HKD"),
                         [dict(REPORT_TYPE="中报", ACCOUNT_STANDARD="HK")])


def holding(missing=False):
    b = bundle()
    h = b.target
    h.company = replace(h.company, key="0006.HK", market="HK", financial_currency="HKD",
                        price_currency="HKD", description="投资控股", subsector="电力公用事业")
    h.current_shares = 2131105154
    y = h.latest
    y.shares, y.eps, y.currency, y.filing_date = h.current_shares, 2.93, "HKD", date(2026, 4, 21)
    y.net_income, y.revenue, y.cfo = 6236e6, 771e6, 884e6
    y.investment_income_cash = None if missing else 4430e6
    y.sources["equity_method"] = json.dumps(dict(
        associate=2086e6, joint=4056e6, profit=y.net_income, disposal_gain=None, cash=2531e6,
        short_loan=1399e6, long_loan=1920e6, interims=[dict(end="2026-06-30", filed="2026-08-31")]))
    b.industry = build_industry_panel(h, [], Disclosures())
    b.driver_model = build_driver_model(h, b.industry, b.assumptions, 7)
    b.valuations = evaluate(h, b.assumptions, Settings(), b.driver_model, industry_panel=b.industry)
    b.valuation_basis = "model" if b.valuations else "unavailable"
    if hasattr(b, "availability_policy"):
        b.availability_policy = "current"
    b.__post_init__()
    return b


def test_cash_and_equity_are_distinct():
    b = holding()
    from xborder.export_contract import export_schema
    data = _bundle_json(b)
    mode = data["valuations"]["base"]["terminal_mode"]
    assert mode == "perpetual"
    assert data["driver_model"]["profile"] == "holding"
    assert mode in export_schema()["$defs"]["scenario"]["properties"]["terminal_mode"]["enum"]
    h = b.target
    assert h.latest.payout == pytest.approx(2.82 / 2.93)
    assert b.industry["tier2"]["received"] == 5314e6
    assert b.industry["tier2"]["latest"]["received"] == 2027e6
    h.company = replace(h.company, key="9999.HK")
    assert holding_evidence(h)
    h.latest.sources["equity_method"] = json.dumps(dict(profit=6236e6, joint=20e6))
    assert not holding_evidence(h)


def test_cash_flow_sotp_and_workbench():
    b = holding()
    request = recipe(b)
    shares = 2131105154
    cash = 42505e6 / shares - .78
    for scenario, g in zip(("low", "base", "high"), (0, .02, .03)):
        for r in (.05, .07, .09):
            expected = cash + (884e6 + 4430e6 - 3570e6 * .4) / shares / (r - g)
            assert b.valuations[scenario].hurdle_prices[r] == pytest.approx(expected)
    request["parameters"]["base"].update(first_remittance=40, opening_cash=410, remittance_growth=.01,
                                         extra_investment=[0, 1, 0, 0, 0, 0, 2])
    edited = calculate(request)
    expected = (410 + 40/.06 - 1/1.07**2 - 2/1.07**7)*1e8/shares
    data = _bundle_json(edited)
    assert data["charts"]["composition"]["total"] == pytest.approx(expected)
    assert data["sensitivity"][0]["price"] == pytest.approx(expected)
    assert data["driver_model"]["dcf_paths"]["hurdle"]["base"][0]["value"] == pytest.approx(expected)
    assert data["workbench"]["prices"]["base"]["0.07"] == pytest.approx(expected)
    assert data["charts"]["operating"]["metrics"][0]["history"][-1]["value"] == 5314e6
    assert f"{expected:.2f}" in render_report(edited)
    assert edited.valuations["low"].hurdle_prices == b.valuations["low"].hurdle_prices
    with pytest.raises(ValueError, match="权益法"):
        calculate(dict(request, model_id="statement"))


def test_unavailable_is_not_statement():
    b = holding(missing=True)
    assert not b.valuations
    assert b.driver_model["profile"] == "holding"
    assert "已收股息缺失" in render_report(b)
