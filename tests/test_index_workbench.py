"""Regression checks for qualified domestic index reports and snapshot replay."""
from copy import deepcopy

import pytest

from tests.test_fund_coverage import etf  # noqa: F401
from xborder.cli import _bundle_json
from xborder.index_math import discount
from xborder.index_workbench import eligible, launch, markdown
from xborder.workbench import calculate


def switch(recipe, key):
    req = dict(recipe, model_id=key, action="defaults")
    return calculate(req)["recipe"]


@pytest.mark.parametrize("key", ["index_pe", "index_pb", "index_ddm"])
def test_defaults_replay_and_exit(etf, key):  # noqa: F811
    raw = _bundle_json(etf)
    assert eligible(raw)
    initial = launch(raw)["workbench"]
    req = switch(initial["recipe"], key)
    assert req["snapshot"] == initial["recipe"]["snapshot"]
    result = calculate(req)
    assert result == calculate(deepcopy(req))
    for sc, p in req["parameters"].items():
        trace = result["workbench"]["traces"][sc]
        assert trace == result["charts"]["traces"][sc]
        for r in req["hurdles"]:
            v = trace["discounts"][str(r)]
            assert v["pb"] == pytest.approx(v["pe"] * v["end_roe"])
            if key == "index_ddm":
                assert v["price"] == pytest.approx(raw["valuations"][sc]["hurdle_prices"][str(r)])
            elif key == "index_pe":
                assert v["residual"] == pytest.approx(initial["index_start"]["eps"]*(1+p["eps_growth"])**7*p["pe"])
            else:
                assert v["residual"] == pytest.approx(initial["index_start"]["book"]*(1+p["roe"]*(1-p["payout"]))**7*p["pb"])
            assert result["valuations"][sc]["hurdle_prices_quote"][str(r)] == v["price"]
            assert f"{v['price']:.6f}" in markdown(result)
    assert "comparison" not in result["etf_metrics"]
    assert result["workbench"]["model"]["name"] in markdown(result)


def test_equivalent_exits_match_on_same_path(etf):  # noqa: F811
    req = launch(_bundle_json(etf))["workbench"]["recipe"]
    req["parameters"]["base"].update(payout=[0, .1, .2, .3, .4, .5, .6], eps_growth=.03)
    pe = calculate(req)["workbench"]["traces"]["base"]
    req2 = switch(req, "index_pb")
    req2["parameters"]["base"].update(roe=[y["roe"] for y in pe["years"]],
        payout=req["parameters"]["base"]["payout"], pb=pe["discounts"]["0.07"]["pb"])
    pb = calculate(req2)["workbench"]["traces"]["base"]
    for r, v in pe["discounts"].items():
        assert v["price"] == pytest.approx(pb["discounts"][r]["price"])
    req2["hurdles"] = [.08, 0]
    updated = calculate(req2)["workbench"]["traces"]["base"]
    assert updated["years"] == pb["years"]
    assert updated["discounts"]["0"]["price"] == pytest.approx(
        sum(y["cash_per_share"] for y in pb["years"]) + pe["discounts"]["0.07"]["residual"])
    assert updated["discounts"]["0.08"]["price"] < pb["discounts"]["0.07"]["price"]


def test_bad_inputs_do_not_switch_or_reorder(etf):  # noqa: F811
    req = launch(_bundle_json(etf))["workbench"]["recipe"]
    for params in (dict(pe=0), dict(pe=[10]*7), dict(payout=1.1), dict(payout=True),
                   dict(eps_growth=[0]*6), dict(roe=.1), dict(eps_growth=-1)):
        invalid = deepcopy(req)
        invalid["parameters"]["base"].update(params)
        with pytest.raises(ValueError):
            calculate(invalid)
    req["parameters"]["low"]["pe"] = 100
    assert calculate(req)["valuations"]["low"]["buy_price_quote"] > calculate(req)["valuations"]["high"]["buy_price_quote"]
    ddm = switch(req, "index_ddm")
    with pytest.raises(ValueError, match="永续"):
        calculate(dict(ddm, hurdles=[.01]))
    with pytest.raises(ValueError):
        discount([1], .07, perpetual=.02, sale=5)
    with pytest.raises(ValueError):
        calculate(dict(req, model_version="old"))
    req["snapshot"]["data"]["index"]["anchor"] += 1
    with pytest.raises(ValueError):
        calculate(req)
    etf.etf_metrics["index_code"] = "000015"
    assert not eligible(_bundle_json(etf))


def test_report_export_grid_same_snapshot(tmp_path, etf, monkeypatch):  # noqa: F811
    import json
    from xborder import autoprovider, cli, pipeline
    from tests.test_export_api import request_for
    from xborder.export import export
    from xborder.export_grid import SCHEMA
    from xborder.export_publish import sha256

    company = etf.target.company
    monkeypatch.setattr(autoprovider, "resolve_target", lambda *args: (company, []))
    monkeypatch.setattr(pipeline, "build_bundle", lambda *args, **kwargs: etf)
    etf.cache_manifest = [dict(url="https://fixture.invalid/index", retrieved_at=etf.generated_at.isoformat(),
                               sha256=sha256(json.dumps(etf.etf_metrics["annual"]).encode()), stale=False)]
    raw, text = cli.report_result(etf)
    folder = tmp_path / "out"
    result = export(request_for(folder, company.key, offline=True))
    assert result.exit_code == 0, result.receipt
    envelope = (folder / "envelope.json").read_bytes()
    assert sha256(envelope) == result.receipt["envelope_sha256"]
    assert json.loads(envelope)["schema"] == result.receipt["schema"] == SCHEMA
    assert (folder / "report.md").read_text(encoding="utf8") == text
    published = json.loads(envelope)["research"]
    assert published == raw["research"] == json.loads((folder / "bundle.json").read_bytes())["research"]
    wb = raw["workbench"]
    assert published["active"] == wb["recipe"]["model_id"]
    assert published["models"].keys() == wb["catalog"].keys()
    for key, record in published["models"].items():
        replay = calculate(switch(wb["recipe"], key))["workbench"]
        assert record["snapshot_id"] == wb["recipe"]["snapshot"]["id"]
        assert record["assumptions"] == replay["recipe"]["parameters"]
        for scenario, points in record["grid"].items():
            for point in points.values():
                assert point["price"] == replay["prices"][scenario][str(point["rate"])]
