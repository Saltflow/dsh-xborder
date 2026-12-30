"""Holdings route, independent of any shortened index window."""
from datetime import date, datetime

import pytest
from xborder import etf_lookthrough as model
from xborder.cli import _bundle_json
from xborder.config import Settings
from xborder.fund_coverage import coverage_text, etf_coverage
from xborder.models import CompanyHistory
from xborder.providers import etf_holdings as feed
from xborder.report import render_report


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 13, 15, tzinfo=feed.ZONE).astimezone(tz)


def source(url, **params):
    return dict(url=url, retrieved="2026-12-13T04:00:00+00:00", params=params,
                refresh_failed=False, stale=False, sha256="c"*64)


def sample(monkeypatch, key="520650.SS"):
    monkeypatch.setattr(model, "datetime", Clock)
    book = feed.register(key)
    e = dict(checked=feed.REVIEW, errors=[], book=book, components=[], management=.0015, custody=.0005,
             reports=source(feed.NOTICES, fundCode=key[:6]), notice=book["notice"],
             fees=source(feed.FUND_F10_URL.format(code=key[:6])))
    hk = book["currency"] == "HKD"
    for i, (code, name, n, value, _) in enumerate(book["positions"]):
        sec, symbol, exchange = feed.issuer(code)
        period = "/Q1" if code == "09988" else "/Q6"
        kinds = [period, "/FY", period] if hk else ["中报", "年报", "中报"]
        eps = [1, 2 if i else -1, 1]
        dates = feed.periods(code)
        statements = [dict(security=sec, name=name, end=d, published=d, diluted_eps=v, currency="CNY", type=k)
                      for d, v, k in zip(dates, eps, kinds)]
        params = dict(reportName=feed.statement_table(code),
                      filter=f'(SECURITY_CODE="{code}")' if hk else f'(SECUCODE="{sec}")')
        events = [[f"2026-06-0{j+1}", .1] for j in range(feed.COUNTS[key][i])]
        e["components"].append(dict(code=code, symbol=symbol, exchange=exchange, date=feed.AS_OF,
            currency=book["currency"], close=round(value/n/(.85842 if hk else 1), 3),
            periods=statements, sessions=245 if hk else 241, splits=[], dividends=events,
            market=source(feed.CHART+symbol, range="2y", interval="1d", events="div,splits"),
            financial=source(feed.EM_BASE, **params)))
    target = CompanyHistory(company=feed.company(key), years=[], market={}, current_price=.47,
                            current_price_fin=.47, fx_current=1, current_price_date=date(2026, 12, 11))
    monkeypatch.setattr(model, "observe", lambda cache, code: e)
    return model.build(target, type("Cache", (), {"manifest": lambda self: []})(), Settings())


def test_lookthrough_preserves_losses_and_uncovered_weight(monkeypatch):
    b = sample(monkeypatch)
    raw = _bundle_json(b)
    assert raw["quality"] == etf_coverage(b) and raw["quality"]["grade"] == "B"
    assert raw["valuation_basis"] == "etf_holdings" and not raw["valuations"]
    ev = raw["quality"]["evidence"]
    calc = ev["calculation"]
    assert calc["coverage"] == pytest.approx(1085354948.30/1311157718.77)
    assert calc["residual_contribution"] == 0 and calc["residual"] > .17
    entries = ev["inputs"]["book"]["positions"]
    earn = (sum(row[2]*2 for row in entries)-3*1967400)/2344755000
    assert calc["earnings_cny"] == pytest.approx(earn)
    md = render_report(b)
    assert coverage_text(raw["quality"]) in md and "未使用七年指数模型" in md and "85.842" in md
    for k, r in zip(("low", "base", "high"), (.09, .07, .05)):
        expected = (earn-.5592*.002)/r
        assert calc["scenarios"][k]["value_cny"] == pytest.approx(expected)
        assert f"{expected:.6f}" in md
    b.target.current_price = b.target.current_price_fin = 10
    assert _bundle_json(b)["etf_metrics"] == raw["etf_metrics"]


def test_complete_ten_below_floor_never_qualify(monkeypatch):
    b = sample(monkeypatch, "588510.SS")
    assert b.quality["grade"] == "C" and "低于 70%" in b.quality["reason"]
    assert "63.3629%" in render_report(b) and not b.valuations


