"""Look-through PE/PB valuation for A-share ETFs.

ETFs do not have company financial statements.  This provider maps an ETF code
to its tracked index through the fund profile, reads the index's official
valuation file (P/E, dividend yield) from CSIndex, then aggregates constituent
P/B by the published index weights.  The result is explicitly an index-level
estimate, not an enterprise valuation of the fund vehicle.
"""

from __future__ import annotations

import logging
from datetime import date
from io import BytesIO
from typing import Any

import requests
from bs4 import BeautifulSoup

from ..cache import Cache, DataUnavailable

logger = logging.getLogger(__name__)

FUND_BASIC_URL = "https://fundmobapi.eastmoney.com/FundMNewApi/FundMNNBasicInformation"
FUND_F10_URL = "https://fundf10.eastmoney.com/jbgk_{code}.html"
INDEX_LIST_URL = "https://www.csindex.com.cn/csindex-home/exportExcel/indexAll/CH"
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
CSI_INDICATOR_URL = (
    "https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/file/"
    "autofile/indicator/{index_code}indicator.xls"
)
CSI_WEIGHT_URL = (
    "https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/file/"
    "autofile/closeweight/{index_code}closeweight.xls"
)
QUOTE_URL = "https://push2.eastmoney.com/api/qt/ulist.np/get"
CSI_HEADERS = {"User-Agent": "Mozilla/5.0 (XBorder ETF valuation)"}
MIN_COVERAGE = 0.80
_INDEX_ROWS: list[dict[str, Any]] | None = None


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
    if number != number or number <= 0:  # NaN or non-positive
        return None
    return number


def _quote_secid(code: str) -> str:
    return f"{'1' if code.startswith(('6', '9', '5')) else '0'}.{code}"


