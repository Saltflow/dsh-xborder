from copy import deepcopy
from datetime import date

import pytest
from xborder.drivers import build_driver_model, dcf_path
from xborder.identity import known_company
from xborder.industry import _curated_panel
from xborder.providers.eastmoney import _period_end_shares
from xborder.valuation import price_for_hurdle

from tests.test_driver_models import assumptions, history


@pytest.mark.parametrize("ticker", ["0883.HK", "600938.SS", "0857.HK", "601857.SS"])
def test_quote_bridge_replacement_and_segment_cash(ticker):
    company = known_company(ticker)
    data = _curated_panel(company, "oil_gas")
    h = history(company)
    h.current_price_date = date(2026,11,26)
    h.current_shares = data["oil_disclosures"]["shares"]
    panel = dict(profile="oil_gas", tier2=data)

    def projection(**params):
        result = build_driver_model(h,panel,assumptions(),7,overrides=params)
        assert result["status"] == "ok", result
        return result["projections"]["base"]
    finite = projection(reserve_replacement=0)
    renewed = projection()
    assert renewed.assumptions["reserve_replacement"] == 1.0
    b = finite.bridge["oil_reserves"]
    d = data["oil_disclosures"]
    assert b["opening_reserves_mmboe"] == pytest.approx(d["reserves_mmboe"] - d["production_mmboe"]*330/273)
    assert b["cash"]/1e6 == pytest.approx(d["cash_mm"]+(d["cfo_mm"]-d["cash_capex_mm"])*57/273-sum(e["amount_mm"] for e in d["payments"]))
    assert b["debt"] == sum(d["debt_components_mm"])*1e6
    assert b["elapsed_production_mmboe"] + b["rows"][0]["production"] == pytest.approx(d["production_target"]["mmboe"][1])
    assert b["annual_capacity_reference_mmboe"] == pytest.approx(d["production_mmboe"]*365/273)
    assert b["rows"][0]["discount_years"] == pytest.approx(35/365)
    assert renewed.reserve_end_mmboe == pytest.approx(finite.reserve_start_mmboe)
    assert renewed.bridge["oil_reserves"]["cash"] == b["cash"]
    assert dcf_path(finite,.07)[0]["value"] == pytest.approx(price_for_hurdle(finite,.07))
    assert all(x["fcf"] == pytest.approx(x["upstream_cash"] + x["other_cash"] - x["replacement_cost"])
               for x in renewed.bridge["operating_path"])
    assert price_for_hurdle(projection(reserve_replacement=1,finding_cost_cny_boe=1000),.07) < price_for_hurdle(renewed,.07)
    if "segment_profit_mm" in d:
        stopped = projection(volume_growth=-1)
        assert all(x["upstream_cash"] == 0 and x["other_cash"] > 0 for x in stopped.bridge["operating_path"])
        residual = projection(reserve_replacement=0,other_exit_years=3)
        pv = residual.bridge["oil_reserves"]["other_exit_value"] / 1.07**b["rows"][-1]["discount_years"] / h.current_shares
        assert price_for_hurdle(residual,.07)-price_for_hurdle(finite,.07) == pytest.approx(pv)
    prior = deepcopy(h)
    prior.current_price_date = date(2026,9,30)
    assert build_driver_model(prior,panel,assumptions(),7)["status"] == "unavailable"


def test_paid_in_capital_never_becomes_a_share_count():
    balance = {"SHARE_CAPITAL":75_180e6, "TOTAL_PARENT_EQUITY":802_750e6}
    assert _period_end_shares({},balance)[0] is None
    assert _period_end_shares({"BPS":16.889349404172,"TOTAL_SHARE":47529953984},balance)[0] == 47529953984
    assert _period_end_shares({"BPS":20,"TOTAL_SHARE":1},balance)[0] == 802750e6/20
