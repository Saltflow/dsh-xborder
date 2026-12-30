"""C38U trust units. Reviewed filings plus on-demand SGX and manager checks."""
from copy import deepcopy
from datetime import datetime
from math import isfinite
import re
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from ..cache import DataUnavailable
from ..models import Company
from .sg_close import supplied

KEY = "C38U.SI"
NAME = "CapitaLand Integrated Commercial Trust"
ZONE = ZoneInfo("Asia/Singapore")
ROOT = "https://investor.cict.com.sg/"
SGX = "https://links.sgx.com/1.0.0/corporate-announcements/3PQVW1J3DJO49A76/"
URLS = dict(exchange=SGX, quote=ROOT+"stock_fundamentals.html",
            distributions=ROOT+"distribution_history.html", notices=ROOT+"newsroom.html")


def filing(file, published, pages, sha):
    return dict(url=ROOT+"newsroom/"+file, published=published, pages=pages, sha256=sha, retrieved="2026-12-13")


# Distribution statement (not payment-date totals). All monetary aggregates in SGD thousands unless tagged.
BOOK = dict(
    currency="SGD", unit="trust_unit", amounts="SGD thousands", dpu_unit="SG cents",
    halves=[
        dict(start="2025-07-01", end="2025-12-31", cents=5.96, distributed=448985, capital=13205,
             fee_units_expense=26696, source=filing("20260206_064017_C38U_KN5ZUWQ0VSM6WVM8.2.pdf",
             "2026-02-06", [7, 8, 36], "07cb2f43cad3c2e12fd5e6f1b4f5d620feb744102ebdfdd4899446edea33094c")),
        dict(start="2026-01-01", end="2026-06-30", cents=6.02, distributed=466669, capital=8874,
             fee_units_expense=27339, source=filing("2_CICT_1H_2026_Financial_Results.pdf",
             "2026-08-12", [5, 7, 8, 23, 30], "a3359eec9c4a18d5d21a2b6162f861a5266dc9eee2ab14d4e0dd6a30f7f2bdf8")),
    ],
    group=dict(as_of="2026-06-30", assets=28196810, nav=17099867, issued=7954479590,
               nav_sgd=2.15, ex_distribution_sgd=2.13, npi=630488, source="halves[1]"),
    september=dict(as_of="2026-09-11", acquisition=16520523, management=3048441, issued=7974048554,
                   source=filing("20260911_172107_C38U_DJ7LX3MXFI00H4G0.1.pdf", "2026-09-11", [1, 2],
                   "522b79f3541b26a82f8cd0d615e4720f969051d3ff27cbabf7c7037b11af0032")),
    latest=dict(as_of="2026-11-23", management=3617106, issued=7977665660,
                source=filing("CICT_PaymentOfMgtFeesInUnits_3Q2026.pdf", "2026-11-23", [1],
                "58efd1ec8a01f349d4d7a384cc8fed780a084b2f2f4d10a5902d43c123a05b32")),
    risk=dict(as_of="2026-09-30", leverage_incl_jv=.397, debt_bn=11.1, debt_incl_jv_bn=11.9,
              fixed=.76, cost=.028, icr=3.8, stressed_icr=2.9, maturity_years=4.2,
              maturities_incl_jv_m={"2026": 201, "2027": 417, "2028": 2137},
              floating_cost_100bp_m=26.38, dpu_loss_cents=.33, occupancy=.961, wale=3.1,
              q3_npi_m=334.9, nine_month_npi_m=965.4,
              source=filing("20261029_070044_C38U_3PQVW1J3DJO49A76.1.pdf", "2026-10-29", [5, 9, 11, 12, 14],
              "6d83856e40026d5b91fc2cf570514c7b9f965e0d27fcebe69ee7a492a522bdb1")),
)


