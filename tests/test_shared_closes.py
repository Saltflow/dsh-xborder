
"""Synthetic single-class HKEX forms and cross-market close contracts."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from xborder.ah_quotes import sgx_receipt
from xborder.cache import DataUnavailable
from xborder.providers.hk_close import ordinary_confirmation
from xborder.providers.sg_close import supplied
from xborder.share_documents import ShareEvidenceError


def form(movement=False):
    head = "Share Capital Movement" if movement else "Monthly Confirmation on Movements in Securities"
    body = ("Number of issued shares (excluding treasury shares) as of today 99 Share(s) "
            "Number of treasury shares as of today 0 Share(s) Total number of issued shares as of today 99 Share(s) "
            "06 November 2026 Opening balance Closing balance as at 31 October 2026 100 0 100 Closing balance 97 0 97 "
            "30 November 2026 Opening balance Closing balance as at 06 November 2026 97 0 97") if movement else "Opening balance 100 0 100"
    return (head + " Example Ltd Stock code: 00123 and 80123 Submission date: 04 December 2026 "
            "Monthly balance of November 2026 Class of shares Ordinary shares Type of shares Not applicable "
            "Stock code (if listed) 00123 Listed on the exchange Yes A. Authorised Closing balance 1000 0 1000 "
            "B. Issued shares and / or treasury shares Number of issued shares (excluding treasury shares) "
            "Number of treasury shares Total number of issued shares " + body + " Closing balance 99 0 99")


def test_reconcile_multiple_in_month_movements_by_effective_date():
    monthly = ordinary_confirmation([form()], "00123")
    change = ordinary_confirmation([form(True)], "00123", True)
    assert change["start"] == "2026-10-31"
    assert change["net"] == monthly["net"] == 99
    assert change["observed_at"] == monthly["observed_at"] == "2026-11-30"
    assert change["submitted_at"] == "2026-12-04"
    for bad in ("97 0 97", "06 November 2026", "80123", "as of today 99", "99 0 99"):
        with pytest.raises((ShareEvidenceError, ValueError)):
            ordinary_confirmation([form(True).replace(bad, "999", 1)], "00123", True)


def test_shared_sgx_rejects_other_listing_and_changed_price(monkeypatch):
    t = datetime(2025, 12, 23, 17, 16, tzinfo=timezone(timedelta(hours=8))).isoformat()
    row = dict(stock_code="G3B.SI", name="Amova STI ETF S$D", currency="SGD", date=t[:10],
               quote_time=t, open=2, close=3, high=4, low=1, source="sgx_public_delayed")
    proof = sgx_receipt("G3B.SI", row, t, t)
    monkeypatch.setenv("XBORDER_SGX_CLOSE", json.dumps(proof))
    assert supplied("G3B.SI") == proof
    with pytest.raises(DataUnavailable):
        supplied("C38U.SI")
    row["close"] = 2.9
    monkeypatch.setenv("XBORDER_SGX_CLOSE", json.dumps(proof))
    with pytest.raises(DataUnavailable):
        supplied("G3B.SI")


def test_single_class_treasury_and_buyback_totals():
    s = form(True).replace("as of today 0 ", "as of today 1 ").replace(
        "Total number of issued shares as of today 99", "Total number of issued shares as of today 100")
    s = s.replace("Closing balance 97 0 97 30 November 2026 Opening balance Closing balance as at 06 November 2026 97 0 97 Closing balance 99 0 99",
                  "Repurchase of shares (shares held as treasury shares) -1 +1 0 New Closing balance 99 1 100")
    assert ordinary_confirmation([s], "00123", True)["net"] == 99
    for fault in ("-1 +1", "99 1 100", "as of today 99"):
        with pytest.raises(ShareEvidenceError):
            ordinary_confirmation([s.replace(fault, "999")], "00123", True)


def test_reminders_are_not_share_changes():
    from xborder.share_source import conversion_reminder
    assert conversion_reminder("關於即將停止轉股暨贖回前最後一個交易日的重要提示性公告")
    assert conversion_reminder("关于即将停止转股的提示性公告")
    assert not conversion_reminder("关于转股导致股本变动的公告")
    assert not conversion_reminder("转股结果暨即将停止转股的提示性公告")


def test_transport_only_disables_comparison():
    from xborder.providers.ah_market import QuoteUnavailable
    from xborder.funding import fund_cash
    e = QuoteUnavailable("0123.HK", "2026-12-23", "fixture")
    assert not e.conditional()
    e.trace["attempts"] = [dict(failure_kind="http_refused")]
    assert e.conditional()
    e.trace["attempts"].append(dict(failure_kind="data_quality"))
    assert not e.conditional()
    assert fund_cash(-1, 2, None)["new_shares"] == 0
    with pytest.raises(ValueError, match="发行价格"):
        fund_cash(-3, 2, None)



def test_cni_verification_retries_only_interrupted_reads(monkeypatch):
    from datetime import date
    from types import SimpleNamespace
    from unittest.mock import Mock
    import pypdf
    import requests
    from xborder.providers.etf import verify_cni
    stamp = date.today().isoformat()
    rows = {"基金代码": "159021", "目标指数代码": "399373",
            "最新公告日期": stamp, "基金管理公司名称": "华夏基金管理有限公司"}
    pcf = Mock(content=b"pcf", url="https://fund.chinaamc.com/front/front/out/etf/tradeList")
    pcf.json.side_effect = lambda: dict(status=1, data=dict(baseInfoContent=[
        dict(label=k, value=v) for k, v in rows.items()]))
    page = Mock()
    page.extract_text.return_value = "指数名称：国证大盘价值指数 指数简称：大盘价值 指数代码：399373"
    monkeypatch.setattr(pypdf, "PdfReader", lambda _: SimpleNamespace(pages=[page]))
    session = Mock()
    session.post.side_effect = [requests.Timeout(), pcf, pcf, pcf, pcf]
    session.get.return_value = Mock(content=b"pdf", url="https://www.cnindex.com.cn/docs/gz_399373.pdf")
    def read():
        return verify_cni("159021", "", "国证大盘价值指数", session)
    assert read()["published"] == stamp and session.post.call_count == 2
    page.extract_text.return_value = "指数名称：另一指数 指数简称：不同 指数代码：399373"
    assert "error" in read()
    rows["基金代码"] = "159022"
    assert "error" in read()
    rows.update(基金代码="159021", 最新公告日期="9999-12-31")
    assert "error" in read()
    assert session.post.call_count == 5 and session.get.call_count == 2


def test_qdii_each_market_must_have_closed():
    from datetime import date
    from xborder.providers.etf_series import match_closes

    day = date(2026, 12, 30)
    e = dict(symbol="159655.SZ", observed="2026-12-29", captured_at="2026-12-30T15:05:00+08:00")
    assert match_closes(e, day)
    assert not match_closes(dict(e, observed="2026-12-28"), day)
    assert not match_closes(dict(e, captured_at="2026-12-30T13:00:00+08:00"), day)
    assert not match_closes(dict(e, symbol="510300.SS"), day)


def test_pair_etf_as_of_close_only():
    from datetime import date
    from types import SimpleNamespace
    from xborder.providers.etf import paired_close

    m = dict(as_of="2026-12-29", yield_date="2026-12-29")
    rows = [["2026-12-29", "", "2"], ["2026-12-30", "", "3"]]
    r = SimpleNamespace(refresh_failed=False, stale=False, sha256="a"*64,
                        payload={"code": 0, "data": {"sz159021": {"day": rows}}})
    t = SimpleNamespace(current_price_date=date(2026, 12, 30), current_price=3,
                        company=SimpleNamespace(key="159021.SZ"))
    cache = SimpleNamespace(get_json=lambda *args, **kwargs: r)
    assert paired_close(cache, t, m) == 2
    assert m["paired_close"]["day"] == m["as_of"] and t.current_price == 3
    for invalid in (dict(m, yield_date="2026-12-30"), dict(as_of="2026-12-28", yield_date="2026-12-28")):
        with pytest.raises(DataUnavailable):
            paired_close(cache, t, invalid)
    r.stale = True
    with pytest.raises(DataUnavailable):
        paired_close(cache, t, m)
    r.stale = False
    t.current_price = 4
    with pytest.raises(DataUnavailable):
        paired_close(cache, t, m)


def test_list_timestamp_does_not_redate_a_constituent():
    from xborder.providers.etf import yield_matches

    day, updated = "2026-12-29", "2026-12-30"
    row = dict(yield_date=updated, history_pe=13.1812, history_pb=1.3558, list_pe="13.18", list_pb="1.35")
    assert yield_matches(row, day, updated)
    for bad in (dict(list_pe="13.19"), dict(list_pb="1.36"), dict(list_pb=None),
                dict(yield_date="2026-12-31"), dict(history_pe=float("nan"))):
        assert not yield_matches(dict(row, **bad), day, updated)
