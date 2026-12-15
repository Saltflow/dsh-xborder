"""SEC cover excerpts are real. Annual inputs and quotes below are test data."""
import hashlib
import json
from datetime import date
from pathlib import Path

import pytest
from xborder.cache import Cache
from xborder.config import Settings
from xborder.export import ExportRequest, export
from xborder.providers.brk_cover import CIK, FIELD, CONVERSION, parse_cover
from xborder.providers.sec import SEC_FACTS
from xborder.providers.us import SEC_LIST, SEC_SUBMISSIONS, resolve_us
from xborder.providers.yahoo import Chart, YahooProvider
from xborder.repository import ResearchRepository

FIXTURES = Path(__file__).parent / "fixtures"
Q = (FIXTURES / "brka-20260930.htm").read_bytes()
K = (FIXTURES / "brka-20251231.htm").read_bytes()
URL = "https://www.sec.gov/Archives/edgar/data/1067983/000119312526452412/brka-20260930.htm"
# The fixture contains only the cover. Supply synthetic note facts in memory.
NOTE = f"""
<xbrli:context id="ratio-b"><xbrli:entity><xbrli:identifier>{CIK}</xbrli:identifier>
<xbrli:segment><xbrldi:explicitMember dimension="us-gaap:StatementClassOfStockAxis">us-gaap:CommonClassBMember</xbrldi:explicitMember>
</xbrli:segment></xbrli:entity><xbrli:period><xbrli:instant>2026-09-30</xbrli:instant></xbrli:period></xbrli:context>
<p>Note 18. Common stock</p><p>Class B common stock possesses dividend and distribution rights
equal to one-fifteen-hundredth (1/1,500) of such rights of Class A common stock.</p>
<ix:nonFraction name="{CONVERSION}" contextRef="ratio-b" decimals="INF"
format="ixt:num-dot-decimal" unitRef="U_shares">1,500</ix:nonFraction>"""
DOCUMENT = Q.decode().replace("</html>", NOTE + "</html>")


@pytest.mark.parametrize("body,form,period,observed,a,b", [
    (Q, "10-Q", "2026-09-30", "2026-10-28", 480476, 1403805594),
    (K, "10-K", "2025-12-31", "2026-01-31", 511820, 1389605139),
], ids=["10-Q-20260930", "10-K-20251231"])
def test_sec_cover(body, form, period, observed, a, b):
    parsed = parse_cover(body, form, period)
    assert parsed["classes"] == {"A": a, "B": b}
    assert parsed["record_period"] == observed
    assert parsed["raw_lines"]["B"].endswith(f"{b:,} shares")


@pytest.mark.parametrize("old,new", [
    (FIELD, "us-gaap:WeightedAverageNumberOfSharesOutstandingBasic"),
    ("Class B &#8212;", "A+B total"),
    ("Class B &#8212;", "Class B equivalent"),
    ("Class B &#8212;", ""),
    ("CommonClassBMember", "CommonClassAMember"),
    ("2026-10-28", ""),
    ("October 28", "October 27"),
    ("BRK.B", "BRK.A"),
    ("New York Stock Exchange", "Nasdaq"),
    ("xbrli:shares", "iso4217:USD"),
    ('decimals="INF"', 'decimals="INF" scale="3"'),
    ('decimals="INF"', 'decimals="INF" sign="-"'),
])
def test_reject_other_bases(old, new):
    with pytest.raises(ValueError):
        parse_cover(Q.replace(old.encode(), new.encode()), "10-Q", "2026-09-30")