@pytest.mark.parametrize("path,value", [
    ("book.residual_pct", 0), ("book.positions.1.4", 13), ("book.positions.0.2", -1),
    ("book.shares", 1), ("book.as_of", "2026-06-30"), ("book.history.years", 7),
    ("book.fx.cny_per_100", 85), ("book.fx.date", "2026-12-11"), ("book.fx.currency", "USD"),
    ("components", []), ("components.0.date", "2026-09-29"), ("components.1.close", 999),
    ("components.0.currency", "CNY"), ("components.1.symbol", "9988.HK"),
    ("components.0.periods.1.diluted_eps", None), ("components.0.periods.1.currency", "HKD"),
    ("components.0.periods.2.end", "2024-06-30"), ("components.0.periods.0.published", "2026-12-01"),
    ("components.1.splits", ["2026-04-01"]), ("components.0.dividends", []),
    ("components.3.dividends", None), ("components.0.market.stale", True),
    ("components.0.financial.refresh_failed", True), ("notice", "new-report"),
    ("custody", None), ("errors", ["来源失败"]),
])
def test_bad_evidence_clears_previous_prices(monkeypatch, path, value):
    b = sample(monkeypatch)
    assert b.quality["grade"] == "B"
    item = b.quality["evidence"]["inputs"]
    *parents, field = path.split(".")
    for key in parents:
        item = item[int(key) if key.isdigit() else key]
    if value is None:
        del item[field]
    else:
        item[int(field) if field.isdigit() else field] = value
    b.valuations = {"base": object()}
    b.workbench = {"old_price": 900}
    raw = _bundle_json(b)
    q = raw["quality"]
    assert q["grade"] == "C" and q["missing"] and not q["selected_route"]
    assert raw["valuation_basis"] == "unavailable" and not raw["workbench"] and not raw["valuations"]
    assert not raw["charts"]["valuation"]["available"] and "scenarios" not in raw["etf_metrics"]
    assert "scenarios" not in q["evidence"]["calculation"]
    md = render_report(b)
    assert coverage_text(q) in md and "未出三档" in md and "要求收益率 |" not in md


def revised(monkeypatch, key):
    b = sample(monkeypatch, key)
    rows = b.quality["evidence"]["inputs"]["components"]
    for r in rows:
        code = r["code"]
        if code in model.ACTIONS:
            a = model.ACTIONS[code]
            r["split_events"] = a["prior"] + [[a["ex"], a["factor"]]]
            r["splits"] = [d for d, _ in r["split_events"]]
            for x, eps in zip(r["periods"], [a["current"], a["fy"], a["restated"]]):
                x["diluted_eps"] = eps
            r["periods"][0]["published"] = "2026-08-28"
        if code in ("00384", "00152", "00288", "03877"):
            for x in r["periods"]:
                x["currency"] = "USD" if code == "00288" else "HKD"
    return model.checked(b)


@pytest.mark.parametrize("key,weight", [("520550.SS", .264835), ("588510.SS", .633629)])
def test_no_price_even_if_every_top_ten_row_verified(monkeypatch, key, weight):
    b = revised(monkeypatch, key)
    b.etf_metrics = dict(index_code="000015", scenarios={"base": 98765})
    b.workbench = b.valuations = {"base": 98765}
    raw, md = _bundle_json(b), render_report(b)
    q = raw["quality"]
    calc = q["evidence"]["calculation"]
    assert q == etf_coverage(b) and q["grade"] == "C" and len(q["missing"]) == 1
    assert len(calc["verified"]) == 10 and calc["verified_weight"] == pytest.approx(weight, abs=1e-6)
    assert calc["residual_contribution"] == 0 and calc["coverage"] + calc["residual"] == pytest.approx(1)
    assert not raw["workbench"] and not raw["valuations"] and not raw["charts"]["valuation"]["available"]
    assert "scenarios" not in calc and "scenarios" not in raw["etf_metrics"]
    assert coverage_text(q) in md and "98765" not in md and "未出三档" in md
    if key == "520550.SS":
        assert "HSHYLV" in md and "已排除上证红利 000015" in md and "673.51" in md
        assert calc["verified"][1]["eps_cny"] == pytest.approx(2*.85842)
        assert calc["verified"][4]["eps_cny"] == pytest.approx(2*6.7351)
    else:
        for i, annual, factor, current, prior in [(2, 4.88, 1.49, 3.65, 1.67),
                                                 (3, 9.57, 1.4, 5.39, 2.83), (5, 3.38, 1.4, 3.8, .9)]:
            v = calc["verified"][i]
            assert v["eps_cny"] == pytest.approx(annual/factor + current - prior)
            assert v["transfer"]["url"] in md and "同期已追溯" in md


