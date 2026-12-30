"""Offline CICT evidence and valuation gates."""
import json
from datetime import datetime

import pytest
from xborder import sg_reit as sg
from xborder.cache import Cache, CachedResponse
from xborder.cli import main
from xborder.export import ExportError, _identity
from xborder.fund_coverage import coverage_text
from xborder.providers import sg_reit as feed
from xborder.providers.sg import resolve_sg


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 13, 15, tzinfo=feed.ZONE).astimezone(tz)


@pytest.fixture
def pages(monkeypatch, tmp_path):
    monkeypatch.setattr(sg, "datetime", Clock)
    monkeypatch.setattr(feed, "datetime", Clock)
    monkeypatch.setattr("xborder.cache.CACHE_DIR", tmp_path)
    bodies = dict(
        exchange=f"{feed.NAME.upper()} MANAGEMENT LIMITED CAPITALAND INTEGRATED COMM TR - SG1M51904654 - C38U SG261029OTHROTHU",
        quote=f'<title>{feed.NAME}</title>Updated: 11 Dec 2026 17:09 <table><tr>'
              '<td headers="SgxSymbol">C38U</td><td headers="Currency">SGD</td>'
              '<td headers="LastDone">2.220</td></tr></table>',
        notices="".join(f'<tr><td><a href="?id={key}">Notice</a></td></tr>'
                        for key in ("2635853", "2635849", "2635852")),
        distributions="<tr>Year Period Ex-Date Payment Date Distribution per Unit (Cents)</tr>"
                      "<tr>2026 29 Apr to 30 Jun 2026 19 Aug 2026 25 Sep 2026 2.04</tr>"
                      "<tr>1 Jan to 28 Apr 2026 27 Apr 2026 8 Jun 2026 3.98</tr>",
    )
    responses = {url: CachedResponse(url, "2026-12-13T05:00:00+00:00", 200, bodies[k], True, "a"*64)
                 for k, url in feed.URLS.items()}
    monkeypatch.setattr(Cache, "get_text", lambda self, url: responses[url])
    return {k: responses[url] for k, url in feed.URLS.items()}


@pytest.fixture
def evidence(pages):
    return feed.observe(Cache(offline=True))


def test_identity_and_export_boundary(pages):
    trust = resolve_sg("c38u.si", Cache(offline=True))
    assert trust.is_reit and trust.exchange == "SGX" and trust.price_currency == "SGD"
    with pytest.raises(ExportError, match="基金市场"):
        _identity(trust)


def test_distribution_and_exit(evidence):
    raw = sg.evaluate(evidence)
    assert raw["quality"]["grade"] == "B" and raw["quality"]["selected_route"] == sg.ROUTE
    assert raw["model"]["recurring_half_sgd"] == [409084000, 430456000]
    md = sg.report(raw)
    assert coverage_text(raw["quality"]) in md and "3.98" in md and "不清算" in md
    for i, key in enumerate(("low", "base", "high")):
        row = raw["model"]["scenarios"][key]
        cash = (818168000 - (2-i)*13190000)/7977665660
        r = (.09, .07, .05)[i]
        exit_value = 2.13 * 7954479590 / 7977665660 * (.8 + .1*i)
        value = cash * (1-(1+r)**-3)/r + exit_value/(1+r)**3
        assert row["value_sgd"] == pytest.approx(value) and f"{value:.4f}" in md
        assert row["distribution_yield"] == pytest.approx(cash/2.22)
    evidence["quote"]["price"] *= 2
    other = sg.evaluate(evidence)["model"]["scenarios"]["base"]
    assert other["value_sgd"] == raw["model"]["scenarios"]["base"]["value_sgd"]
    assert other["distribution_yield"] == raw["model"]["scenarios"]["base"]["distribution_yield"]/2


@pytest.mark.parametrize("path,value", [
    ("payments", []), ("quote", None), ("quote.price", -1), ("quote.counter", "G3B"),
    ("quote.currency", "USD"), ("quote.unit", "lot"), ("quote.timezone", "UTC"),
    ("quote.observed", "2026-12-08T17:09:00+08:00"), ("quote.observed", "2026-12-14T17:09:00+08:00"),
    ("book.halves", []), ("book.group.nav", None), ("book.group.nav_sgd", 2.03),
    ("book.risk.leverage_incl_jv", None), ("book.risk.leverage_incl_jv", .374),
    ("book.risk.debt_bn", -10), ("book.risk.maturity_years", 0), ("book.risk.stressed_icr", .9),
    ("book.latest.issued", 7954479590), ("book.currency", "CNY"), ("book.dpu_unit", "SGD"),
    ("sources.quote.stale", True), ("sources.exchange.refresh_failed", True),
    ("sources.distributions.url", feed.URLS["quote"]), ("notice_ids", []),
])
def test_no_stale_prices_on_rejection(evidence, path, value):
    saved = sg.evaluate(evidence)
    e = saved["quality"]["evidence"]["inputs"]
    node = e
    *parents, field = path.split(".")
    for parent in parents:
        node = node[parent]
    if value is None:
        del node[field]
    else:
        node[field] = value
    result = sg.evaluate(e)
    assert result["quality"]["grade"] == "C" and result["quality"]["missing"]
    assert result["price"] is None and not result["model"] and result["valuation_basis"] == "unavailable"
    md = sg.report(saved)
    assert coverage_text(result["quality"]) in md and "1.8251" not in md and "退出款现值" not in md


