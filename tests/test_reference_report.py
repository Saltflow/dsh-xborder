"""Independent, in-memory checks of R15 reference reports."""
from copy import deepcopy
from datetime import date
import json
from types import SimpleNamespace

import pytest

from xborder import reference_report as ref
from xborder.config import Settings
from xborder.export import ExportError, project_envelope
from xborder.providers.brk_cover import CIK, CONVERSION, FIELD, SPLIT

DAY = "2026-12-13"
FY = "2025-12-31"


def receipt(url):
    return dict(url=url, retrieved_at=DAY, sha256="a" * 64, stale=False, refresh_failed=False)


@pytest.fixture
def brk():
    listing = dict(ticker="BRK-B", exchange="NYSE", share_class="Class B Shares", quote_currency="USD")
    facts = receipt("https://data.sec.gov/api/xbrl/companyfacts/CIK0001067983.json")
    price = receipt("https://query1.finance.yahoo.com/v8/finance/chart/BRK-B")
    url = "https://www.sec.gov/Archives/edgar/data/1067983/000119312526452412/brka-20260930.htm"
    ratio = dict(field=CONVERSION, split=SPLIT, note=18, effective_from="2010-01-21", source=url,
                 conversion_b_per_a=1500, distribution_b_per_a=1500)
    cover = dict(receipt(url), cache_sha256="a"*64, sha256="12e6dcafe5ea450d62fdc93087f1fa00f52357dc9ad12996b76bc9ac931e4ff9",
                 companyfacts=dict(facts, source=facts["url"], cik=CIK), submissions=receipt(url),
                 status="ok", value=2124519594, ratio=ratio, cik=CIK, share_class="B", field=FIELD,
                 classes=dict(A=480476, B=1403805594), period="2026-09-30", record_period="2026-10-28",
                 quote_date="2026-12-11", filed="2026-11-09", form="10-Q", accession="0001193125-26-452412",
                 disclosure="测试 A02")
    selected = {k: dict(end=FY, currency="USD", value=v * 1e6) for k, v in [("profit", 66968), ("equity", 717419)]}
    pair = dict(source=facts["url"], selected=selected, status="paired", as_of=FY, scope="parent")
    fy = dict(net_income=66968e6, equity=717419e6, filing_date="2026-03-02", year=2025, roe_evidence=pair)
    target = dict(company="BRK-B", identity=dict(listing=listing), current_shares=2124519594, valuation_shares=2124519594,
                  price_currency="USD", financial_currency="USD", current_price=560.72, current_price_date="2026-12-11",
                  years=[fy], share_basis=dict(current=dict(evidence=cover)))
    return dict(annual=deepcopy(ref.ANNUAL), target=target, years=7, cache_manifest=[facts, price, receipt(url)],
                valuations=dict(base=dict(price=337.73)), quality=dict(grade="C"))


@pytest.fixture
def reit():
    src = dict(receipt("https://example.org/chart/508091.SS?range=5d"), provider="yahoo")
    quote = dict(price="5", timestamp="2026-12-11T14:56:41+08:00", currency="CNY", source=src,
                 status="fallback_yahoo_observed_quote_not_trade_validation")
    backup = dict(code="A08", action="use_backup_quote", reason="主源失败",
                  replacement_input=dict(src, price="5", timestamp=quote["timestamp"]))
    fund = dict(code="508091", exchange="SSE", name="华夏凯德消费REIT", shares=400, shares_as_of="2026-09-30",
                source=src, quote=quote, contract_term="27年")
    rows = [dict(start=a, end=b, adjusted=25, unadjusted=25, shares=400, adjustment_items=[dict(unclassified_adjustment=True)],
                 adjustment_coverage=dict(unclassified_rows=1), source=src)
            for a, b in [("2025-10-01", FY), ("2026-01-01", "2026-03-31"),
                         ("2026-04-01", "2026-06-30"), ("2026-07-01", "2026-09-30")]]
    cash = dict(adjustments=rows, period_start=rows[0]["start"], period_end=rows[-1]["end"],
                adjusted_annual_per_unit=.25, effective_annual_per_unit=.25)
    annual = dict(per_unit=.25, rate=.05, status="reported_ttm", estimated=False,
                  period_start=cash["period_start"], period_end=cash["period_end"])
    income = dict(annual_available=annual, recurring_annual_reference=annual, historical_paid=annual,
                  forward_12m=dict(per_unit=.225, rate=.045, period_start=DAY, period_end="2027-12-13", status="conditional"))
    doc = dict(src, observed="2026-06-30")
    projects = [dict(name=k, weight=.5, weight_basis="rentable_area_sqm", rights_end=end, source=doc)
                for k, end in [("甲", "2044-03-03"), ("乙", "2051-03-30")]]
    end = projects[-1]["rights_end"]
    rule = dict(default_horizon=end, rule="project_weighted", all_project_terms_verified=True, contract_end="2052-09-16",
                known_rights=[dict(project=x["name"], rights_end=x["rights_end"], term_verified=True, source=doc) for x in projects])
    a = dict(projects=projects, payout=.9, growth=0, payment_schedule="quarter_end", _disclosure=dict(term_rule=rule))
    flows = ref.quarterly_flows(SimpleNamespace(as_of=DAY, distributions=[], periods=[]), .25, end, .9, 0, projects, settle=True)
    flows.append(dict(kind="net_liquidation", date=end, amount=999))
    return dict(fund=fund, price=5, quote=quote, code="508091", caveats=[backup], status="conditional", as_of=DAY,
                income=income, cash_basis=cash, assumptions=a, data_errors=[], input_sources=[src],
                lifecycle=dict(horizon=end, status="conditional", cash_inflows=flows), five_year=dict(price=999))