@pytest.mark.parametrize("path,bad", [
    ("split_events", None), ("split_events.0.1", 1.4), ("splits", []), ("splits.0", "2026-05-09"),
    ("periods.1.diluted_eps", 4.88/1.49), ("periods.2.diluted_eps", 1.67/1.49),
    ("periods.1.published", "2026-05-08"),
])
def test_transfer_needs_both_event_and_statement_basis(monkeypatch, path, bad):
    b = revised(monkeypatch, "588510.SS")
    obj = b.quality["evidence"]["inputs"]["components"][2]
    *parents, field = path.split(".")
    for k in parents:
        obj = obj[int(k) if k.isdigit() else k]
    obj[int(field) if field.isdigit() else field] = bad
    q = _bundle_json(b)["quality"]
    assert "688256" in q["reason"] and q["grade"] == "C"
    assert len(q["evidence"]["calculation"]["verified"]) == 9 and coverage_text(q) in render_report(b)


@pytest.mark.parametrize("field,bad", [("cny_per_100", 85.842), ("date", "2026-06-30"), ("currency", "HKD")])
def test_hshylv_conflicting_fx_cannot_use_prior_book(monkeypatch, field, bad):
    b = revised(monkeypatch, "520550.SS")
    b.quality["evidence"]["inputs"]["book"]["usd_fx"][field] = bad
    q = _bundle_json(b)["quality"]
    assert q["grade"] == "C" and "汇率" in q["reason"] and not q["evidence"]["calculation"]


def test_china_gas_missing_june_never_uses_september(monkeypatch):
    b = revised(monkeypatch, "520550.SS")
    r = b.quality["evidence"]["inputs"]["components"][0]
    r.update(periods=[], period_error="2026-06-30 财报缺失", available_periods=[["2026-09-30", "2026-11-27"]])
    q = _bundle_json(b)["quality"]
    assert "00384 2026-06-30" in q["reason"] and "23.5117%" in render_report(b)
    assert q["grade"] == "C" and coverage_text(q) in render_report(b)


def partial(monkeypatch, key):
    b = revised(monkeypatch, key)
    e = b.quality["evidence"]["inputs"]
    if key == "520550.SS":
        e["components"][0].update(periods=[], period_error="2026-06-30 财报缺失",
            available_periods=[["2026-09-30", "2026-11-27"], ["2026-03-31", "2026-07-27"],
                               ["2025-09-30", "2026-11-27"], ["2025-03-31", "2026-07-27"]])
    monkeypatch.setattr(model, "observe", lambda cache, code: e)
    return model.build(b.target, type("Cache", (), {"manifest": lambda self: []})(), Settings(), reference=True)