def test_refresh_failure_replaces_successful_files(pages, tmp_path):
    md, out = tmp_path/"trust.md", tmp_path/"trust.json"
    args = ["report", feed.KEY, "--offline", "--out", str(md), "--json", str(out)]
    assert main(args) == 0 and "1.8251" in md.read_text(encoding="utf8")
    pages["quote"].refresh_failed = True
    assert main(args) == 0
    raw = json.loads(out.read_bytes())
    assert raw["quality"]["grade"] == "C" and not raw["model"]
    assert "1.8251" not in md.read_text(encoding="utf8") and "刷新失败" in raw["quality"]["reason"]


def test_no_domestic_residual(pages, tmp_path):
    out = tmp_path/"reit.json"
    assert main(["reit", feed.KEY, "--offline", "--json-out", str(out), "--residual-per-unit", "1"]) == 0
    raw = json.loads(out.read_bytes())
    assert raw["quality"]["grade"] == "C" and not raw["model"]


def test_manager_holder_disclosure_keeps_capital_notice_anchor(pages):
    notice = pages["notices"]
    title = ("Disclosure Of Interest/ Changes In Interest Of Substantial Shareholder(s)/ Unitholder(s)"
             " - Change In Interest Of Substantial Unitholder - Example Ltd")
    first = '<tr><td><a href="?id=123">' + title + '</a></td></tr>'
    notice.payload = first + notice.payload
    observed = feed.observe(Cache(offline=True))
    assert observed["holder_notices"][0]["title"] == title
    assert observed["notice_ids"][-1] == "2635852"
    notice.payload = notice.payload.replace(title, "Issue of New Units")
    assert "公告列表变动" in feed.observe(Cache(offline=True))["failure"]


def test_sgx_directory_and_payment_replacements(pages, monkeypatch):
    rows, bodies = [], {}
    for key in feed.SG_NOTICES + [k for group in feed.SG_PAID for k in group] + sorted(feed.SUPERSEDED):
        release = key in feed.SG_NOTICES
        day = "11-23" if release else "08-12" if key in feed.SG_PAID[0] else "04-30"
        url = f"https://links.sgx.com/1.0.0/corporate-announcements/{key}/" + "a"*64
        rows.append(dict(document_id=key, url=url, published_at=f"2026-{day}T07:08:00+08:00",
                         title="Announcement", isin="SG1M51904654", type="General" if release else "Capital Distribution"))
        if release or key in feed.SUPERSEDED:
            continue
        i = int(key in feed.SG_PAID[1])
        j = feed.SG_PAID[i].index(key)
        amount = (("0.0005", "0.0019", "0.018"), ("0.0006", "0.0027", "0.0365"))[i][j]
        values = {
            "Security": "CAPITALAND INTEGRATED COMM TR - SG1M51904654 - C38U",
            "status": ("New", "Replacement")[i],
            "Payment Type": ("Tax Not Applicable", "Tax Exempted", "Payment Rate in Gross")[j],
            "Gross Rate Status": "Actual Rate",
            "Dividend/ Distribution Period": ("29/04/2026 TO 30/06/2026", "01/01/2026 TO 28/04/2026")[i],
            "Ex Date": ("19/08/2026", "27/04/2026")[i],
            "Pay Date": ("25/09/2026", "08/06/2026")[i], "Gross Rate (Per Share)": "SGD "+amount,
        }
        html = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in values.items())
        bodies[url] = CachedResponse(url, "2026-12-13T05:00:00+00:00", 200, html, False, "a"*64)
    data = dict(symbol=feed.KEY, start="2026-04-01", retrieved="2026-12-13T14:50:00+08:00", rows=rows)
    monkeypatch.setenv("XBORDER_SGX_DISCLOSURES", json.dumps(data))
    bodies.update({pages[k].url: pages[k] for k in ("quote", "exchange")})
    monkeypatch.setattr(Cache, "get_text", lambda self, url: bodies[url])

    def run():
        return sg.evaluate(feed.observe(Cache(offline=True)))

    result = run()
    assert result["status"] == "ok" and "六份分派原文" in sg.report(result)
    response = bodies[rows[3]["url"]]
    response.payload = response.payload.replace("0.0005", "0.0006")
    assert run()["price"] is None
    response.payload = response.payload.replace("0.0006", "0.0005")
    for change in (dict(symbol="G3B.SI"), dict(retrieved="2026-12-12T21:50:00+08:00")):
        monkeypatch.setenv("XBORDER_SGX_DISCLOSURES", json.dumps({**data, **change}))
        assert "SGX 公告窗口" in run()["quality"]["reason"]
    new = dict(rows[0], document_id="A"*16, title=feed.HOLDER+"Fund",
               url=rows[0]["url"].replace(rows[0]["document_id"], "A"*16))
    rows.insert(0, new)
    monkeypatch.setenv("XBORDER_SGX_DISCLOSURES", json.dumps(data))
    assert run()["status"] == "ok"
    new["title"] = "Issue of new units"
    monkeypatch.setenv("XBORDER_SGX_DISCLOSURES", json.dumps(data))
    assert "SGX 公告列表变动" in run()["quality"]["reason"]
    rows.pop(0)
    rows.pop(3)
    monkeypatch.setenv("XBORDER_SGX_DISCLOSURES", json.dumps(data))
    assert "SGX 分派变动" in run()["quality"]["reason"]
