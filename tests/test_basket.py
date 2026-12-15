"""Offline cross-listing and portfolio checks, with independent cash-flow totals."""
from copy import deepcopy
from dataclasses import replace

import pytest
from xborder.basket import compare, freeze
from xborder.cli import _bundle_json
from xborder.workbench import digest

from tests.test_holding import holding


def leg(code="0006.HK", quote=65.8):
    b = holding()
    h = b.target
    h.current_price = quote
    h.current_price_fin = quote
    h.company = replace(h.company, key=code, description="投资控股", identity_metadata={})
    _bundle_json(b)
    return freeze(b)


def test_combine_and_reallocate():
    a, b = leg(), leg("0012.HK", 55)
    request = dict(hurdle=.07, positions=[
        dict(leg=a, shares=100, target=.2), dict(leg=b, shares=100, target=.8)])
    r = compare(request)
    price = (42505e6 + 3886e6/.05) / 2131105154 - .78
    assert r["budget"] == pytest.approx(12080*.85)
    assert r["current"]["cases"]["base"]["value"] == pytest.approx(200*price*.85)
    expected = r["budget"] * (.2/65.8 + .8/55) * price
    assert r["proposed"]["cases"]["base"]["value"] == pytest.approx(expected)
    implied = r["current"]["cases"]["base"]["implied"]
    assert implied == pytest.approx(.02 + 3886e6 / (2131105154*(60.4+.78)-42505e6))
    assert r["current"]["exposure"]["currency"] == {"HKD": 1}
    assert sum(p["delta"] for p in r["positions"]) == pytest.approx(0)
    assert compare(request) == r


def test_constraints():
    items = [dict(leg=leg(code, q), amount=100) for code, q in
             (("0883.HK", 51), ("0006.HK", 60), ("0002.HK", 65))]
    items[-1]["group"] = "其他"
    request = dict(hurdle=.07, positions=items, optimize="base", limits=dict(issuer=.5, group=.7))
    result = compare(request)
    assert [r["target"] for r in result["positions"]] == pytest.approx([.5, .2, .3])
    with pytest.raises(ValueError, match="无法分配"):
        compare(dict(request, limits={"issuer": .3}))
    broken = deepcopy(request)
    broken["positions"][0]["leg"]["data"]["quote"] = 1
    with pytest.raises(ValueError, match="已修改"):
        compare(broken)


def test_same_issuer_group_cap_and_dates():
    items = [dict(leg=leg(code, q), amount=100, group="同组") for code, q in
             (("0883.HK", 40), ("600938.SS", 41), ("0002.HK", 65))]
    later = items[-1]["leg"]
    later["data"]["date"] = "2026-11-30"
    later["digest"] = digest(later["data"])
    request = dict(hurdle=.07, positions=items, optimize="low", limits=dict(issuer=.6))
    priced = compare(request)
    assert "混合报价日" in priced["policy"]
    assert priced["current"]["top1"] == pytest.approx(2/3)
    assert priced["proposed"]["top1"] == pytest.approx(.6)
    items[1]["group"] = "冲突"
    with pytest.raises(ValueError, match="同一发行人"):
        compare(request)


def test_unavailable_and_invalid_input():
    from xborder.basket import unavailable
    b = holding()
    _bundle_json(b)
    b.target.fx_current = .84
    assert freeze(b) is None
    assert "固定汇率" in unavailable(b)
    item = dict(leg=leg(), amount=100, target=.5)
    for p, error in [([item], "合计"), ([item, item], "重复"),
                     ([dict(item, amount=-1)], "非负"), ([dict(item, shares=1)], "二选一")]:
        with pytest.raises(ValueError, match=error):
            compare(dict(hurdle=.07, positions=p))
    with pytest.raises(ValueError, match="不适用"):
        compare(dict(hurdle=.02, positions=[item]))


def test_cli_uses_identical_offline_prices(tmp_path, monkeypatch):
    import json

    from xborder.cache import Cache
    from xborder.cli import main

    def blocked(*args, **kwargs):
        raise AssertionError("unexpected request")

    monkeypatch.setattr(Cache, "get_json", blocked)
    req = dict(hurdle=.07, positions=[dict(leg=leg(), shares=300)])
    inp, out, md = [tmp_path / k for k in ("in.json", "out.json", "result.md")]
    inp.write_text(json.dumps(req), encoding="utf8")
    assert main(["portfolio", "--input", str(inp), "--json", str(out), "--out", str(md)]) == 0
    result = json.loads(out.read_bytes())["portfolio"]
    assert result == compare(req)
    value = result["current"]["cases"]["base"]["value"]
    assert f"{value:,.2f}" in md.read_text(encoding="utf8")
