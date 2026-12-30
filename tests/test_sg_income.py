"""SGX data must stand on its own when Yahoo is inaccessible."""
import json
from datetime import date
from types import SimpleNamespace

import pytest
from xborder import etf_reference as ref
from xborder.ah_quotes import sgx_receipt
from xborder.cache import DataUnavailable
from xborder.providers import overseas_etf as foreign
from xborder.providers import sg_income as sg

from tests.test_etf_reference import DAY, sample


def events():
    rows = []
    for ex, payment in foreign.PAYMENTS.items():
        url = payment["source"]
        rows.append(dict(isin="SG1X52941694", url=url, date=ex, type="Dividend", title="Mandatory",
                         receipt=dict(source=url, ex_date=ex, amount=payment["amount"], sha256="c"*64)))
    return dict(symbol=ref.SG, retrieved=DAY+"T18:00:00+08:00", start="2025-11-01", end=DAY, rows=rows)


def test_sgx_notices_and_amova_fail_closed():
    day = date.fromisoformat(DAY)
    for change in ("split", "duplicate", "wrong_counter", "missing"):
        notice = events()
        rows = notice["rows"]
        if change == "split":
            rows[0]["title"] = "Unit split"
        if change == "duplicate":
            rows.append(rows[0])
        if change == "wrong_counter":
            rows[0]["isin"] = "other"
        if change == "missing":
            rows.pop()
        with pytest.raises(DataUnavailable):
            sg.verify_actions(notice, day, foreign.PAYMENTS)
    with pytest.raises(DataUnavailable):
        sg.manager_sheet(SimpleNamespace(offline=False), "https://other.invalid/report.xlsx")


def test_sgx_income_uses_both_observations_and_only_paid_rows(monkeypatch):
    b = sample(monkeypatch, True)
    e = b.quality["evidence"]["series"]
    stamp = DAY+"T17:16:00+08:00"
    row = dict(stock_code=ref.SG, name="Amova STI ETF S$D", currency="SGD", date=DAY, quote_time=stamp,
               open=5, close=b.target.current_price, high=5, low=4, source="sgx_public_delayed")
    monkeypatch.setenv("XBORDER_SGX_CLOSE", json.dumps(sgx_receipt(ref.SG, row, stamp, stamp)))

    def denied(*args, **kwargs):
        raise DataUnavailable("403")

    e["quote"] = foreign.quote(ref.SG, SimpleNamespace(offline=False, get_json=denied))[2]
    e["history_url"] = sg.SINA
    idx = e["index_quote"]
    idx.update(url=sg.SINA, source=sg.SINA, close_time=stamp, retrieved=stamp, first_day="2023-01-06",
               observations={DAY: e["close"], foreign.STI_YIELD["observed"]: e["yield_close"]})
    for key in ("year_ends", "close_days"):
        e[key] = {y: v for y, v in e[key].items() if int(y) >= 2023}
    notices = events()
    notices["rows"].append(dict(isin="SG1X52941694", url="future", date=DAY, type="Dividend", title="Mandatory",
                                receipt=dict(source="future", ex_date="2027-01-04", amount=.1314, sha256="c"*64)))
    e["manager"].update(actions=notices, distribution_sheet=dict(source=sg.SHEET, retrieved=stamp, sha256="b"*64,
                                                               payments=e["distributions"].copy()))
    b.quality = dict(reference=True, evidence={"series": e})
    checked = ref.checked(b)
    assert not checked.model_failure and checked.quality["evidence"]["calculation"]["ttm_sgd"] == .1899
    assert "新浪 STI" in ref.report(checked) and "缺七年完整历史" in checked.quality["limitations"][0]
    checked.quality["evidence"]["series"]["index_quote"]["observations"][DAY] += .5
    assert ref.checked(checked).model_failure


def test_repeated_distribution_table_headers():
    from io import BytesIO

    from openpyxl import Workbook

    workbook = Workbook()
    header = ["Currency", "Payment frequency", "Book Closure Date", "Ex-date", "Payment Date", "Distribution per unit"]
    for name in ("Other fund", "Amova Singapore STI ETF - SGD Class (ISIN : SG1X52941694)"):
        workbook.active.append(header)
        workbook.active.append([name])
        workbook.active.append(["SGD", "Semi annually", None, date(2026, 1, 2), None, .0932])
    stream = BytesIO()
    workbook.save(stream)
    assert sg.amounts(stream.getvalue()) == {"2026-01-02": .0932}


def test_distributions_roll_on_ex_date_only():
    notices = events()
    notices.update(end="2027-01-04", retrieved="2027-01-04T18:00:00+08:00")
    url = "https://links.sgx.com/1.0.0/corporate-announcements/NEXT/"
    notices["rows"].append(dict(isin="SG1X52941694", url=url, date="2026-11-30", type="Dividend", title="Mandatory",
                                 receipt=dict(source=url, ex_date="2027-01-04", amount=.1314, sha256="c"*64)))
    amounts = {r["receipt"]["ex_date"]: r["receipt"]["amount"] for r in notices["rows"]}
    assert sg.trailing(amounts, date(2026, 12, 30)) == {"2026-01-02": .0932, "2026-07-01": .0967}
    assert sg.trailing(amounts, date(2027, 1, 4)) == {"2026-07-01": .0967, "2027-01-04": .1314}
