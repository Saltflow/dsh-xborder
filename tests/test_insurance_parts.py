"""PICC disclosures, retained earnings, book attribution and end-to-end valuation."""
from copy import deepcopy
from dataclasses import replace
from datetime import date
from types import SimpleNamespace

import pytest
from xborder import cli
from xborder.cashflow import terminal_value_at_horizon
from xborder.cli import _bundle_json
from xborder.config import Settings
from xborder.drivers import build_driver_model, dcf_path
from xborder.industry import _curated_panel
from xborder.insurance_parts import insurance_card
from xborder.investor_tax import investor_dividend_valuation
from xborder.models import ReportBundle
from xborder.report import render_report
from xborder.valuation import evaluate, price_for_hurdle, solve_irr
from xborder.workbench import calculate, prepare

from tests.insurance_fixtures import enrich
from tests.test_driver_models import assumptions, company, history


def inputs(quote=date(2026, 11, 27)):
    issuer = replace(company("01339.HK", "financial", "insurance"), market="HK", exchange="HKEX", price_currency="HKD")
    h = history(issuer)
    h.current_price_date = quote
    h.latest.equity = 308_991e6
    h.latest.filing_date = date(2026, 3, 26)
    h.latest.sources["equity"] = "test fixture: disclosed parent equity"
    h.current_price, h.fx_current, h.current_price_fin = 4.99, .85, 4.2415
    panel = {"profile": "insurance", "tier2": deepcopy(_curated_panel(issuer, "insurance"))}
    panel["tier2"]["insurance_disclosures"] = enrich(panel["tier2"]["insurance_disclosures"], quote)
    return h, panel


def build(overrides=None, quote=date(2026, 11, 27)):
    h, panel = inputs(quote)
    return build_driver_model(h, panel, assumptions(True), 7, overrides)


def test_published_parent_and_parts_reconcile_before_payout():
    model = build()
    assert model["profile"] == "insurance_sotp"
    p = model["projections"]["base"]
    parts = p.bridge["annual_path"][0]["profit_mm"]
    assert sum(parts.values()) == pytest.approx(46646 + 31817 - 46822)
    assert parts["property"] == pytest.approx((40307 + 25954 - 40268) * .6898)
    assert parts["life"] == pytest.approx((11774 + 10091 - 13974) * .80)
    assert parts["health"] == pytest.approx((8182 + 3346 - 7856) * .9545)
    assert p.years[0].shares == 44_223_990_583
    assert len(p.years) == 30 and p.terminal_mode == "finite_explicit_zero"
    opening = 308_991e6
    for row, bridge in zip(p.years, p.bridge["annual_path"]):
        assert row.net_income == pytest.approx(opening * 31_641 / 308_991)
        assert row.dps == pytest.approx(row.eps * 9729 / 46646)
        assert bridge["retained"] == pytest.approx(row.net_income - row.dps * row.shares)
        assert row.equity == pytest.approx(opening + bridge["retained"])
        assert row.bvps == pytest.approx(row.equity / row.shares)
        opening = row.equity
    for prior, later in zip(p.years, p.years[1:]):
        assert prior.eps < later.eps and prior.dps < later.dps and prior.equity < later.equity
    for hurdle in (0, .05, .07, .09):
        card = insurance_card(None, model["projections"], hurdle)
        assert "44,223,990,583" in card["description"] and "留存利润" in card["description"]
        for scenario, v in model["projections"].items():
            assert sum(i["values"][scenario] for i in card["parts"]) == pytest.approx(price_for_hurdle(v, hurdle))
        expected = sum(r.dps / (1+hurdle)**i for i,r in enumerate(p.years, 1))
        assert price_for_hurdle(p, hurdle) == pytest.approx(expected)
        assert dcf_path(p, hurdle)[-1]["value"] == 0
    roe, payout = 31641 / 308991, 9729 / 46646
    ratio = (1 + roe * (1 - payout)) / 1.07
    closed_form = p.years[0].dps / 1.07 * (ratio**30 - 1) / (ratio - 1)
    assert price_for_hurdle(p, .07) == pytest.approx(closed_form)