def result(raw):
    return ref.evaluate("508091" if "fund" in raw else "BRK-B", raw, DAY, Settings().hurdles)


@pytest.mark.parametrize("name", ["brk", "reit"])
def test_reference_report_not_exportable(name, request):
    out = result(request.getfixturevalue(name))
    q, md = out["quality"], ref.render(out)
    assert q["grade"] == "B" and q["reference"] is True and "reference=true" in md
    assert q["sources"] and all(s["url"] in md and s["sha256"] in md for s in q["sources"])
    assert all(v in md for v in [*q["limitations"], *q["reject_if"], q["reference_basis"], q["as_of"]])
    prices = [out["scenarios"][s]["price"] for s in ("low", "base", "high")]
    assert 0 < prices[0] < prices[1] < prices[2] and all(f"{x:.6f}" in md for x in prices)
    assert "337.73" not in md and out["valuations"] == {}
    assert out["target"]["company"] == out["code"] and "参考估值 B" in out["caveats"][-1]["user_text"]
    with pytest.raises(ExportError, match="版本"):
        project_envelope(out, raw_bytes=json.dumps(out).encode(), markdown=md.encode(),
                         markdown_path="report.md", raw_path="bundle.json", producer_version="1.6.1")


def test_no_double_count(brk):
    out = result(brk)
    paid = (9171 + 2918 - 1045) / 3
    terminal = 717419 + (66968 - 30737 - paid) * 7
    assert out["inputs"]["terminal_book"] == pytest.approx(terminal)
    pv = paid * (1 - 1.07**-7) / .07 + terminal / 1.07**7
    assert out["scenarios"]["base"]["price"] == pytest.approx(pv * 1e6 / 2124519594)
    assert out["inputs"]["fixed_shares"] == 2124519594
    brk["annual"]["returns"][2].update(dividend=6, cash_issuance=3, noncash_issuance=9)
    assert ref.shareholder_return(brk["annual"]) == pytest.approx((2, paid - 4))


def test_no_exit_or_reserve_recovery(reit):
    out = result(reit)
    assert "A08 备用报价未经交易有效性核验" in ref.render(out)
    pv = sum(f["amount"] / 1.07**((date.fromisoformat(f["date"]) - date.fromisoformat(DAY)).days / 365)
             for f in reit["lifecycle"]["cash_inflows"][:-1])
    assert out["scenarios"]["base"]["price"] == pytest.approx(pv)
    assert out["inputs"]["terminal"] == 0


