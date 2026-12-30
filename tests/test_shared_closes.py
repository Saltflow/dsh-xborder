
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
