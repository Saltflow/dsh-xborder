"""Look-through valuation history for A-share ETFs.

ETFs have no company financial statements.  This provider maps an ETF code to
its tracked index, then reads seven complete years of index close / PE / PB /
ROE history from the public Jiucaishuo index-data API.  Valuation scenarios are
built from the index's own historical distribution (lowest 2 years, middle 3
years, highest 2 years) and keep earnings growth separate from multiple
re-rating; a single current PE is never treated as the whole valuation.
"""

from __future__ import annotations

import logging
import time
from datetime import date, timedelta
from statistics import mean, median
from typing import Any

import requests
from bs4 import BeautifulSoup

from ..cache import Cache, DataUnavailable
from ..models import PERPETUAL_GROWTH

logger = logging.getLogger(__name__)

FUND_BASIC_URL = "https://fundmobapi.eastmoney.com/FundMNewApi/FundMNNBasicInformation"
FUND_F10_URL = "https://fundf10.eastmoney.com/jbgk_{code}.html"
INDEX_LIST_URL = "https://www.csindex.com.cn/csindex-home/exportExcel/indexAll/CH"
INDEX_DATA_URL = "https://pre.jiucaishuo.com/v4/open-ai/index-data"
GROUP_LIST_URL = "https://govip.jiucaishuo.com/indexvaluation/industry/group-list"
INDEX_LIST_PAYLOAD = {
    "sorter": {"sortField": "null", "sortOrder": None},
    "pager": {"pageNum": 1, "pageSize": 10},
    "indexFilter": {
        "ifCustomized": None,
        "ifTracked": None,
        "ifWeightCapped": None,
        "indexCompliance": None,
        "hotSpot": None,
        "indexClassify": None,
        "currency": None,
        "region": None,
        "indexSeries": None,
        "undefined": None,
    },
}
_INDEX_ROWS: list[dict[str, Any]] | None = None
# Research assumption for a slower distribution-growth path (docs/llm/etf_20261113.md).
LOW_TERMINAL_GROWTH = 0.01
MIN_HISTORY_YEARS = 7
MIN_TRADING_DAYS = 60


def _find_column(columns: list[str], *needles: str) -> str | None:
    for column in columns:
        text = str(column)
        if any(needle in text for needle in needles):
            return column
    return None


def _to_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number <= 0 or number >= 1e6:
        return None
    return number


def yield_matches(record, observed, current):
    """Group update_time is for the whole list. Preserve it separately from the index day."""
    updated = record.get("yield_date")
    if updated == observed:
        return True
    if not observed or updated != current or observed >= current:
        return False
    # Group rows display truncated hundredths (e.g. 1.3558 -> 1.35).
    # Only use the new list as a proxy if both displayed multiples reconcile.
    from decimal import Decimal, InvalidOperation, ROUND_DOWN
    try:
        for field in ("pe", "pb"):
            v = Decimal(str(record["history_" + field]))
            if not v.is_finite() or v <= 0 or v.quantize(Decimal(".01"), rounding=ROUND_DOWN) != Decimal(str(record["list_" + field])):
                return False
    except (KeyError, InvalidOperation):
        return False
    return True


def yield_note(record, observed):
    if record.get("yield_date") == observed:
        return ""
    return (f"；列表更新 {record['yield_date']}，未逐只标日。列表 PE {record['list_pe']}、"
            f"PB {record['list_pb']} 与 {observed} 指数日线按列表精度核对，股息率作分派估算")


