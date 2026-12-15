"""Dated NAV reconstruction, never an as-traded backtest."""
from datetime import date
from decimal import Decimal as D

import pytest

from xborder.cache import Cache, CachedResponse, DataUnavailable
from xborder.cli import _bundle_json
from xborder.config import Settings
from xborder.fund_coverage import coverage_text, etf_coverage
from xborder.models import CompanyHistory
from xborder.providers import gold_etf as gold
from xborder.report import render_report


@pytest.fixture
def archive(monkeypatch, tmp_path):
    cache = Cache(tmp_path)
    day = "2026-06-30"
    target = CompanyHistory(company=gold.company(), years=[], market={}, current_price=8.397,
                            current_price_date=date.fromisoformat(day), current_price_fin=8.397, fx_current=1)

    def get(url, **kwargs):
        value = {
            gold.SSE: dict(code="518660", kline=[[20260630, 8.397]]),
            gold.NAV: dict(Data=dict(LSJZList=[
                dict(FSRQ=day, DWJZ="8.3947", NAVTYPE="1"),
                dict(FSRQ="2026-06-29", DWJZ="8.40", NAVTYPE="1")])),
            gold.TRACK: f"<tr><td>{gold.NAME}</td><td>518660</td><td>Au99.99 合约收盘价</td></tr>",
            gold.SGE: ("<tr><td>日期</td><td>合约</td><td>开盘价</td><td>最高价</td><td>最低价</td><td>收盘价</td></tr>"
                       f"<tr><td>{day}</td><td>Au99.99</td><td>883</td><td>887.99</td>"
                       "<td>860.02</td><td>879.03</td></tr>"),
        }[url]
        return CachedResponse(url, "2026-12-13", 200, value, False, "7"*64)

    monkeypatch.setattr(cache, "get_text", get)
    monkeypatch.setattr(cache, "get_json", get)
    return gold.build(target, cache, Settings())


def test_half_year_reconciliation(archive):
    raw = _bundle_json(archive)
    assert raw["valuation_status"] == raw["quality"]["valuation_status"] == "not_valued"
    assert gold.NAV_ONLY in render_report(archive)
    assert raw["quality"] == etf_coverage(archive)
    assert raw["quality"]["grade"] == "B" and raw["valuation_basis"] == "commodity_nav"
    values = raw["etf_metrics"]["scenarios"]
    assert not raw["valuations"] and not raw["workbench"]
    base = 7805857300.21 / 929852668
    delta = .05 * 7753580808.30 / 929852668
    for k, amount in zip(("low", "base", "high"), (base-delta, base, base+delta)):
        assert values[k]["nav_cny"] == pytest.approx(amount)
        assert values[k]["premium"] == pytest.approx(8.397 / amount - 1)
    report = render_report(archive)
    assert coverage_text(raw["quality"]) in report and "8.3947" in report and "买入价" not in report


@pytest.mark.parametrize("field", ["shares", "grams", "cash", "liabilities", "custody_rate", "management_due",
                                   "fees_in_liabilities", "sha256", "gold_value", "balance_date", "unit"])
def test_missing_or_unverifiable_portfolio_clears_old_prices(archive, field):
    del archive.quality["evidence"]["inputs"]["portfolio"][field]
    raw = _bundle_json(archive)
    assert raw["quality"]["grade"] == "C" and not raw["quality"]["selected_route"]
    assert raw["valuation_basis"] == "unavailable" and "scenarios" not in raw["etf_metrics"]
    assert not raw["charts"]["valuation"]["available"] and not raw["valuations"]
    assert "未出独立 NAV 区间" in render_report(archive)


@pytest.mark.parametrize("price,expected", [(9, "-0.1"), (10, "0"), (11, "0.1")])
def test_premium_sign(price, expected):
    assert gold.premium(D(price), D(10)) == float(expected)


@pytest.mark.parametrize("bad", ["gold", "date", "source", "price", "unit", "shares", "cost", "negative"])
def test_conflicts_stop_valuation(archive, bad):
    inputs = archive.quality["evidence"]["inputs"]
    a = inputs["portfolio"]
    if bad == "gold":
        del inputs["gold"]["close"]
    elif bad == "date":
        inputs["gold"]["date"] = "2026-06-29"
    elif bad == "source":
        inputs["nav_source"] = inputs["quote_source"]
    elif bad == "price":
        inputs["nav_history"][inputs["date"]] = str(inputs["price"])
    elif bad == "unit":
        a["unit"] = "kg"
    elif bad == "shares":
        a["shares"] += 1
    elif bad == "cost":
        a["fees_in_liabilities"] = False
    else:
        a["liabilities"] += a["assets"]
        a["other_due"] += a["assets"]
    raw = _bundle_json(archive)
    assert raw["quality"]["grade"] == "C" and raw["quality"]["missing"]
    assert "scenarios" not in raw["etf_metrics"] and not raw["workbench"]


def test_comparison_does_not_create_a_model(archive):
    inputs = archive.quality["evidence"]["inputs"]
    inputs["portfolio"] = None
    archive.target.current_price = archive.target.current_price_fin = inputs["price"] = 8.3947
    raw = _bundle_json(archive)
    assert raw["quality"]["grade"] == "C"
    assert raw["quality"]["evidence"]["comparison"]["premium"] == 0
    assert raw["valuation_basis"] == "unavailable" and not raw["valuations"]


def test_missing_nav_is_not_zero():
    with pytest.raises(DataUnavailable):
        gold.premium(D(1), D(0))


def test_monitored_data_and_valuation_denominators():
    import json
    from pathlib import Path

    path = Path(__file__).parents[1]/"docs/monitored-coverage-20261213.json"
    doc = json.loads(path.read_bytes())
    items = {item["symbol"]: item["current"] for item in doc["items"]}
    covered = {k for k,x in items.items() if x["grade"] in ("A", "B")}
    refs = {k for k,x in items.items() if x.get("reference") and x["grade"] == "B"}
    skipped = {k for k,x in items.items() if x.get("valuation_status") == "not_valued"}
    eligible = set(items) - skipped
    assert skipped == {"518660"} and skipped <= refs
    assert len(doc["items"]) == len(items) == len(covered) == 26
    assert len(eligible) == 25 and len(refs) == doc["counts"]["reference_b"] == 6
    stats = doc["coverage_summary"]
    assert stats["data_coverage"] == {"covered":len(covered), "total":len(items)}
    assert stats["reference_b"] == len(refs) and set(stats["not_valued"]) == skipped
    assert stats["valuation_coverage"] == dict(total=len(eligible), covered=len(eligible & covered),
        failed=len(eligible-covered), reference=len(eligible & refs), non_reference=len(eligible-refs))
    md = path.with_suffix(".md").read_text(encoding="utf8")
    assert "资料覆盖 26/26" in md and "估值覆盖 25/25" in md and gold.NAV_ONLY in md