@pytest.mark.parametrize("key,line", [("pc_cor", "property"), ("life_margin", "life"), ("health_margin", "health")])
def test_edit_changes_selected_profit_then_propagates_through_book(key, line):
    base = build()["projections"]["base"]
    old = base.assumptions[key]
    changed = build({"base." + key: [old, old + .01] + [old] * 5})["projections"]["base"]
    before, after = base.bridge["annual_path"], changed.bridge["annual_path"]
    assert before[0] == after[0]
    for k in before[1]["profit_mm"]:
        assert (before[1]["profit_mm"][k] == after[1]["profit_mm"][k]) == (k != line)
    assert after[2]["opening_equity"] == after[1]["closing_equity"] != before[2]["opening_equity"]
    assert after[2]["roe"] == pytest.approx(before[2]["roe"])
    difference = price_for_hurdle(changed, .07) - price_for_hurdle(base, .07)
    assert (difference < 0) == (key == "pc_cor")


def test_factual_constraints_and_steady_payout():
    assert build(quote=date(2026, 10, 29))["status"] == "unavailable"
    assert build({"base.payout": 1.01})["status"] == "unavailable"
    assert build({"base.pc_cor": 8})["status"] == "unavailable"
    zero = build({"base.payout": 0})["projections"]["base"]
    assert price_for_hurdle(zero, .07) == 0
    assert solve_irr(4.2415, zero) is None
    full = build({"base.payout": 1})["projections"]["base"]
    assert all(r.equity == 308_991e6 and r.eps == r.dps for r in full.years)
    assert price_for_hurdle(full, 0) == pytest.approx(30 * full.years[0].eps)
    assert solve_irr(price_for_hurdle(full, -.02), full) == pytest.approx(-.02)
    full.years[-1].bvps = None
    assert terminal_value_at_horizon(full, .07) == 0


def test_signed_reconciliation_and_changing_payout():
    h, panel = inputs()
    # Lower group profit without changing the three subsidiaries: the residual is negative.
    panel["tier2"]["insurance_disclosures"]["ttm"]["parent"] -= 6000
    path = [0, 1, .25, .50, .25, .50, 0]
    model = build_driver_model(h, panel, assumptions(True), 7, {"base.payout": path})
    p = model["projections"]["base"]
    books = p.bridge["insurance_parts"]["opening_book_by_part"]
    first_profit = p.bridge["annual_path"][0]["profit_mm"]
    assert books["other"] < 0
    for k, amount in books.items():
        assert amount == pytest.approx(308_991e6 * first_profit[k] / sum(first_profit.values()))
    for payout, row in zip(path + [path[-1]] * 23, p.bridge["annual_path"]):
        for k, amount in row["profit_mm"].items():
            assert row["closing_book_by_part"][k] == pytest.approx(books[k] + amount * 1e6 * (1 - payout))
        books = row["closing_book_by_part"]
        assert sum(books.values()) == pytest.approx(row["closing_equity"])
    parts = insurance_card(None, model["projections"], .07)["parts"]
    assert "terminal_pv" not in parts[-1] and parts[-1]["dividend_pv"]["base"] < 0
    assert sum(part["values"]["base"] for part in parts) == pytest.approx(price_for_hurdle(p, .07))


def insurance_bundle(buy_hurdle=.07):
    h, panel = inputs()
    a = assumptions(True)
    model = build_driver_model(h, panel, a, 7)
    settings = Settings(buy_hurdle=buy_hurdle)
    return ReportBundle(target=h, peers=[], industry=panel, assumptions=a, driver_model=model,
                     valuations=evaluate(h, a, settings, model, industry_panel=panel), hurdles=settings.hurdles,
                     generated_at=h.current_price_date, selection_notes=[], data_notes=[], risks=[], model_failure=[])


