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


# TEK scheduled equity sample (2026-12-28): snapshot for screening, not a
# simultaneous execution. Each source clock must independently fit the window.
MAX_AGE = timedelta(minutes=20)


def check_book(leg, fields, reference, received):
    # Retain even rejected levels as raw strings. Only validated legs get bid/ask.
    leg["book"] = dict(last=fields[2], bid=fields[22], ask=fields[20],
                       bid_size=fields[23], ask_size=fields[21])
    try:
        stamp = datetime.strptime(fields[32], "%Y-%m-%d %H:%M:%S").replace(tzinfo=CN)
    except ValueError as exc:
        raise ValueError("盘口时间格式无效") from exc
    age = received - stamp
    leg.update(age_seconds=age.total_seconds(), offset_seconds=int((stamp-reference).total_seconds()))
    require(stamp.date() == reference.date(), "非当日盘口")
    require(stamp <= received, "盘口晚于采样")
    require(stamp.time() == time(15) or session(stamp) == "intraday", "非交易时段盘口")
    require(age <= MAX_AGE, "盘口超过有效期")
    lots = [int(fields[23]), int(fields[21])]
    require(min(lots) >= 1, "双边深度不足一张")
    bid, ask = positive(fields[22]), positive(fields[20])
    require(bid <= ask, "买卖价倒挂")
    leg.update(close=positive(fields[2]), bid=bid, ask=ask, lots=lots)


def quote_note(out, codes):
    rows = [x for x in out["chain"] if x["code"] in codes and "lots" in x]
    return "；".join(f"{x['code']} {x['stamp'][11:]}（相对ETF {x['offset_seconds']:+d}秒，"
                     f"买一/卖一 {x['lots'][0]}/{x['lots'][1]}张）" for x in rows)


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
    stamp = datetime.strptime(day + " " + fields[31], "%Y-%m-%d %H:%M:%S").replace(tzinfo=CN)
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
