"""Dated diluted EPS basis for the three transfers in 588510's Q3 holdings."""
from .etf_series import require


def filing(notice, digest, page):
    return dict(url=f"https://pdf.dfcfw.com/pdf/H2_{notice}_1.pdf", sha256=digest, page=page)


# Prior-year diluted EPS as filed, current interim and its already restated comparative.
ACTIONS = {
    "688256": dict(
        ex="2026-05-08", factor=1.49, prior=[], published="2026-04-29",
        url="https://static.cninfo.com.cn/finalpage/2026-04-29/1225239047.PDF",
        sha256="4ef54c868160aeadf02142319302882a429fb912b0fffbd0bdaba7d2790bd736",
        annual=filing("AN202603121820526132",
                      "e9360bfb6ad2d66ce7b65da15f8fa2fcdda9fde526e2a76dba3964327507f4ab", 9),
        interim=filing("AN202608071827759243",
                       "eda895e90e5bbc9976bce9e949b6d0e9aabdc33343c26dfa8b6aed0ed2e4a4b0", 8),
        fy=4.88, current=3.65, restated=1.67),
    "300502": dict(
        ex="2026-06-11", factor=1.4, prior=[["2025-05-28", 1.4]], published="2026-06-04",
        url="https://static.cninfo.com.cn/finalpage/2026-06-04/1225351859.PDF",
        sha256="bc589a6d4467409f84cc106d17022e5fd4c8633f0c3cb2080e9f98264390029d",
        annual=filing("AN202604231821517547",
                      "3432905a431a8254c2274c2188269e94cfc5a69e92c7d34332a5a3a7da8b15b6", 7),
        interim=filing("AN202608240006746577",
                       "bc164fb2026947ef377e0f242cb80566b30afcb06d202e47b20222fd45c93d3e", 7),
        fy=9.57, current=5.39, restated=2.83),
    "300857": dict(
        ex="2026-04-22", factor=1.4, prior=[["2025-05-12", 1.4]], published="2026-04-15",
        url="https://disc.static.szse.cn/disc/disk03/finalpage/2026-04-15/68772392-c848-4901-a029-1921e96357e1.PDF",
        sha256="6a3d72ab1ccbca50ed4c7042db00e085d06e7c12f5a4553118930bc731585e14",
        annual=filing("AN202603161820584715",
                      "3907f13dc343b95958d646826adcad966e760f55913ba88591ad1aa3e264696a", 12),
        interim=filing("AN202608270006754984",
                       "c2ba6158df416fa4b380a2226e2b8799c2f0363744bc835dc4909df20773a9d8", 11),
        fy=3.38, current=3.8, restated=.9),
}


def restate(row):
    """Only FY25 predates the transfer. Both interim numbers use the new share basis."""
    a = ACTIONS[row["code"]]
    events = a["prior"] + [[a["ex"], a["factor"]]]
    require(row["splits"] == [d for d, _ in events] and row.get("split_events") == events,
            "拆送股日期或比例与公告冲突")
    require([x["diluted_eps"] for x in row["periods"]] == [a["current"], a["fy"], a["restated"]],
            "年报稀释 EPS 或中报追溯比较数不符，拒绝重复复权")
    interim, annual, _ = row["periods"]
    require(annual["published"] < a["ex"] <= interim["end"] < interim["published"],
            "年报、除权与中报时点冲突")
    return dict(**a, retrieved="2026-12-13", adjusted_fy=a["fy"]/a["factor"],
                basis="仅将原年报稀释 EPS 按流通股转增比例折算一次，半年报同期已追溯，不重复调整")
