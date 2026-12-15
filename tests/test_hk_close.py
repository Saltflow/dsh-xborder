from datetime import date
from types import SimpleNamespace

import pytest

from xborder.cache import DataUnavailable, ttl_for
from xborder.providers.hk_close import KLINE, closing_chart, cutoff, monthly_ordinary, verified_shares
from xborder.share_documents import ShareEvidenceError


DAY = date(2026, 12, 11)
FORM = """FF301 For the month ended: 30 November 2026 Status: New Submission
Name of Issuer: Example Limited Date Submitted: 01 December 2026
II. Movements in Issued Shares and/or Treasury Shares 1. Class of shares Ordinary shares
Type of shares Not applicable Listed on the Exchange (Note 1) Yes Stock code (if listed) 01234
Description Number of issued shares (excluding treasury shares) Number of treasury shares
Total number of issued shares Balance at close of preceding month 1,234 0 1,234
Balance at close of the month 1,234 0 1,234 Public float
III. Details of Movements in Issued Shares"""


def test_single_ordinary_and_conflicts(monkeypatch):
    identity = {"STR_CODEH": "01234.HK"}
    month = monthly_ordinary([FORM], identity)
    assert month["observed_at"] == "2026-11-30" and month["net"] == 1234
    for fault in ("01234", "Ordinary shares", "30 November", "1,234 0 1,234"):
        with pytest.raises(ShareEvidenceError):
            monthly_ordinary([FORM.replace(fault, "99999")], identity)
    duplicate = FORM.replace("III.", "Class of shares Ordinary shares III.")
    with pytest.raises(ShareEvidenceError):
        monthly_ordinary([duplicate], identity)
    month["source_url"] = "https://www1.hkexnews.hk/example.pdf"
    monkeypatch.setattr("xborder.share_source.acquire", lambda *a, **kw:
                        dict(status="single_verified", monthly=month))
    with pytest.raises(DataUnavailable, match="hk_shares"):
        verified_shares(None, {"value": 1235}, DAY, "01234.HK")
    proof = verified_shares(None, {"value": 1234}, DAY, "01234.HK")
    assert proof["record_period"] == month["observed_at"] and "港交所" in proof["disclosure"]


def test_closed_bars_and_strict_source(monkeypatch):
    monkeypatch.setenv("XBORDER_HK_CLOSED_SESSION", "1234.HK:2026-12-11")
    assert cutoff("1234.HK") == DAY and cutoff("2345.HK") is None
    assert ttl_for(KLINE) == ttl_for("https://query1.finance.yahoo.com/v8/finance/chart/")
    data = {"day": [["2026-12-11", "", "3"], ["2026-12-14", "", "4"]],
            "month": [["2026-11-27", "", "2"], ["2026-12-14", "", "4"]]}
    r = SimpleNamespace(payload={"code": 0, "data": {"hk01234": data}}, stale=False, refresh_failed=False)
    cache = SimpleNamespace(get_json=lambda *a, **kw: r)
    chart = closing_chart(cache, "1234.HK", DAY)
    assert chart.current_price == 3 and chart.current_date == DAY
    assert len(chart.bars) == 1 and chart.bars[0].adj_close is None
    assert chart.month_bar(2026, 11).close == 2
    for symbol, day in (("2345.HK", DAY), ("1234.HK", date(2026, 12, 10))):
        with pytest.raises(DataUnavailable):
            closing_chart(cache, symbol, day)
    r.stale = True
    with pytest.raises(DataUnavailable):
        closing_chart(cache, "1234.HK", DAY)
    r.stale = False
    for bad in ("nan", "0", "-1", None):
        data["day"][0][2] = bad
        with pytest.raises(DataUnavailable):
            closing_chart(cache, "1234.HK", DAY)


def test_price_disclosure_in_json_and_report():
    from dataclasses import replace
    from tests.test_workbench import bundle
    from xborder.cli import _bundle_json
    from xborder.report import render_report

    case = bundle()
    note = "港股行情采用腾讯证券收盘和不复权月线，未取得复权序列，不提供历史全收益。"
    case.target.source_notes.update(price_provider="tencent_hk_close", price=note)
    case = replace(case)
    receipt = next(c for c in _bundle_json(case)["caveats"] if c["code"] == "HK_CLOSE")
    assert receipt["user_text"] == note and receipt["as_of"] == case.target.current_price_date.isoformat()
    report = render_report(case)
    assert note in report and "Yahoo Finance chart" not in report