@pytest.fixture
def source(tmp_path, monkeypatch):
    monkeypatch.setattr("xborder.cache.CACHE_DIR", tmp_path / "cache")
    cache = Cache(offline=True)

    def seed(url, data):
        text = isinstance(data, str)
        cache._write(cache._key(url, None) + ("-text" if text else ""), url, None,
                     {"text": data} if text else data)

    seed(SEC_LIST, dict(fields=["cik", "name", "ticker", "exchange"],
                        data=[[int(CIK), "Berkshire", "BRK-B", "NYSE"]]))
    recent = dict(form=["10-K", "10-Q"], reportDate=["2025-12-31", "2026-09-30"],
                  accessionNumber=["0001193125-26-083899", "0001193125-26-452412"],
                  filingDate=["2026-03-02", "2026-11-09"],
                  primaryDocument=["brka-20251231.htm", "brka-20260930.htm"])
    seed(SEC_SUBMISSIONS.format(cik=CIK), dict(cik=CIK, sic="6331", fiscalYearEnd="1231",
         sicDescription="Fire Insurance", tickers=["BRK-B"], exchanges=["NYSE"], filings=dict(recent=recent)))
    seed("https://stockanalysis.com/stocks/brk-b/company/", "<p>Currency is USD</p><table>" +
         "".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in {
             "Ticker Symbol": "BRK.B", "Share Class": "Class B Shares", "CIK Code": CIK,
             "Exchange": "NYSE", "Reporting Currency": "USD"}.items()) + "</table>")
    seed(URL, DOCUMENT)
    seed(URL.replace("452412", "083899").replace("20260930", "20251231"), K.decode())
    weighted = "WeightedAverageNumberOfSharesOutstandingBasic"
    values = {"Revenues": 300, "NetIncomeLoss": 30, "StockholdersEquity": 260,
              "CashAndCashEquivalentsAtCarryingValue": 50, "NetCashProvidedByUsedInOperatingActivities": 40,
              "PaymentsToAcquirePropertyPlantAndEquipment": 10, weighted: .001, "EarningsPerShareBasic": 1e-8}
    facts = {tag: dict(units={("shares" if tag == weighted else "USD/shares" if "PerShare" in tag else "USD"):
             [dict(form="10-K", fp="FY", end=f"{y}-12-31", filed=f"{y+1}-03-01", val=v*1e9)
              for y in range(2019, 2026)]}) for tag, v in values.items()}
    seed(SEC_FACTS.format(cik=CIK), dict(cik=int(CIK), facts={"us-gaap": facts}))
    chart = Chart("BRK-B", "USD", 500., date(2026, 12, 11), [])
    monkeypatch.setattr(YahooProvider, "chart", lambda *a, **kw: chart)
    return seed, chart


def publish_stock_snapshot(path):
    """Exercise the unchanged v1 projector with the original synthetic stock inputs."""
    from xborder import __version__
    from xborder.autoprovider import resolve_target
    from xborder.cli import _bundle_json
    from xborder.export import project_envelope
    from xborder.export_publish import publish_package
    from xborder.pipeline import build_bundle
    from xborder.report import render_report

    # The synthetic cover digest is not the verified 10-Q. Never fall back to
    # this ordinary stock snapshot when the default reference export fails.
    result = export(ExportRequest("BRK-B", path / "envelope.json", path / "report.md", offline=True))
    assert result.exit_code == 1 and not result.receipt["published"] and not path.exists()
    settings = Settings(offline=True)
    company, peers = resolve_target("BRK-B", settings)
    bundle = build_bundle(company, settings, auto_peers=peers)
    raw = json.dumps(_bundle_json(bundle), ensure_ascii=False, allow_nan=False).encode()
    md = render_report(bundle).encode()
    envelope = project_envelope(json.loads(raw), markdown=md, raw_bytes=raw,
                                markdown_path="report.md", raw_path="bundle.json", producer_version=__version__)
    assert envelope["schema"] == "xborder.export/1"
    publish_package(envelope, markdown=md, raw=raw, json_path=path / "envelope.json", out_path=path / "report.md")
    return envelope["stock"]


def test_export(tmp_path, source):
    tmp_path = tmp_path / "package"
    assert "base" in publish_stock_snapshot(tmp_path)["scenarios"]
    envelope = json.loads((tmp_path / "envelope.json").read_bytes())
    assert envelope["stock"]["scenarios"]["base"]["buy_price_quote"] > 0
    raw = json.loads((tmp_path / "bundle.json").read_bytes())
    target = raw["target"]
    basis = target["share_basis"]
    assert basis["selected_value"] == target["current_shares"] == 2124519594
    assert basis["selected_observation"]["authority"] == "reported_input"
    evidence = basis["current"]["evidence"]
    assert evidence["accession"] == "0001193125-26-452412"
    assert evidence["form"] == "10-Q" and evidence["filed"] == "2026-11-09"
    assert evidence["period"] == "2026-09-30" and evidence["record_period"] == "2026-10-28"
    assert evidence["url"] == URL and evidence["sha256"] == hashlib.sha256(DOCUMENT.encode()).hexdigest()
    assert evidence["classes"] == {"A": 480476, "B": 1403805594}
    ratio = evidence["ratio"]
    assert ratio["source"] == URL and ratio["note"] == 18 and ratio["effective_from"] == "2010-01-21"
    assert ratio["conversion_b_per_a"] == ratio["distribution_b_per_a"] == 1500
    assert evidence["per_share_factor"] == 1403805594 / 2124519594
    assert round((1 - evidence["per_share_factor"]) * 100, 2) == 33.92
    assert evidence["companyfacts"]["weighted_average"][0]["observation"]["val"] == 1e6
    report = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "| SEC 双类股折算 |" in report and "未分摊 A 股权益" not in report
    text = next(c["user_text"] for c in envelope["caveats"] if c["code"] == "A02")
    assert text == next(c["user_text"] for c in raw["caveats"] if c["code"] == "A02")
    for token in ("Class A 480,476", "Class B 1,403,805,594", "1 A = 1,500 B", "2,124,519,594",
                  "投票权比例不用于估值", "附注 18", "SEC 10-Q", "2026-10-28", "33.92%"):
        assert token in text and token in report
    assert "仅除" not in text and "可能高估" not in text