def paired_close(cache, target, metrics):
    """Keep index inputs synchronized over the close-to-publication interval."""
    from ..ah_quotes import KLINE, daily_close, exchange_calendar, kline_params, tencent_rows, tencent_symbol
    current = target.current_price_date
    observed = date.fromisoformat(metrics["as_of"])
    cal, _ = exchange_calendar("XSHG", current.year)
    # Only the immediately preceding session can still be awaiting today's update.
    if (cal.previous_session(str(current)).date() != observed or not yield_matches(metrics, str(observed), str(current))):
        raise DataUnavailable("基金收盘与指数数据未能按相邻交易日核对，暂停估值")
    symbol = tencent_symbol(target.company.key)
    r = cache.get_json(KLINE, params=kline_params(symbol, "day", 10))
    if r.stale or r.refresh_failed or not r.sha256:
        raise DataUnavailable("缺可核对的 ETF 同日收盘回执")
    rows = [(row[0], row[2]) for row in tencent_rows(r.payload, symbol, "day")]
    if daily_close(rows, current) != target.current_price:
        raise DataUnavailable("最新收盘与同源行情不符")
    price = daily_close(rows, observed)
    metrics["paired_close"] = dict(day=str(observed), price=price, quote_day=str(current),
                                   symbol=symbol, url=KLINE, sha256=r.sha256)
    return price


def _read_document(request, url, **kwargs):
    """One retry for transport interruption on read-only fund documents only."""
    try:
        return request(url, **kwargs)
    except (requests.Timeout, requests.ConnectionError):
        return request(url, **kwargs)


def verify_cni(code, index, name, session):
    """Match a current manager PCF to the CNI methodology, not a ticker allowlist."""
    import hashlib
    import io
    import re
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    manager = "https://fund.chinaamc.com/front/front/out/etf/tradeList"
    stage = "华夏申赎清单"
    try:
        response = _read_document(session.post, manager, data={"fundCode": code}, timeout=12)
        response.raise_for_status()
        doc = response.json()
        rows = doc["data"]["baseInfoContent"]
        values = {r["label"]: r["value"] for r in rows}
        stamp = date.fromisoformat(values["最新公告日期"])
        index = index or values["目标指数代码"]
        if not re.fullmatch(r"[0-9]{6}", index):
            raise ValueError("申赎清单指数代码无效")
        if (response.url != manager or doc["status"] != 1 or len(values) != len(rows)
                or values["基金代码"] != code or values["目标指数代码"] != index
                or values["基金管理公司名称"] != "华夏基金管理有限公司" or stamp > date.today()):
            raise ValueError("管理人申赎清单不符")
        stage = "国证编制方案"
        method = f"https://www.cnindex.com.cn/docs/gz_{index}.pdf"
        pdf = _read_document(session.get, method, timeout=45)
        pdf.raise_for_status()
        first = re.sub(r"\s+", "", PdfReader(io.BytesIO(pdf.content)).pages[0].extract_text())
        if (pdf.url != method or f"指数名称：{name}指数简称：" not in first
                or not re.search("指数代码：" + index + r"(?!\d)", first)):
            raise ValueError("指数编制方案不符")
        return dict(fund=code, index=index, name=name, published=stamp.isoformat(), reviewed=date.today().isoformat(),
                    fund_url=manager, index_url=method, fields=values,
                    hashes=[hashlib.sha256(r.content).hexdigest() for r in (response, pdf)])
    except (requests.RequestException, KeyError, TypeError, ValueError, IndexError, PyPdfError) as exc:
        return dict(error=f"{stage}核验失败（{type(exc).__name__}）")


