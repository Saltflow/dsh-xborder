"""HK profile authority and fail-closed disclosure across exports and replay."""
import json
from dataclasses import replace

import pytest

from tests.test_workbench import bundle
from xborder.cache import CachedResponse, DataUnavailable
from xborder.cli import _bundle_json
from xborder.providers.eastmoney import EastmoneyProvider, HK_PROFILE
from xborder.report import render_report
from xborder.shares import share_basis
from xborder.workbench import calculate, make_snapshot, prepare


class ProfileCache:
    def __init__(self, fault=""):
        self.fault = fault

    def get_json(self, url, params, **kwargs):
        if params['reportName']=='RPT_F10_BASIC_ORGINFO':
            assert params['filter']=='(STR_CODEH="09999.HK")'
            return CachedResponse(url,'2026-12-04T04:00:00+00:00',200,{'success':False,'code':9201,'message':'返回数据为空','result':None},False,'synthetic-no-pair')
        assert params["reportName"] == HK_PROFILE
        assert params["filter"] == '(SECUCODE="09999.HK")'
        if self.fault == "source_failed":
            raise DataUnavailable("test transport failure")
        row = dict(SECUCODE="09999.HK", HK_SHARES=3201266506,
                   REG_CAPITAL="100030000 USD", REG_PLACE="Cayman Islands",
                   LISTING_DATE="2020-06-11", FOUND_DATE="1999-07-06")
        if self.fault in ("missing", "zero", "negative", "nan", "inf", "boolean"):
            row["HK_SHARES"] = {"missing": None, "zero": 0, "negative": -1,
                                "nan": "NaN", "inf": "Infinity", "boolean": True}[self.fault]
        if self.fault == "identity": row["SECUCODE"] = "00700.HK"
        if self.fault == "partial": row["REG_PLACE"] = "中国"
        if self.fault == "scope": row["REG_PLACE"] = None
        rows = [] if self.fault == "empty" else [row]
        if self.fault == "conflict": rows.append({**row, "HK_SHARES": 3201266507})
        payload = {"result": None, "success": False} if self.fault == "api_error" else {"result": {"data": rows}}
        return CachedResponse(url, "2026-12-04T04:00:00+00:00", 200,
                              payload, False, "fixture-hash",
                              stale=self.fault == "stale", refresh_failed=self.fault == "refresh_failed")


def hk_bundle(fault=""):
    b = bundle()
    b.target.company = replace(b.target.company, key="9999.HK", market="HK", eastmoney=None)
    for y in b.target.years:
        y.sources["shares"] = "derived:equity/BPS"
    provider = EastmoneyProvider(ProfileCache(fault))
    provider._fetch_hk_history = lambda company: (b.target.years, {"provider": "eastmoney_hk"})
    _, notes = provider.fetch_hk(b.target.company)
    b.target.source_notes = notes
    b.target.current_shares = float(notes["current_shares"]) if notes["current_shares"] else None
    return replace(b)


def test_hk_direct_shares_win_without_rewriting_annual_history():
    b = hk_bundle()
    original = b.target.latest.shares
    basis = share_basis(b.target)
    assert basis["selected_value"] == 3201266506
    assert basis["selected_observation"]["authority"] == "direct_disclosure"
    assert basis["as_of"] == "未知"
    assert basis["share_source"] == f"Eastmoney {HK_PROFILE}.HK_SHARES"
    data = _bundle_json(b)
    assert data["target"]["share_source"] == basis["share_source"]
    assert data["target"]["as_of"] == "未知"
    assert data["valuations"] and data["workbench"]["prices"]
    c = next(c for c in data["caveats"] if c["code"] == "A02")
    assert "股数来自港交所披露的已发行股本" in c["user_text"]
    assert "观察日期未知" in c["user_text"] and "REG_CAPITAL" in c["user_text"]
    assert c["user_text"] in render_report(b)
    replay = calculate(data["workbench"]["recipe"])
    assert replay.target.valuation_shares == 3201266506 and replay.valuations
    assert b.target.latest.shares == original


@pytest.mark.parametrize("fault", ["missing", "empty", "zero", "negative", "nan", "inf", "boolean", "api_error", "source_failed",
                                  "stale", "refresh_failed", "identity", "conflict"])
def test_hk_failure_clears_prices_and_exposes_field_and_reason(fault):
    b = hk_bundle(fault)
    # A previously displayed price must not survive an unavailable profile.
    b.workbench = prepare(bundle())
    b = replace(b)
    data = _bundle_json(b)
    assert not data["valuations"] and not data["workbench"].get("prices")
    assert not data["workbench"].get("traces") and data["central"] is None
    assert b.target.valuation_shares is None and b.target.market_cap_fin is None
    c = next(c for c in data["caveats"] if c["code"] == "A02")
    assert c["action"] == "pause_valuation" and "HK_SHARES" in c["user_text"]
    assert c["reason"] and c["source_detail"]["status"] != "ok"
    assert c["user_text"] in render_report(b)
    request = prepare(bundle())["recipe"]
    request["snapshot"] = make_snapshot(b)
    replay = calculate(request)
    assert not replay.valuations and not replay.workbench.get("prices")
    assert json.loads(b.target.source_notes["current_shares_evidence"])["as_of"] == "未知"