@pytest.mark.parametrize("key,weight,verified", [("520550.SS", .264835, .235117), ("588510.SS", .633629, .633629)])
def test_partial_earnings_reference(monkeypatch, key, weight, verified):
    import json

    from xborder import __version__
    from xborder.export import ExportError, project_envelope

    b = partial(monkeypatch, key)
    b.valuations = b.workbench = {"base": 98765}
    raw, md = _bundle_json(b), render_report(b)
    q = raw["quality"]
    assert q == etf_coverage(b) and q["grade"] == "B" and q["reference"] is True
    assert raw["valuation_basis"] == q["reference_basis"] == q["selected_route"] == "partial_holdings"
    assert q["as_of"] == "2026-09-30" and q["sources"]["portfolio"]["url"] in md
    assert q["coverage"] == pytest.approx(weight, abs=1e-6) and q["coverage"] < .7
    assert q["verified_weight"] == pytest.approx(verified, abs=1e-6)
    assert all(s in md for s in [coverage_text(q), q["residual_treatment"], "reference=true", "参考估值",
                                 "非完整内在价值", *q["limitations"], *q["reject_if"]])
    assert "98765" not in md and not raw["valuations"] and not raw["workbench"]
    assert "index_code" not in raw["etf_metrics"]
    calc = q["evidence"]["calculation"]
    book = q["evidence"]["inputs"]["book"]
    assert calc["zero_weight"] == pytest.approx(1-verified, abs=1e-6)
    assert calc["residual_contribution"] == 0
    if key == "520550.SS":
        assert calc["excluded"][0]["code"] == "00384" and calc["excluded"][0]["contribution"] == 0
        assert "中国燃气缺六月同期盈利" in md and "2.9718%" in md and len(calc["verified"]) == 9
    else:
        assert len(calc["verified"]) == 10 and calc["verified"][0]["contribution"] < 0
    shares = {r[0]: r[2] for r in book["positions"]}
    net = sum(shares[x["code"]]*x["eps_cny"] for x in calc["verified"])/book["shares"] - book["nav"]*.002
    metrics = raw["etf_metrics"]
    assert metrics["reference"] and metrics["zone"] == "unknown" and metrics["reference_note"] in md
    assert "参考门槛，不是买卖建议" in md and f"未计价权重 {1-verified:.4%}" in md
    assert not {"distance", "target_price", "buy_price", "sell_price"} & metrics.keys()
    for name, label, role, title, rate in [("low", "低", "sensitivity", "敏感性", .09),
                                          ("base", "中", "buy", "买入", .07),
                                          ("high", "高", "sell", "卖出", .05)]:
        row = metrics["scenarios"][name]
        assert row == calc["scenarios"][name]
        assert (row["role"], row["label"], row["rate"]) == (role, label, rate)
        assert row["coverage"] == q["verified_weight"] and row["unpriced_weight"] == 1-row["coverage"]
        assert row["residual_treatment"] == q["residual_treatment"]
        assert row["value_cny"] == metrics[role+"_price_reference"] == pytest.approx(net/rate)
        assert f"{label}档 · 参考{title}门槛 | {rate:.2%} | {net/rate:.6f}" in md
    with pytest.raises(ExportError, match="ETF 估值口径无效"):
        project_envelope(raw, raw_bytes=json.dumps(raw).encode(), markdown=md.encode(), raw_path="bundle.json",
                         markdown_path="report.md", producer_version=__version__)


@pytest.mark.parametrize("key", ["520550.SS", "588510.SS"])
@pytest.mark.parametrize("path,value", [
    ("metrics.index_code", "000015"), ("metrics.reference", None), ("verified_weight", .99),
    ("reference", None), ("sources", None), ("as_of", "2026-06-30"), ("coverage", 1),
    ("inputs.book.residual_pct", 0), ("inputs.book.positions.1.4", 97), ("inputs.book.sha256", None),
    ("inputs.components.1.financial", None), ("inputs.components.0.market.stale", True),
    ("inputs.components.1.date", "2026-12-11"), ("inputs.components.1.periods.0.diluted_eps", None),
    ("inputs.components.0.available_periods", None), ("inputs.fees.retrieved", None),
])
def test_partial_invalidations(monkeypatch, key, path, value):
    b = partial(monkeypatch, key)
    assert b.quality["grade"] == "B"
    if key == "588510.SS" and path.endswith("available_periods"):
        path = "inputs.components.2.split_events"
    obj = {"metrics": b.etf_metrics} if path.startswith("metrics.") else (
        b.quality["evidence"] if path.startswith("inputs.") else b.quality)
    *parents, k = path.split(".")
    for p in parents:
        obj = obj[int(p) if p.isdigit() else p]
    if value is None:
        del obj[k]
    else:
        obj[int(k) if k.isdigit() else k] = value
    raw, md = _bundle_json(b), render_report(b)
    q = raw["quality"]
    assert q["grade"] == "C" and q["missing"] and "scenarios" not in q["evidence"]["calculation"]
    assert raw["valuation_basis"] == "unavailable" and "scenarios" not in raw["etf_metrics"]
    assert set(raw["etf_metrics"]) == {"error"} and "参考买入门槛" not in md
    assert "未出三档" in md and coverage_text(q) in md and not raw["charts"]["valuation"]["available"]
    assert model.checked(model.checked(b)).quality["grade"] == "C"