class EtfProvider:
    """Resolve an ETF's tracked index and read its valuation history."""

    def __init__(self, cache: Cache):
        self.cache = cache

    # -- fund metadata -------------------------------------------------
    def fund_profile(self, code: str) -> dict[str, Any]:
        try:
            payload = self.cache.get_json(
                FUND_BASIC_URL,
                params={
                    "FCODE": code,
                    "deviceid": "Wap",
                    "plat": "Wap",
                    "product": "EFund",
                    "version": "2.0.0",
                },
                headers={"Referer": "https://fund.eastmoney.com/"},
            ).payload
            data = payload.get("Datas") if isinstance(payload, dict) else None
            reason = "基金接口缺少有效资料或代码"
        except DataUnavailable:
            data = None
            reason = "基金接口不可用"
        if isinstance(data, dict) and data.get("FCODE"):
            return data
        profile = self._fund_profile_html(code)
        return {**profile, "profile_fallback": dict(reason=reason, original=FUND_BASIC_URL,
                source=FUND_F10_URL.format(code=code), retrieved=date.today().isoformat(),
                affected=["跟踪指数身份", "三档估值", "覆盖评级"])}

    def _fund_profile_html(self, code: str) -> dict[str, Any]:
        if self.cache.offline:
            raise DataUnavailable(f"基金资料未缓存：{code}（离线模式）")
        response = _read_document(
            requests.get, FUND_F10_URL.format(code=code),
            headers={
                "User-Agent": "Mozilla/5.0",
                "Referer": "https://fund.eastmoney.com/",
            },
            timeout=30,
        )
        if response.status_code != 200 or not response.text:
            raise DataUnavailable(f"基金资料不可用：{code}")
        response.encoding = "utf-8"
        soup = BeautifulSoup(response.text, "lxml")

        def value(label: str) -> str:
            node = soup.find("th", string=lambda text: text and label in text)
            if node is None:
                return ""
            cell = node.find_next_sibling("td")
            return cell.get_text(strip=True) if cell is not None else ""

        from .etf_series import SERIES
        if any(key[:6] == code for key in SERIES):
            if not value("基金代码").startswith(code + "（主代码）") or not soup.title or f"({code})" not in soup.title.get_text():
                raise DataUnavailable(f"东方财富 F10 主代码与 {code} 无法核对")
        name = value("基金简称")
        fund_type = value("基金类型")
        tracking = value("跟踪标的")
        if not name:
            raise DataUnavailable(f"基金资料不可用：{code}")
        return {
            "FCODE": code,
            "SHORTNAME": name,
            "FTYPE": fund_type,
            "INDEXNAME": tracking,
            "TRACKINDEXNAME": tracking,
        }

    @staticmethod
    def _clean_index_name(name: str) -> str:
        text = str(name or "").strip()
        for token in ("指数", "全收益", "价格", "指", "（", "）", "(", ")", " ", "-", "—"):
            text = text.replace(token, "")
        return text

    def _index_list(self) -> list[dict[str, Any]]:
        global _INDEX_ROWS
        cached = getattr(self, "_index_rows", None)
        if cached is not None:
            return cached
        if _INDEX_ROWS is not None:
            self._index_rows = _INDEX_ROWS
            return _INDEX_ROWS
        if self.cache.offline:
            raise DataUnavailable("中证指数列表未缓存；离线模式无法解析跟踪指数代码")
        try:
            import pandas as pd
        except ImportError as exc:  # pragma: no cover - environment guard
            raise DataUnavailable(
                "ETF 指数代码映射需要 pandas/openpyxl；请安装 engine/requirements.txt"
            ) from exc

        response = requests.post(
            INDEX_LIST_URL,
            json=INDEX_LIST_PAYLOAD,
            headers={
                "Content-Type": "application/json;charset=UTF-8",
                "User-Agent": "Mozilla/5.0",
            },
            timeout=45,
        )
        if response.status_code != 200 or not response.content:
            raise DataUnavailable("中证指数列表不可用")
        try:
            from io import BytesIO

            frame = pd.read_excel(BytesIO(response.content))
        except Exception as exc:  # noqa: BLE001
            raise DataUnavailable("中证指数列表解析失败") from exc
        rows = [
            {
                "code": str(row.get("指数代码") or "").strip().zfill(6),
                "short": str(row.get("指数简称") or "").strip(),
                "full": str(row.get("指数全称") or "").strip(),
                "asset": str(row.get("资产类别") or "").strip(),
            }
            for _, row in frame.iterrows()
        ]
        self._index_rows = rows
        _INDEX_ROWS = rows
        return rows

    def _fund_splits(self, code: str) -> list[dict[str, Any]]:
        """Fund share splits from the F10 split/dividend page."""

        if self.cache.offline:
            return []
        try:
            from io import StringIO

            import pandas as pd

            response = requests.get(
                f"https://fundf10.eastmoney.com/fhsp_{code}.html",
                headers={
                    "User-Agent": "Mozilla/5.0",
                    "Referer": "https://fund.eastmoney.com/",
                },
                timeout=30,
            )
            if response.status_code != 200:
                return []
            response.encoding = "utf-8"
            tables = pd.read_html(StringIO(response.text))
        except Exception:  # noqa: BLE001 - optional split metadata
            return []
        for table in tables:
            columns = [str(column) for column in table.columns]
            date_col = next(
                (column for column in columns if "拆分折算日" in column), None
            )
            ratio_col = next(
                (column for column in columns if "比例" in column), None
            )
            if date_col is None or ratio_col is None:
                continue
            splits: list[dict[str, Any]] = []
            for _, row in table.iterrows():
                raw_date = str(row.get(date_col) or "").strip()
                raw_ratio = str(row.get(ratio_col) or "").strip()
                if not raw_date or "暂无" in raw_date:
                    continue
                ratio = None
                if ":" in raw_ratio:
                    try:
                        ratio = float(raw_ratio.split(":")[-1])
                    except ValueError:
                        ratio = None
                if ratio and ratio > 0:
                    splits.append({"date": raw_date, "ratio": ratio})
            return splits
        return []

    def _index_dividend_yield(self, index_code: str) -> float | None:
        """Current index dividend yield from the valuation list (fraction)."""

        target_code = self._funddb_code(index_code)
        headers = {
            "Content-Type": "application/json",
            "User-Agent": (
                "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) "
                "AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1"
            ),
        }
        # Query the publisher's style group first for Shenzhen/CNI. Only an exact code can match.
        groups = (9, 2, 1, 3, 5, 7) if target_code.endswith(".SZ") else (2, 1, 3, 9, 5, 7)
        for category in groups:
            for page in range(1, 11):
                try:
                    response = requests.post(
                        GROUP_LIST_URL,
                        json=dict(category=category, types=2, p=page, field="", order_by="", type="h5",
                                  version="2.5.9", authtoken="", ss="", act_time=int(time.time() * 1000)),
                        headers=headers, timeout=20,
                    )
                    data = response.json().get("data") or {}
                except Exception:  # noqa: BLE001 - best-effort public source
                    break
                rows = data.get("list") or []
                if not rows:
                    break
                for row in rows:
                    if str(row.get("gu_code") or "").strip().upper() != target_code:
                        continue
                    raw = str(row.get("gu_xilv") or "").strip().rstrip("%")
                    try:
                        value = float(raw) / 100.0
                    except ValueError:
                        continue
                    if 0.0 < value < 0.30:
                        self.yield_listing = dict(yield_date=data.get("update_time"), list_pe=row.get("gu_pe"), list_pb=row.get("gu_pb"))
                        return value
        return None

    def _funddb_lookup(self, tracking_name: str) -> tuple[str, str]:
        """Resolve non-CSI (SZSE/CNI) indexes through the valuation list."""

        target = self._clean_index_name(tracking_name)
        if self.cache.offline:
            raise DataUnavailable("离线模式无法解析非中证指数代码")
        headers = {
            "Content-Type": "application/json",
            "User-Agent": (
                "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) "
                "AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1"
            ),
        }
        best: tuple[str, str] | None = None
        for category in (2, 1, 3, 9, 5, 7):
            for page in range(1, 11):
                try:
                    response = requests.post(
                        GROUP_LIST_URL,
                        json={
                            "category": category,
                            "types": 2,
                            "p": page,
                            "field": "",
                            "order_by": "",
                            "type": "h5",
                            "version": "2.5.9",
                            "authtoken": "",
                            "ss": "",
                            "act_time": int(time.time() * 1000),
                        },
                        headers=headers,
                        timeout=20,
                    )
                    data = response.json().get("data") or {}
                except Exception:  # noqa: BLE001 - fallback source is best-effort
                    break
                rows = data.get("list") or []
                if not rows:
                    break
                for row in rows:
                    code = str(row.get("gu_code") or "").strip()
                    name = str(row.get("gu_name") or "").strip()
                    if not code or not name:
                        continue
                    cleaned = self._clean_index_name(name)
                    if cleaned == target:
                        digits = code.split(".")[0]
                        if digits.isdigit():
                            return digits.zfill(6), name
                    if (target in cleaned or cleaned in target) and best is None:
                        best = (code, name)
                if best is not None and page >= 1:
                    # A contains-match is kept only until an exact match is
                    # found; continue a little for exact names on later pages.
                    continue
        if best is not None:
            digits = best[0].split(".")[0]
            if digits.isdigit():
                return digits.zfill(6), best[1]
        raise DataUnavailable(f"指数估值列表未找到跟踪标的：{tracking_name}")

    def _resolve_index_code(self, tracking_name: str) -> tuple[str, str]:
        target = self._clean_index_name(tracking_name)
        if not target:
            raise DataUnavailable("ETF 跟踪标的为空")
        rows = self._index_list()
        exact = [
            row
            for row in rows
            if self._clean_index_name(row["full"]) == target
            or self._clean_index_name(row["short"]) == target
        ]
        candidates = exact or [
            row
            for row in rows
            if target in self._clean_index_name(row["full"])
            or self._clean_index_name(row["short"]) in target
        ]
        candidates = [row for row in candidates if row["code"].isdigit()]
        if not candidates:
            return self._funddb_lookup(tracking_name)
        stock = [row for row in candidates if row["asset"] == "股票"]
        pool = stock or candidates
        pool.sort(key=lambda row: (len(row["full"]), row["code"]))
        chosen = pool[0]
        return chosen["code"], chosen["full"] or chosen["short"]

    # -- index valuation history --------------------------------------
    @staticmethod
    def _funddb_code(index_code: str) -> str:
        code = index_code.upper()
        if code.startswith("399"):
            return f"{code}.SZ"
        if code.startswith(("930", "931", "932", "950")) or code.startswith("H"):
            return f"{code}.CSI"
        return f"{code}.SH"

    def _index_history(self, index_code: str, *, trace=None) -> list[dict[str, Any]]:
        """Seven years of daily close/PE/PB/ROE from Jiucaishuo."""

        if self.cache.offline:
            raise DataUnavailable("ETF 指数估值历史未缓存；离线模式不猜测历史 PE/PB")
        today = date.today()
        start = today - timedelta(days=365 * (MIN_HISTORY_YEARS + 2))
        response = requests.post(
            INDEX_DATA_URL,
            json={
                "code": trace["request_code"] if trace is not None else self._funddb_code(index_code),
                "start_time": start.isoformat(),
                "end_time": today.isoformat(),
            },
            headers={
                "User-Agent": "Mozilla/5.0",
                "Content-Type": "application/json",
                "Origin": "https://www.jiucaishuo.com",
                "Referer": "https://www.jiucaishuo.com/",
            },
            timeout=45,
        )
        if response.status_code != 200:
            raise DataUnavailable(f"指数历史估值接口不可用：{index_code}")
        payload = response.json()
        table = payload.get("data") if isinstance(payload, dict) else None
        if trace is not None:
            import hashlib
            if not isinstance(table, list) or not table or table[0][:5] != ["日期", "收盘价", "pe", "pb", "roe"]:
                raise DataUnavailable("指数接口缺少日期、收盘价、PE、PB 或 ROE 列")
            trace.update(columns=table[0], row_count=len(table)-1,
                         history_sha256=hashlib.sha256(response.content).hexdigest(),
                         last_date=max((str(v[0]) for v in table[1:]), default=None))
        elif not isinstance(table, list) or len(table) < 2:
            raise DataUnavailable(f"指数 {index_code} 无历史估值数据")
        header = [str(item) for item in table[0]]
        rows: list[dict[str, Any]] = []
        for raw in table[1:]:
            if not isinstance(raw, list) or len(raw) < len(header):
                continue
            item = dict(zip(header, raw))
            try:
                day = date.fromisoformat(str(item.get("日期")))
            except ValueError:
                continue
            close = _to_float(item.get("收盘价"))
            pe = _to_float(item.get("pe"))
            pb = _to_float(item.get("pb"))
            if close is None or pe is None:
                continue
            rows.append(
                {
                    "date": day,
                    "close": close,
                    "pe": pe,
                    "pb": pb,
                    "roe": _to_float(item.get("roe")),
                }
            )
        rows.sort(key=lambda row: row["date"])
        if trace is not None:
            if len({r["date"] for r in rows}) != len(rows):
                raise DataUnavailable("指数日线日期重复")
        elif not rows:
            raise DataUnavailable(f"指数 {index_code} 历史 PE 为空（可能为非股票指数）")
        return rows

    @staticmethod
    def _annual_history(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Average daily multiples for each complete calendar year."""

        current_year = rows[-1]["date"].year
        buckets: dict[int, list[dict[str, Any]]] = {}
        for row in rows:
            if row["date"].year >= current_year:
                continue
            buckets.setdefault(row["date"].year, []).append(row)
        annual: list[dict[str, Any]] = []
        for year in sorted(buckets):
            values = buckets[year]
            if len(values) < MIN_TRADING_DAYS:
                continue
            close = mean(item["close"] for item in values)
            pe = mean(item["pe"] for item in values)
            pb_values = [item["pb"] for item in values if item["pb"]]
            pb = mean(pb_values) if pb_values else None
            # ROE = PB / PE is internally consistent with the two series; the
            # upstream ROE column has mixed percentage/fraction units in
            # several historical files.
            roe = (pb / pe) if pb and pe else None
            annual.append(
                {
                    "year": year,
                    "sample_days": len({v["date"] for v in values if v["pb"]}),
                    "close": close,
                    "pe": pe,
                    "pb": pb,
                    "roe": roe,
                    "eps": close / pe if pe else None,
                }
            )
        if len(annual) < MIN_HISTORY_YEARS:
            raise DataUnavailable(
                f"指数只有 {len(annual)} 个完整年度历史，少于 {MIN_HISTORY_YEARS} 年；"
                "不做三情景估值"
            )
        return annual[-MIN_HISTORY_YEARS:]

    @staticmethod
    def _band(values: list[float]) -> dict[str, Any]:
        ordered = sorted(values)
        low = mean(ordered[:2])
        high = mean(ordered[-2:])
        middle = median(ordered[2:-2]) if len(ordered) > 4 else median(ordered)
        return {"low": low, "mid": middle, "high": high}

    def fetch_index_metrics(self, company) -> dict[str, Any]:
        code = company.key.split(".")[0]
        from .etf_series import SERIES, fetch, receipt
        if company.key in SERIES:
            self.series = receipt(company.key)
            try:
                profile = None if "listing" in self.series else self.fund_profile(code)
                return fetch(self, company, profile, self.series)
            except (requests.RequestException, ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
                raise DataUnavailable(f"{self.series['request_code']} 数据来源失败或结构无效（{type(exc).__name__}）") from exc
        profile = self.fund_profile(code)
        raw_index = str(profile.get("INDEXCODE") or "").strip()
        index_name = str(
            profile.get("INDEXNAME")
            or profile.get("TRACKINDEXNAME")
            or profile.get("BENCH")
            or ""
        ).strip()
        tracking = None
        if (index_name.startswith("国证") and "华夏" in str(profile.get("SHORTNAME") or company.name)
                and not self.cache.offline):
            tracking = verify_cni(code, raw_index, index_name, self.cache.session)
            if tracking.get("error"):
                raise DataUnavailable(tracking["error"])
            raw_index = tracking["index"]
        if raw_index:
            index_code = raw_index.zfill(6)
            if not index_code.isdigit():
                raise DataUnavailable(f"{code} 跟踪指数代码不可解析：{raw_index}")
        else:
            index_code, resolved_name = self._resolve_index_code(index_name)
            index_name = index_name or resolved_name
        if not index_code:
            raise DataUnavailable(f"{code} 未披露跟踪指数，无法做成分股聚合")

        rows = self._index_history(index_code)
        self.yield_listing = {}
        metrics = self._metrics(company, profile, index_code, index_name, rows, None)
        metrics.update(self.yield_listing, history_pe=rows[-1]["pe"], history_pb=rows[-1]["pb"])
        if tracking:
            metrics["tracking"] = tracking
        return metrics

    def _metrics(self, company, profile, index_code, index_name, rows, dividend_yield, *, splits=None):
        code = company.key.split(".")[0]
        fund_name = str(profile.get("SHORTNAME") or company.name)
        annual = self._annual_history(rows)
        current = rows[-1]
        current_pe = current["pe"]
        current_pb = current["pb"]
        current_eps = current["close"] / current_pe if current_pe else None
        current_roe = (current_pb / current_pe) if current_pb and current_pe else None

        pe_band = self._band([item["pe"] for item in annual])
        pb_values = [item["pb"] for item in annual if item["pb"]]
        pb_band = self._band(pb_values) if len(pb_values) >= MIN_HISTORY_YEARS else None
        roe_values = [item["roe"] for item in annual if item["roe"]]
        roe_band = (
            self._band(roe_values) if len(roe_values) >= MIN_HISTORY_YEARS else None
        )

        growths: list[float] = []
        for previous, item in zip(annual, annual[1:]):
            if previous["eps"] and item["eps"]:
                growths.append(item["eps"] / previous["eps"] - 1.0)
        if len(growths) < 4:
            raise DataUnavailable(f"{index_name or index_code} 的 EPS 历史不足，无法分增长情景")
        growth_band = self._band(growths)

        # Historical decomposition: price return = PE change x EPS change.
        first, last = annual[0], annual[-1]
        periods = len(annual) - 1
        price_cagr = (
            (last["close"] / first["close"]) ** (1.0 / periods) - 1.0
            if first["close"] > 0 and last["close"] > 0
            else None
        )
        pe_cagr = (
            (last["pe"] / first["pe"]) ** (1.0 / periods) - 1.0
            if first["pe"] > 0 and last["pe"] > 0
            else None
        )
        eps_cagr = (
            (last["eps"] / first["eps"]) ** (1.0 / periods) - 1.0
            if first["eps"] and last["eps"] and first["eps"] > 0 and last["eps"] > 0
            else None
        )

        annual_out: list[dict[str, Any]] = []
        for index, item in enumerate(annual):
            if index == 0:
                annual_out.append(
                    {
                        **item,
                        "price_return": None,
                        "pe_change": None,
                        "eps_change": None,
                    }
                )
                continue
            previous = annual[index - 1]
            price_return = (
                item["close"] / previous["close"] - 1.0
                if previous["close"] > 0
                else None
            )
            pe_change = (
                item["pe"] / previous["pe"] - 1.0 if previous["pe"] > 0 else None
            )
            eps_change = (
                item["eps"] / previous["eps"] - 1.0
                if previous["eps"] and previous["eps"] > 0
                else None
            )
            annual_out.append(
                {
                    **item,
                    "price_return": price_return,
                    "pe_change": pe_change,
                    "eps_change": eps_change,
                }
            )

        warnings: list[str] = []
        if pb_band is None:
            warnings.append("历史 PB 完整年度不足，PB 情景留空；PE/盈利情景仍可用")
        if abs(pe_band["mid"] - current_pe) / current_pe > 0.5:
            warnings.append(
                "当前 PE 与 7 年中位 PE 偏离超过 50%；情景价格区间会较宽，需结合盈利质量复核"
            )
        if dividend_yield is None:
            dividend_yield = self._index_dividend_yield(index_code)
        if splits is None:
            splits = self._fund_splits(code)
        if splits:
            warnings.append(
                "基金发生过份额拆分：历史回报已按拆分比例复权；当前价/PE 不受影响"
            )
        if dividend_yield is None:
            warnings.append("指数当前股息率不可得；股息率仅用于估算派息率/ROE 可持续增长")

        payout = None
        sustainable_growth = None
        if dividend_yield is not None and current_pe:
            payout = dividend_yield * current_pe
            sustainable_growth = None
        if roe_band is not None and payout is not None:
            retention = 1.0 - payout
            sustainable_growth = {
                key: roe_band[key] * retention
                for key in ("low", "mid", "high")
            }
            # Cap theoretical sustainable growth by observed EPS growth.
            # ROE x retention alone can overstate mature-index growth and,
            # when paired with 100% earnings as cash flow, double-counts
            # retained earnings.
            scenario_growth = {
                "low": min(sustainable_growth["low"], growth_band["low"]),
                "base": min(sustainable_growth["mid"], growth_band["mid"]),
                "high": min(sustainable_growth["high"], growth_band["high"]),
            }
            scenario_roe = {
                "low": roe_band["low"],
                "base": roe_band["mid"],
                "high": roe_band["high"],
            }
        else:
            scenario_growth = {
                "low": growth_band["low"],
                "base": growth_band["mid"],
                "high": growth_band["high"],
            }
            scenario_roe = {"low": None, "base": None, "high": None}
            warnings.append("ROE 或派息率不足，利润增长退回历史 EPS 增长情景")
        terminal_growth = {"low": LOW_TERMINAL_GROWTH, "base": PERPETUAL_GROWTH, "high": PERPETUAL_GROWTH}
        if scenario_roe["low"] is not None:
            warnings.append(
                "利润增长取 min(ROE×留存率, 历史EPS增长)，避免把留存利润既当增长又当"
                f"可分配现金流；低情景使用 {LOW_TERMINAL_GROWTH:.0%} 的长期分配增长研究假设"
            )
        return {
            "fund_code": code,
            "profile_code": profile.get("FCODE"),
            "profile_fallback": profile.get("profile_fallback"),
            "yield_retrieved": date.today().isoformat() if dividend_yield is not None else None,
            "fund_name": fund_name,
            "fund_type": str(profile.get("FTYPE") or ""),
            "index_code": index_code,
            "index_name": index_name,
            "pe": round(current_pe, 2),
            "pb": round(current_pb, 2) if current_pb else None,
            "roe": round(current_roe, 4) if current_roe else None,
            "eps_index": round(current_eps, 4) if current_eps else None,
            "dividend_yield": round(dividend_yield, 6) if dividend_yield else None,
            "splits": splits,
            "as_of": current["date"].isoformat(),
            "source": "韭圈儿 index-data（指数收盘/PE/PB/ROE 日度历史）",
            "years": [item["year"] for item in annual],
            "annual": annual_out,
            "bands": {
                "pe": {**pe_band, "years": [item["year"] for item in annual]},
                "pb": {**pb_band, "years": [item["year"] for item in annual]}
                if pb_band
                else None,
                "eps_growth": growth_band,
                "roe": roe_band,
                "sustainable_growth": sustainable_growth,
            },
            "scenarios": {
                "low": {
                    "pe": pe_band["low"],
                    "pb": pb_band["low"] if pb_band else None,
                    "eps_growth": scenario_growth["low"],
                    "roe": scenario_roe["low"],
                    "terminal_growth": terminal_growth["low"],
                },
                "base": {
                    "pe": pe_band["mid"],
                    "pb": pb_band["mid"] if pb_band else None,
                    "eps_growth": scenario_growth["base"],
                    "roe": scenario_roe["base"],
                    "terminal_growth": terminal_growth["base"],
                },
                "high": {
                    "pe": pe_band["high"],
                    "pb": pb_band["high"] if pb_band else None,
                    "eps_growth": scenario_growth["high"],
                    "roe": scenario_roe["high"],
                    "terminal_growth": terminal_growth["high"],
                },
            },
            "payout": round(payout, 4) if payout is not None else None,
            "decomposition": {
                "periods": periods,
                "price_cagr": price_cagr,
                "pe_cagr": pe_cagr,
                "eps_cagr": eps_cagr,
                "valuation_effect": (
                    (1.0 + pe_cagr) ** periods - 1.0 if pe_cagr is not None else None
                ),
                "earnings_effect": (
                    (1.0 + eps_cagr) ** periods - 1.0 if eps_cagr is not None else None
                ),
            },
            "warnings": warnings,
        }
