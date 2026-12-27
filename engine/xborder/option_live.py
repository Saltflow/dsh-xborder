"""On-demand SSE sampling. No poller and no substitution of prior-day quotes."""

import re
from datetime import datetime, time, timedelta, timezone

from .option_market import positive, require, sessions

CN = timezone(timedelta(hours=8))


def session(now):
    t = now.astimezone(CN).time()
    if time(9, 30) <= t <= time(11, 30) or time(13) <= t < time(15):
        return "intraday"
    if t >= time(15):
        return "close"
    raise ValueError("当前不在交易或收盘采样时段")


# TEK shared quote policy (MAX_LIVE_QUOTE_AGE_SECONDS). Also enforce at the
# ingestion boundary for standalone requests; no stale-to-close substitution.
MAX_AGE = timedelta(seconds=120)


def prepare(m, sampling):
    now = datetime.now(CN)
    day = now.date()
    require(
        sampling in ("intraday", "close")
        and sampling == session(now)
        and sessions(day, day) == [str(day)],
        "采样时段或交易日不符",
    )
    if sampling == "close":
        require(m.today == day, "当日收盘尚未就绪")
    else:
        require(
            m.today < day and sessions(m.today, day) == [str(m.today), str(day)],
            "上一完整交易日未核实",
        )
        m.live_day = day


def listed(m, ids):
    """Previous completed inventory plus today's exchange changes, never today's EOD table."""
    day = str(m.live_day)
    result = dict(ids)
    for adjusted in (True, False):
        for code, row in m.changes(day, adjusted).items():
            require(
                re.fullmatch(r"1[0-9]{7}", code)
                and row["name"].startswith(m.symbol)
                and row["effective"] == day,
                "当日合约身份冲突",
            )
            if row["name"][11] == "M":
                require(row["unit"] == 10000, "标准合约单位冲突")
            result[code] = row["name"]
    return result


def spot_quote(raw, symbol, day, at):
    rows = re.findall(r"var hq_str_sh" + symbol + r'="([^"]*)"', raw)
    require(len(rows) == 1, "缺同批 ETF 行情或标的重复")
    fields = rows[0].split(",")
    require(
        len(fields) >= 33 and fields[30] == day and fields[32] == "00",
        "ETF 停牌、交易日或状态冲突",
    )
    stamp = datetime.fromisoformat(day + " " + fields[31]).replace(tzinfo=CN)
    require(
        session(stamp) == session(at) == "intraday"
        and stamp <= at
        and stamp.date() == at.date()
        and at - stamp <= MAX_AGE,
        "ETF 盘口时间无效",
    )
    require(
        positive(fields[6]) <= positive(fields[7]) and positive(fields[8]),
        "ETF 盘口无效",
    )
    return dict(
        spot=positive(fields[3]),
        quote_time=stamp.isoformat(),
        observed_at=at.isoformat(),
        source="新浪同批 ETF 与期权盘口",
        max_age_seconds=MAX_AGE.seconds,
    )