class EtfProvider:
    """Resolve an ETF's tracked index and aggregate its PE/PB."""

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
        except DataUnavailable:
            data = None
        if isinstance(data, dict) and data.get("FCODE"):
            return data
        # The fund mobile API is rate-limited aggressively; the F10 profile
        # page remains public and carries the tracked benchmark name.
        return self._fund_profile_html(code)

    def _fund_profile_html(self, code: str) -> dict[str, Any]:
        if self.cache.offline:
            raise DataUnavailable(f"基金资料未缓存：{code}（离线模式）")
        response = requests.get(
            FUND_F10_URL.format(code=code),
            headers={"User-Agent": "Mozilla/5.0", "Referer": "https://fund.eastmoney.com/"},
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
        for token in ("指数", "全收益", "价格", "（", "）", "(", ")", " ", "-", "—"):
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
                "ETF 指数估值需要 pandas/openpyxl；请安装 engine/requirements.txt"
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
            raise DataUnavailable(f"中证指数列表未找到跟踪标的：{tracking_name}")
        # Prefer an exact stock index; otherwise the shortest matching name is
        # usually the parent index rather than a total-return sub-index.
        stock = [row for row in candidates if row["asset"] == "股票"]
        pool = stock or candidates
        pool.sort(key=lambda row: (len(row["full"]), row["code"]))
        chosen = pool[0]
        return chosen["code"], chosen["full"] or chosen["short"]

    # -- raw index files ----------------------------------------------
    def _excel(self, url: str):
        if self.cache.offline:
            raise DataUnavailable("ETF 指数估值文件未缓存；离线模式不猜测指数 PE/PB")
        try:
            import pandas as pd
        except ImportError as exc:  # pragma: no cover - environment guard
            raise DataUnavailable(
                "ETF 指数估值需要 pandas/xlrd/openpyxl；请安装 engine/requirements.txt"
            ) from exc

        response = requests.get(url, headers=CSI_HEADERS, timeout=45)
        if response.status_code != 200 or not response.content:
            raise DataUnavailable(f"指数估值文件不可用：{url}")
        try:
            return pd.read_excel(BytesIO(response.content))
        except Exception as exc:  # noqa: BLE001 - source format may change
            raise DataUnavailable(f"指数估值文件解析失败：{url}") from exc

    @staticmethod
    def _date_from_cell(value: Any) -> date | None:
        try:
            text = str(int(float(value)))
            return date(int(text[:4]), int(text[4:6]), int(text[6:8]))
        except (TypeError, ValueError, IndexError):
            return None

    def _index_indicator(self, index_code: str) -> dict[str, Any]:
        frame = self._excel(CSI_INDICATOR_URL.format(index_code=index_code))
        if frame is None or frame.empty:
            raise DataUnavailable(f"指数 {index_code} 无估值数据")
        pe2_col = _find_column(list(frame.columns), "P/E2", "市盈率2")
        pe1_col = _find_column(list(frame.columns), "P/E1", "市盈率1")
        dy_col = _find_column(list(frame.columns), "D/P2", "股息率2")
        dated = frame.assign(
            _date=frame.iloc[:, 0].map(self._date_from_cell)
        ).dropna(subset=["_date"])
        if dated.empty:
            raise DataUnavailable(f"指数 {index_code} 估值日期不可解析")
        row = dated.sort_values("_date").iloc[-1]
        pe = _to_float(row.get(pe2_col)) or _to_float(row.get(pe1_col))
        dividend_yield = _to_float(row.get(dy_col)) if dy_col else None
        if pe is None:
            raise DataUnavailable(f"指数 {index_code} 市盈率缺失")
        return {
            "pe": pe,
            "dividend_yield": (dividend_yield / 100.0) if dividend_yield else None,
            "as_of": row["_date"],
        }

    def _index_constituents(self, index_code: str) -> list[tuple[str, float]]:
        frame = self._excel(CSI_WEIGHT_URL.format(index_code=index_code))
        if frame is None or frame.empty:
            raise DataUnavailable(f"指数 {index_code} 无成分权重")
        code_col = _find_column(
            list(frame.columns), "成份券代码", "成分券代码", "Constituent Code"
        )
        weight_col = _find_column(list(frame.columns), "权重", "weight")
        if code_col is None or weight_col is None:
            raise DataUnavailable(f"指数 {index_code} 成分权重字段缺失")
        rows: list[tuple[str, float]] = []
        for _, row in frame.iterrows():
            raw_code = str(row.get(code_col) or "").strip().split(".")[0]
            weight = _to_float(row.get(weight_col))
            if len(raw_code) == 6 and raw_code.isdigit() and weight is not None:
                rows.append((raw_code, weight))
        if not rows:
            raise DataUnavailable(f"指数 {index_code} 成分权重为空")
        return rows

    # -- constituent quotes -------------------------------------------
    def _quotes(self, codes: list[str]) -> dict[str, dict[str, float]]:
        out: dict[str, dict[str, float]] = {}
        for start in range(0, len(codes), 100):
            batch = codes[start : start + 100]
            payload = self.cache.get_json(
                QUOTE_URL,
                params={
                    "secids": ",".join(_quote_secid(code) for code in batch),
                    "fields": "f12,f14,f9,f23",
                },
                headers={"Referer": "https://quote.eastmoney.com/"},
            ).payload
            data = payload.get("data") if isinstance(payload, dict) else None
            rows = data.get("diff") if isinstance(data, dict) else None
            for row in rows or []:
                code = str(row.get("f12") or "")
                pe = row.get("f9")
                pb = row.get("f23")
                item: dict[str, float] = {}
                if isinstance(pe, (int, float)) and pe > 0:
                    item["pe"] = float(pe) / 100.0
                if isinstance(pb, (int, float)) and pb > 0:
                    item["pb"] = float(pb) / 100.0
                if code and item:
                    out[code] = item
        return out

    @staticmethod
    def _harmonic(
        weights: list[tuple[float, float]], total_weight: float
    ) -> tuple[float | None, float]:
        covered = sum(weight for weight, _ in weights)
        if not covered:
            return None, 0.0
        # Normalise the covered part so a partial basket is not divided by the
        # whole index weight; coverage is reported separately.
        value = 1.0 / (
            sum(weight / metric for weight, metric in weights) / covered
        )
        return value, covered / total_weight

    # -- public API ----------------------------------------------------
    def fetch_index_metrics(self, company) -> dict[str, Any]:
        code = company.key.split(".")[0]
        profile = self.fund_profile(code)
        raw_index = str(profile.get("INDEXCODE") or "").strip()
        index_name = str(
            profile.get("INDEXNAME")
            or profile.get("TRACKINDEXNAME")
            or profile.get("BENCH")
            or ""
        ).strip()
        fund_name = str(profile.get("SHORTNAME") or company.name)
        if raw_index:
            index_code = raw_index.zfill(6)
            if not index_code.isdigit():
                raise DataUnavailable(f"{code} 跟踪指数代码不可解析：{raw_index}")
        else:
            index_code, resolved_name = self._resolve_index_code(index_name)
            index_name = index_name or resolved_name
        if not index_code:
            raise DataUnavailable(f"{code} 未披露跟踪指数，无法做成分股聚合")

        indicator = self._index_indicator(index_code)
        constituents = self._index_constituents(index_code)
        total_weight = sum(weight for _, weight in constituents)
        quotes = self._quotes([item[0] for item in constituents])

        pe_items: list[tuple[float, float]] = []
        pb_items: list[tuple[float, float]] = []
        for stock_code, weight in constituents:
            quote = quotes.get(stock_code) or {}
            if quote.get("pe"):
                pe_items.append((weight, quote["pe"]))
            if quote.get("pb"):
                pb_items.append((weight, quote["pb"]))

        pe_aggregate, pe_coverage = self._harmonic(pe_items, total_weight)
        pb_aggregate, pb_coverage = self._harmonic(pb_items, total_weight)
        if pe_aggregate is None:
            raise DataUnavailable(f"{index_name or index_code} 成分股 PE 覆盖率不足")
        if pe_coverage < MIN_COVERAGE:
            raise DataUnavailable(
                f"{index_name or index_code} 成分股 PE 覆盖率 {pe_coverage:.1%}，"
                f"低于 {MIN_COVERAGE:.0%}，不使用部分样本冒充指数估值"
            )

        warnings: list[str] = []
        if pb_aggregate is None or pb_coverage < MIN_COVERAGE:
            warnings.append(
                f"成分股 PB 覆盖率 {pb_coverage:.1%}，低于 {MIN_COVERAGE:.0%}，"
                "PB 留空；PE 仍使用中证官方指数指标"
            )
            pb_aggregate = None
        return {
            "fund_code": code,
            "fund_name": fund_name,
            "fund_type": str(profile.get("FTYPE") or ""),
            "index_code": index_code,
            "index_name": index_name,
            "pe": round(indicator["pe"], 2),
            "pe_source": "中证指数官方指标（计算用股本 P/E2）",
            "pb": round(pb_aggregate, 2) if pb_aggregate else None,
            "pb_source": "指数权重 × 成分股 PB 调和聚合",
            "dividend_yield": indicator.get("dividend_yield"),
            "pe_coverage": round(pe_coverage, 4),
            "pb_coverage": round(pb_coverage, 4),
            "constituents": len(constituents),
            "as_of": indicator["as_of"].isoformat(),
            "warnings": warnings,
        }