def company():
    identity = dict(issuer_id="SG1M51904654", canonical_name=NAME, instrument_type="reit",
                    listing=dict(ticker=KEY, counter="C38U", exchange="SGX", quote_currency="SGD", unit="trust_unit"),
                    source_notes=dict(identity_sources=SGX, published="2026-10-29", reviewed="2026-12-13"))
    return Company(key=KEY, name=NAME, name_en=NAME, market="SG", exchange="SGX", sector="reit",
                   subsector="commercial", financial_currency="SGD", price_currency="SGD", yahoo=KEY,
                   fiscal_year_end="12-31", instrument_type="reit", description="凯德综合商业信托，SGD/单位",
                   identity_metadata=identity)


def require(condition, reason):
    if not condition:
        raise DataUnavailable(reason)


def page(cache, inputs, key):
    url = URLS[key]
    response = cache.get_text(url)
    inputs["sources"][key] = dict(url=response.url, sha256=response.sha256, retrieved=response.retrieved_at,
                                 stale=response.stale, refresh_failed=response.refresh_failed)
    require(response.url == url and response.status == 200 and not response.stale and not response.refresh_failed,
            f"{key} 来源不符、过期或刷新失败，拒绝使用旧记录")
    return BeautifulSoup(response.payload, "html.parser")


def quote(html):
    def field(key):
        cell, = html.select(f'td[headers="{key}"]')
        return cell.get_text(strip=True)

    require(NAME in html.title.get_text(), "管理人报价页名称冲突")
    stamp, = re.findall(r"Updated:\s*(\d{1,2} [A-Za-z]{3} \d{4} \d\d:\d\d)", " ".join(html.stripped_strings))
    day, month, year, hm = stamp.split()
    number = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split().index(month) + 1
    when = datetime.fromisoformat(f"{year}-{number:02}-{int(day):02}T{hm}").replace(tzinfo=ZONE)
    price = float(field("LastDone"))
    require(isfinite(price) and price > 0, "管理人报价非正或无效")
    return dict(counter=field("SgxSymbol"), currency=field("Currency"), unit="trust_unit",
                price=price, observed=when.isoformat(), timezone="Asia/Singapore")


def observe(cache):
    e = dict(identity=company().identity_metadata, book=deepcopy(BOOK), sources={},
             checked_at=datetime.now(ZONE).isoformat(timespec="seconds"))
    try:
        sgx = " ".join(page(cache, e, "exchange").stripped_strings)
        require("CAPITALAND INTEGRATED COMM TR - SG1M51904654 - C38U" in sgx
                and NAME.upper()+" MANAGEMENT LIMITED" in sgx and "SG261029OTHROTHU" in sgx, "SGX 信托柜台冲突")
        receipt = supplied(KEY)
        if receipt:
            e["sgx_close"] = receipt
            e["quote"] = dict(counter="C38U", currency="SGD", unit="trust_unit", timezone="Asia/Singapore",
                              price=receipt["row"]["close"], observed=receipt["cutoff"])
            e["sources"]["quote"] = dict(stale=False, refresh_failed=False,
                                         **{k: receipt[k] for k in ("url", "retrieved", "sha256")})
        else:
            e["quote"] = quote(page(cache, e, "quote"))
        notice = page(cache, e, "notices")
        links, holdings = [], []
        for a in notice.select("tr a[href]"):
            title = " ".join(a.stripped_strings)
            key = a["href"].split("id=")[-1]
            if title.startswith("Disclosure Of Interest/ Changes In Interest Of Substantial Shareholder(s)/ Unitholder(s) - Change In Interest Of Substantial Unitholder - "):
                holdings.append(dict(id=key, title=title))
                continue
            links.append(key)
            if len(links) == 3:
                break
        if holdings:
            e["holder_notices"] = holdings
        require(links == ["2635853", "2635849", "2635852"], "公告列表变动，须重核单位、资产与分派")
        e["notice_ids"] = links
        rows = [" ".join(row.stripped_strings) for row in page(cache, e, "distributions").select("tr")]
        i = rows.index("Year Period Ex-Date Payment Date Distribution per Unit (Cents)")
        e["payments"] = rows[i+1:i+3]
    except (DataUnavailable, KeyError, ValueError, TypeError, AttributeError, IndexError) as exc:
        e["failure"] = f"SGX 或管理人资料核验失败，暂停估值。{exc}"
    return e