def test_snapshot_replay_report_and_price_comparison():
    replay = calculate(prepare(insurance_bundle())["recipe"])
    base = replay.valuations["base"]
    assert base.zone == "buy"
    report = render_report(replay)
    assert "**行业**：金融 / 保险" in report and "银行的分部不良率" not in report
    section = report.split("### 5.1 ", 1)[1].split("## 6.", 1)[0]
    assert "显式期长度敏感性" in section
    payload = _bundle_json(replay)
    assert payload["forecast_years"] == payload["charts"]["windows"]["forecast_years"] == 30
    assert payload["charts"]["composition"]["reconciled"] is True
    for metric in payload["charts"]["operating"]["metrics"]:
        assert all(len(rows) == 30 for rows in metric["forecast"].values())
    for name, case in replay.valuations.items():
        horizon = payload["valuations"][name]["horizon_sensitivity"]
        assert payload["charts"]["valuation"]["scenarios"][name]["value_kind"] == "dividend_pv"
        assert [row["years"] for row in horizon["cases"]] == [15, 20, 25, 30]
        for row in horizon["cases"]:
            cut = replace(case.projection, years=case.projection.years[:row["years"]])
            expected = sum(y.dps / 1.07**i for i, y in enumerate(cut.years, 1))
            assert row["price_fin"] == pytest.approx(expected)
            assert row["price_quote"] == pytest.approx(expected / .85)
            assert price_for_hurdle(cut, row["current_irr"]) == pytest.approx(4.2415)
            assert terminal_value_at_horizon(cut, .07) == 0
        assert horizon["cases"][-1]["price_fin"] == case.hurdle_prices[.07]
        assert case.implied_exit_multiple is None
    # Independent clean-surplus identity, subtracting the unvalued closing book.
    opening = base.projection.bridge["insurance_parts"]["opening_equity"]
    shares = base.projection.years[0].shares
    residual_pv = opening / shares
    for i, row in enumerate(base.projection.years, 1):
        residual_pv += (row.net_income - .07 * opening) / shares / 1.07**i
        opening = row.equity
    residual_pv -= opening / shares / 1.07**30
    assert residual_pv == pytest.approx(base.hurdle_prices[.07])
    for phrase in ("1×", "退出 P/B", "账面终值", "终值现值占总价值", "留存利润没有另外计价"):
        assert phrase not in report
    for phrase in ("显式期 30 年、终值 0、期后账面不计", "分部贡献归因", "分摊账面不是披露的分部净资产"):
        assert phrase in report


@pytest.mark.parametrize(("key", "value"), [("equity", None), ("equity", 0), ("equity", float("nan")),
                                            ("currency", "HKD"), ("published", "2026-11-28"), ("published", None), ("source", None)])
def test_invalid_equity_anchor_is_unavailable(key, value):
    h, panel = inputs()
    panel["tier2"]["insurance_disclosures"]["equity_anchor"][key] = value
    assert build_driver_model(h, panel, assumptions(True), 7)["status"] == "unavailable"


@pytest.mark.parametrize(("key", "value"), [("fy", None), ("interim", {}), ("shares", float("inf"))])
def test_missing_segment_data_does_not_fall_back_to_group_roe(key, value):
    h, panel = inputs()
    panel["tier2"]["insurance_disclosures"][key] = value
    a = assumptions(True)
    model = build_driver_model(h, panel, a, 7)
    assert model["profile"] == "insurance_sotp" and model["status"] == "unavailable"
    assert not evaluate(h, a, Settings(), model)


def test_unavailable_insurance_report_and_charts_carry_no_prices():
    bundle = insurance_bundle()
    bundle.industry["tier2"]["insurance_disclosures"]["equity_anchor"]["equity"] = None
    bundle.driver_model = build_driver_model(bundle.target, bundle.industry, bundle.assumptions, 7)
    bundle.valuations = evaluate(bundle.target, bundle.assumptions, Settings(), bundle.driver_model)
    bundle.valuation_basis = "unavailable"
    assert not bundle.valuations
    report = render_report(bundle)
    assert "归母权益" in report and "| 基准 7% 买入价 | —（未估值） |" in report
    assert "显式期长度敏感性" not in report
    payload = _bundle_json(bundle)
    assert not payload["charts"]["valuation"]["available"] and not payload["workbench"]["business"]


def test_sensitivity_uses_edited_rate_payout_and_signed_offsets():
    h, panel = inputs()
    panel["tier2"]["insurance_disclosures"]["ttm"]["parent"] -= 6000
    model = build_driver_model(h, panel, assumptions(True), 7, {"base.payout": 0})
    rate = .0825
    base = evaluate(h, assumptions(True), Settings(buy_hurdle=rate), model)["base"]
    assert base.horizon_sensitivity["hurdle"] == rate
    assert all(row["price_fin"] == 0 and row["current_irr"] is None for row in base.horizon_sensitivity["cases"])
    assert base.zone == "unknown" and base.implied_exit_multiple is None
    assert base.projection.bridge["annual_path"][-1]["closing_book_by_part"]["other"] < 0
    tax = investor_dividend_valuation(base.projection, hurdles=[rate], current_price_fin=h.current_price_fin,
                                      tax_context={}, assume_forecast_dividends=True)
    assert not tax["available"] and "退出税费未建模" in tax["reason"]