def test_reit_thresholds_and_independent_paths(reit):
    out = result(reit)
    i, md = out["inputs"], ref.render(out)
    assert out["zone"] == "unknown" and "distance" not in out and "target_price" not in out
    assert i["residual"] == i["retained_recovery"] == i["fees"] == i["growth"] == 0
    assert i["payout"] == .9 and not i["fees_verified"] and not i["liquidation_cost_verified"]
    assert i["unclassified_rows"] == 4 and i["horizon"] == i["cash_flows"][-1]["date"] == "2051-03-30"
    assert i["quote_use"] == "distribution_rates_only" and i["quote_source"]["url"] in md
    assert out["reference_note"] in md and "不是买卖建议" in md
    for key, label, role, rate in [("low","低","sensitivity",.09), ("base","中","buy",.07), ("high","高","sell",.05)]:
        row = out["scenarios"][key]
        pv = sum(f["amount"] / (1+rate)**((date.fromisoformat(f["date"])-date.fromisoformat(DAY)).days/365)
                 for f in reit["lifecycle"]["cash_inflows"][:-1])
        assert (row["label"],row["role"],row["rate"]) == (label,role,rate)
        assert row["price"] == out[role+"_price_reference"] == pytest.approx(pv)
    reit["five_year"] = {"status":"blocked","price":98765}
    assert result(reit) == out and "98765" not in md
    reit["lifecycle"]["cash_inflows"][-1]["amount"] = 123456
    assert result(reit)["scenarios"] == out["scenarios"]


def test_observation_and_rejected_cache_do_not_price_distributions(reit):
    prices = result(reit)["scenarios"]
    reit["caveats"].append(dict(code="A01", action="reject_cache", status="rejected", reason="过期",
        source="https://example.org/rejected", as_of=FY, user_text="旧缓存已拒用", replacement_input=None))
    reit["price"] = 10
    reit["quote"]["price"] = reit["caveats"][0]["replacement_input"]["price"] = "10"
    for d in reit["income"].values():
        d["rate"] = d["per_unit"]/10
    out = result(reit)
    assert out["scenarios"] == prices
    md = ref.render(out)
    assert all(v in md for v in ("A01 旧缓存已拒用", "https://example.org/rejected", "A08 主源失败", "仅核对三项分派率"))
    assert out["caveats"][0]["affected"] == ["三项分派率"]


@pytest.mark.parametrize("fault", ["A01", "A08", "duplicate", "wrong_source", "as_of", "missing", "conflict",
                                   "old", "zone", "income", "term", "flows", "roles"])
def test_lifecycle_rejects_mixed_or_stale_evidence(reit, fault):
    h = Settings().hurdles
    if fault == "A01":
        reit["caveats"].append(dict(code="A01", action="use_cache", status="substituted", user_text="旧价 98765"))
    elif fault == "A08":
        reit["caveats"][0]["replacement_input"]["timestamp"] = DAY
    elif fault == "duplicate":
        reit["caveats"] *= 2
    elif fault == "wrong_source":
        reit["caveats"][0]["source"] = "https://example.org/other"
    elif fault == "as_of":
        reit["caveats"][0]["as_of"] = DAY
    elif fault == "missing":
        reit["caveats"] = None
    elif fault == "conflict":
        reit["quote"]["conflict"] = True
    elif fault == "old":
        reit["buy_price_reference"] = 98765
    elif fault == "zone":
        reit["zone"] = "buy"
    elif fault == "income":
        del reit["income"]["historical_paid"]
    elif fault == "term":
        del reit["assumptions"]["projects"][0]["rights_end"]
    elif fault == "flows":
        del reit["lifecycle"]["cash_inflows"][1]
    else:
        h["sell"], h["buy"] = h["buy"], h["sell"]
    out = ref.evaluate("508091", reit, DAY, h)
    assert out["quality"]["grade"] == "C" and not out["inputs"] and not out["scenarios"]
    assert not any(k.endswith("_price_reference") for k in out) and not out["valuations"]
    assert "98765" not in ref.render(out) and "参考买入门槛" not in ref.render(out)