@pytest.mark.parametrize("code", ["520550", "588510.SS"])
def test_quote_failure_replaces_old_thresholds(monkeypatch, tmp_path, code):
    import json

    from xborder import cli

    def unavailable(*args):
        raise model.DataUnavailable("报价来源失败")

    monkeypatch.setattr(feed, "history", unavailable)
    md, raw = tmp_path / "report.md", tmp_path / "bundle.json"
    for path in (md, raw):
        path.write_text("98765")
    assert cli.main(["report", code, "--offline", "--json", str(raw), "--out", str(md)]) == 1
    data = json.loads(raw.read_bytes())
    assert data["quality"]["grade"] == "C" and not data["etf_metrics"] and not data["valuations"]
    assert data["message"] in md.read_text(encoding="utf-8") and "报价来源失败" in data["message"]
    assert all(b"98765" not in p.read_bytes() for p in (md, raw))


def test_component_events_original_prices_and_dual_currency():
    row = {"code": "00390"}
    bar = ["2026-09-30", "4", "3.22", dict(cqr="2026-09-30", FHcontent="中期息0.06374人民币;相当于0.07366港元;")]
    payload = {"code": 0, "data": {"hk00390": {"day": [bar]}}}
    feed.tencent_events(None, row, payload)
    assert row["close"] == 3.22 and row["dividends"] == [["2026-09-30", .07366]]
    bar[-1]["FHcontent"] = "中期息0.06374人民币"
    with pytest.raises(feed.DataUnavailable):
        feed.tencent_events(None, row, payload)
    with pytest.raises(TypeError):
        feed.tencent_events(None, {"code": "00391"}, payload)


def test_halt_requires_complete_exchange_days_and_matching_instrument(monkeypatch):
    days = ["2026-02-06", "2026-02-09", feed.AS_OF]
    monkeypatch.setattr(feed, "mainland_days", lambda: set(days))
    def fetch(cache, row, tag, url, params, ref):
        row[tag] = source(url, **params)
        return {"result": {"data": [dict(SECURITY_CODE="300442", SECUCODE="300442.SZ",
                SUSPEND_START_TIME=days[0]+" 09:30:00", SUSPEND_END_TIME=days[1]+" 15:00:00")]}}
    monkeypatch.setattr(feed, "source", fetch)
    row = dict(code="300442")
    bar = [feed.AS_OF, 1, 2, dict(cqr=feed.AS_OF, FHcontent="10派3元转4股")]
    feed.tencent_events(None, row, dict(code=0, data={"sz300442": dict(day=[bar])}))
    assert row["sessions"] == 1 and row["suspension"]["days"] == days[:2]
    assert row["split_events"] == [[feed.AS_OF, 1.4]] and row["dividends"] == [[feed.AS_OF, .3]]
    for field, bad in (("end", days[0]+" 15:00:00"), ("security", "300502.SZ"), ("days", days[:1])):
        with pytest.raises(feed.DataUnavailable):
            feed.check_halt(dict(row, suspension=dict(row["suspension"], **{field: bad})), days[-1:])


def test_qq_provenance_in_report_and_replay(monkeypatch):
    b = partial(monkeypatch, "520550.SS")
    e = b.quality["evidence"]["inputs"]
    row = e["components"][0]
    row["market"] = source(feed.KLINE, **feed.tencent_request(row["code"]))
    row["session_dates"] = sorted(str(d.date()) for d in feed.exchange_calendar(
        "XHKG", 2026)[0].sessions_in_range(feed.WINDOW, feed.AS_OF))
    monkeypatch.setattr(model, "observe", lambda cache, code: e)
    b = model.build(b.target, type("Cache", (), {"manifest": lambda self: []})(), Settings(), reference=True)
    assert "腾讯不复权" in render_report(b)
    assert "腾讯不复权" in _bundle_json(b)["quality"]["limitations"][1]
    b.quality["evidence"]["inputs"]["components"][0]["market"]["params"] = feed.tencent_request("00152")
    assert "scenarios" not in _bundle_json(b)["etf_metrics"]