def test_incomplete_quote_or_terminal_never_produces_an_implied_multiple():
    h, panel = inputs()
    a = assumptions(True)
    model = build_driver_model(h, panel, a, 7)
    h.current_price_fin = None
    base = evaluate(h, a, Settings(), model)["base"]
    assert base.implied_exit_multiple is None and base.current_irr is None and base.zone == "unknown"
    assert base.horizon_sensitivity["cases"][-1]["price_fin"] > 0
    h.fx_current = None
    assert not evaluate(h, a, Settings(), model) and "换算率" in model["valuation_error"]
    h.fx_current, h.current_price_fin = .85, 4.2415
    model["projections"]["base"].years[-1].dps = None
    assert not evaluate(h, a, Settings(), model) and "base 情景" in model["valuation_error"] and "终年现金流 None" in model["valuation_error"]


def test_failed_projection_identifies_scenario_exception_and_inputs():
    model = build({"low.pc_cor": 8})
    assert model["status"] == "unavailable"
    assert "low 情景" in model["reason"] and "ValueError" in model["reason"]
    assert "集团合计亏损" in model["reason"] and "pc_cor" in model["reason"]
    b = insurance_bundle()
    b.driver_model, b.valuations, b.valuation_basis = model, {}, "unavailable"
    assert model["reason"] in render_report(b)
    request = prepare(insurance_bundle())["recipe"]
    request["parameters"]["low"]["pc_cor"] = 8
    with pytest.raises(ValueError, match="low 情景.*集团合计亏损"):
        calculate(request)


@pytest.mark.parametrize("key,value", [("nine_month_pretax_mm", 0), ("nine_month_tax_mm", float("nan")),
                                      ("published", "invalid"), ("published", "2027-01-01")])
def test_invalid_disclosure_input_reports_error(key, value):
    h, panel = inputs()
    panel["tier2"]["insurance_disclosures"][key] = value
    model = build_driver_model(h, panel, assumptions(True), 7)
    assert model["status"] == "unavailable" and "ValueError" in model["reason"]


@pytest.mark.parametrize("rate", [.06, .07, .0825])
def test_cli_finite_window_matches_report_and_json(tmp_path, monkeypatch, capsys, rate):
    bundle = insurance_bundle(rate)
    monkeypatch.setattr(cli, "resolve_target", lambda *args: (bundle.target.company, []))
    monkeypatch.setattr(cli, "build_bundle", lambda company, settings, **kwargs: insurance_bundle(settings.buy_hurdle))
    args = SimpleNamespace(history_years=7, forecast_years=7, buy_hurdle=rate,
        sell_hurdle=.05, sensitivity_hurdle=.09, offline=True, refresh=False,
        verbose=False, out=str(tmp_path / "report.md"), json=str(tmp_path / "report.json"),
        company="01339.HK", peers=None, set=None, driver=None)
    assert cli.cmd_report(args) == 0
    output = capsys.readouterr().out
    assert f"{rate*100:g}%_buy={bundle.valuations['base'].buy_price_quote:.2f}" in output
    assert "显式期 30 年、终值 0、期后账面不计" in output
    assert '"forecast_years": 30' in (tmp_path / "report.json").read_text(encoding="utf-8")
    assert "显式期长度敏感性" in (tmp_path / "report.md").read_text(encoding="utf-8")
    assert f"{rate*100:g}% 每股价值" in (tmp_path / "report.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("rate", [.06, .07, .0825])
def test_horizon_uses_buy_hurdle_and_irr_is_independent(rate):
    baseline = insurance_bundle()
    bundle = calculate(prepare(insurance_bundle(rate))["recipe"])
    assert bundle.hurdles["buy"] == bundle.workbench["business"]["hurdle"] == rate
    section = render_report(bundle).split("### 5.1 ", 1)[1].split("## 6.", 1)[0]
    label = f"{rate*100:g}%"
    assert f"显式期长度敏感性（{label}，" in section
    assert f"{label} 每股价值（CNY）" in section and f"{label} 每股价值（HKD）" in section
    if rate != .07:
        assert "7%" not in section
    for scenario, result in bundle.valuations.items():
        sensitivity = result.horizon_sensitivity
        assert sensitivity["hurdle"] == rate
        assert result.projection.years == baseline.valuations[scenario].projection.years
        for row, original in zip(sensitivity["cases"], baseline.valuations[scenario].horizon_sensitivity["cases"]):
            expected = sum(y.dps / (1 + rate)**i for i, y in enumerate(result.projection.years[:row["years"]], 1))
            assert row["price_fin"] == pytest.approx(expected)
            assert row["price_quote"] == pytest.approx(expected / bundle.target.fx_current)
            assert row["current_irr"] == original["current_irr"]
            if rate != .07:
                assert (row["price_fin"] > original["price_fin"]) == (rate < .07)
        assert sensitivity["cases"][-1]["price_fin"] == result.hurdle_prices[rate]