@pytest.mark.parametrize("case", [
    "annual.adjusted_profit", "annual.investment_gains_after_tax", "annual.returns.1.noncash_issuance",
    "annual.returns.0.repurchase", "annual.url", "target.valuation_shares", "target.share_basis.current.evidence.ratio",
    "target.years.0.roe_evidence.as_of", "target.current_price_date", "cache_manifest.0.sha256",
    "quote.source.provider", "quote.timestamp", "quote.source.stale", "caveats.0.reason", "caveats.0.replacement_input.price", "price",
    "cash_basis.adjustments.1.source", "cash_basis.adjustments.2.shares", "income.forward_12m.per_unit",
    "assumptions.projects.0.weight", "lifecycle.cash_inflows.5.amount", "lifecycle.horizon",
])
def test_invalid_input_clears_prices(case, brk, reit):
    parts = case.split(".")
    raw = brk if parts[0] in brk else reit
    assert result(raw)["quality"]["grade"] == "B"
    node = raw
    for part in parts[:-1]:
        node = node[int(part) if part.isdigit() else part]
    node[parts[-1]] = {"quote.timestamp": "2026-11-28T10:00:00+08:00", "quote.source.stale": True,
                               "target.valuation_shares": 2100000000}.get(case)
    out = result(raw)
    assert out["quality"]["grade"] == "C" and out["quality"]["missing"]
    assert not out["inputs"] and not out["scenarios"] and "暂停估价" in ref.render(out)
    assert "参考区间" not in ref.render(out) and "337.73" not in ref.render(out)


@pytest.mark.parametrize("code", ["508091.SS", "BRK-B"])
def test_report_replaces_prior_files(code, monkeypatch, tmp_path, reit, brk):
    from xborder import cli, reit_workbench, repository

    company = SimpleNamespace(key=code)
    monkeypatch.setattr(cli, "resolve_target", lambda *a: (company, []))
    monkeypatch.setattr(reit_workbench, "load", lambda *a: reit)
    repo = SimpleNamespace(load_company=lambda _: SimpleNamespace(to_dict=lambda: brk["target"]),
                           cache=SimpleNamespace(manifest=lambda: brk["cache_manifest"]))
    monkeypatch.setattr(repository, "ResearchRepository", lambda *a: repo)
    monkeypatch.setattr(ref, "datetime", type("Clock", (ref.datetime,), {
        "now": classmethod(lambda cls, tz: cls(2026, 12, 13, tzinfo=tz))}))
    md, path = tmp_path / "r.md", tmp_path / "r.json"
    args = ["report", code, "--offline", "--out", str(md), "--json", str(path)]
    assert cli.main(args) == 0
    before = json.loads(path.read_bytes())
    assert before["quality"]["grade"] == "B" and md.read_text(encoding="utf8") == ref.render(before)
    reit.update(price=None, quote=None, caveats=[dict(code="A01", user_text="拒用缓存")])
    brk["target"]["current_shares"] = None
    assert cli.main(args) == 1
    after = json.loads(path.read_bytes())
    text = md.read_text(encoding="utf8")
    assert after["quality"]["grade"] == "C" and after["scenarios"] == {} and text == ref.render(after)
    assert f"{before['scenarios']['base']['price']:.6f}" not in text
    if code == "508091.SS":
        assert "A01 拒用缓存" in text and "A08 备用报价未经" not in text


@pytest.mark.parametrize("code", ["508091", "BRK.B"])
def test_identity_miss_overwrites_both_artifacts(code, monkeypatch, tmp_path):
    from xborder import cache, cli

    monkeypatch.setattr(cache, "CACHE_DIR", tmp_path / "empty")
    md, path = tmp_path / "report.md", tmp_path / "report.json"
    for f in (md, path):
        f.write_text("337.73", encoding="utf8")
    assert cli.main(["report", code, "--offline", "--out", str(md), "--json", str(path)]) == 1
    raw = json.loads(path.read_bytes())
    assert raw["quality"]["grade"] == "C" and raw["scenarios"] == {}
    assert "身份核验失败" in md.read_text(encoding="utf8") == ref.render(raw)
    assert "337.73" not in ref.render(raw)


def test_b_only_reference_when_current_denominator_expired(brk):
    target = brk["target"]
    cover = target["share_basis"]["current"]["evidence"]
    target.update(current_shares=None, valuation_shares=None, current_price_date=DAY)
    cover.update(quote_date=DAY, status="rejected", fixed_observation=cover.pop("value"))
    out = result(brk)
    assert out["inputs"]["cover"]["status"] == "fixed_reference"
    assert "固定分母假设" in ref.render(out)
    assert out["inputs"]["fixed_shares"] == cover["fixed_observation"]
    for field, value in [("cache_sha256", "0"*64), ("fixed_observation", 1), ("stale", True)]:
        changed = deepcopy(brk)
        changed["target"]["share_basis"]["current"]["evidence"][field] = value
        assert not result(changed)["scenarios"]