def test_missing_b_never_uses_prior_filing_or_weighted_average(tmp_path, source):
    tmp_path = tmp_path / "package"
    seed, _ = source
    prefix, _, suffix = DOCUMENT.rpartition(FIELD)
    seed(URL, prefix + "us-gaap:WeightedAverageNumberOfSharesOutstandingBasic" + suffix)
    assert "base" not in publish_stock_snapshot(tmp_path)["scenarios"]
    raw = json.loads((tmp_path / "bundle.json").read_bytes())
    assert raw["target"]["share_basis"]["selected_value"] is None and raw["valuations"] == {}
    assert "封面核验失败" in (tmp_path / "report.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("case", ["class", "currency", "exchange", "issuer", "future", "expired",
                                  "stale", "refresh_failed", "missing_cover"])
def test_reject_unverified_current_shares(case, source, monkeypatch):
    seed, chart = source
    repo = ResearchRepository(Settings(offline=True))
    company = resolve_us("BRK.B", repo.cache)
    identity = company.identity_metadata
    if case == "class":
        identity["listing"]["share_class"] = "Class A Shares"
    elif case == "currency":
        chart.currency = "CAD"
    elif case == "exchange":
        identity["listing"]["exchange"] = "Nasdaq"
    elif case == "issuer":
        seed(URL, DOCUMENT.replace(CIK, "0000000001"))
    elif case == "future":
        chart.current_date = date(2026, 11, 8)
    elif case == "expired":
        chart.current_date = date(2026, 12, 13)
    elif case == "missing_cover":
        seed(URL, "<html/>")
    else:
        cover = repo.cache.get_text(URL)
        setattr(cover, case, True)
        monkeypatch.setattr(repo.cache, "get_text", lambda *a, **kw: cover)
    history = repo.load_company(company)
    assert history.current_shares is history.valuation_shares is None
    evidence = json.loads(history.source_notes["current_shares_evidence"])
    assert evidence["status"] == "rejected" and "已暂停估价" in evidence["disclosure"]


@pytest.mark.parametrize("old,new", [
    (FIELD, "missing-a"), ("2026-10-28", "2026-10-27"), (CONVERSION, "missing-ratio"),
    ("1/1,500", "1/10,000"), (">1,500<", ">10,000<"), ("1/1,500", "unknown"),
    ("<xbrli:instant>2026-09-30", "<xbrli:instant>2025-09-30"),
    ('contextRef="ratio-b"', 'contextRef="ratio-b" xsi:nil="true"'),
])
def test_invalid_equivalence_cannot_reuse_annual_shares(source, old, new):
    seed, _ = source
    seed(URL, DOCUMENT.replace(old, new, 1))
    repo = ResearchRepository(Settings(offline=True))
    history = repo.load_company(resolve_us("BRK.B", repo.cache))
    history.latest.shares = 1403805594
    history.latest.sources["shares"] = "SEC 10-K"
    assert history.current_shares is history.valuation_shares is None


def test_replay_verifies_version_and_economic_rights(source):
    from xborder.pipeline import build_bundle
    from xborder.cli import _bundle_json
    from xborder.workbench import calculate, make_snapshot, restore
    _, chart = source
    chart.current_date = date(2026, 12, 12)  # 45 days inclusive
    bundle = build_bundle(resolve_us("BRK.B", Cache(offline=True)), Settings(offline=True))
    request = _bundle_json(bundle)["workbench"]["recipe"]
    replay = calculate(request)
    assert replay.target.valuation_shares == 2124519594
    assert replay.workbench["prices"] == bundle.workbench["prices"]
    with pytest.raises(ValueError, match="模型版本不匹配"):
        calculate(dict(request, model_version="f4b0c06a44113ed7"))
    saved = restore(request["snapshot"])
    notes = saved.target.source_notes
    evidence = json.loads(notes["current_shares_evidence"])
    del evidence["ratio"]
    notes["current_shares_evidence"] = json.dumps(evidence)
    with pytest.raises(ValueError, match="等价股本"):
        calculate(dict(request, snapshot=make_snapshot(saved)))


def test_old_cover_and_wrong_but_matching_ratios_rejected(source):
    seed, _ = source
    repo = ResearchRepository(Settings(offline=True))
    company = resolve_us("BRK.B", repo.cache)
    for document in (K.decode(), DOCUMENT.replace("1,500", "1,600")):
        seed(URL, document)
        history = repo.load_company(company)
        assert history.current_shares is history.valuation_shares is None
        assert "已暂停估价" in json.loads(history.source_notes["current_shares_evidence"])["disclosure"]
