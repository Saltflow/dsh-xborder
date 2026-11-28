"""Read data literals from company pages without executing page JavaScript."""

import json
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .us import _profile


def _literal(script, start):
    depth, quote, escaped = 0, None, False
    for index in range(start, len(script)):
        char = script[index]
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            continue
        if char in ('"', "'"):
            quote = char
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                raw = script[start:index + 1]
                # Strings are matched first, so their contents are never rewritten.
                tokens = r'"(?:\\.|[^"\\])*"|(?P<key>[A-Za-z_$][\w$]*)(?=\s*:)|(?P<undefined>\bvoid\s+0\b|\bundefined\b)'
                normalized = re.sub(tokens, lambda m: json.dumps(m["key"]) if m["key"] else
                                    "null" if m["undefined"] else m[0], raw)
                return json.loads(normalized)
    raise ValueError("数据对象未闭合")


def company_fields(html):
    soup = BeautifulSoup(html, "html.parser")
    fields = _profile(html)
    aliases = {"ISIN": "ISIN", "ISIN Number": "ISIN", "SIC Code": "SIC Code",
               "IPO Date": "IPO Date", "IPO Price": "IPO Price"}
    for row in soup.select("table tr"):
        cells = row.find_all(["td", "th"])
        if len(cells) == 2 and cells[0].get_text(" ", strip=True) in aliases:
            fields[aliases[cells[0].get_text(" ", strip=True)]] = cells[1].get_text(" ", strip=True)
    parsing = {"mode": "table", "fallback_reason": None}
    try:
        blocks = {}
        for key in ("details", "profile"):
            values = []
            for script in soup.find_all("script"):
                text = script.string or script.get_text()
                for match in re.finditer(rf'(?<![\w$])(?:"{key}"|{key})\s*:\s*(\{{)', text):
                    value = _literal(text, match.start(1))
                    if value not in values:
                        values.append(value)
            if len(values) != 1:
                raise ValueError(f"{key} 数据块数量为 {len(values)}，无法唯一解析")
            blocks[key] = values[0]
        details, profile = blocks["details"], blocks["profile"]
        if not isinstance(details.get("symbol"), str) or not details["symbol"]:
            raise ValueError("details 缺少有效 symbol")
        mapped = {label: details.get(key) for key, label in {
            "symbol": "Ticker Symbol", "exchange": "Exchange", "fiscalYear": "Fiscal Year",
            "currency": "Reporting Currency", "isin": "ISIN", "sic": "SIC Code",
            "stockType": "Stock Type", "shareClass": "Share Class", "ipoPrice": "IPO Price"}.items()}
        mapped.update({"Company Name": profile.get("name"),
                       "IPO Date": details.get("ipoDate") or profile.get("ipoDate"),
                       "IPO Price": details.get("ipoPrice") if details.get("ipoPrice") is not None else profile.get("ipoPrice")})
        for key in ("sector", "industry"):
            entry = profile.get(key) or {}
            mapped[key.title()] = entry.get("value")
            if entry.get("url"):
                mapped[key.title() + " URL"] = urljoin("https://stockanalysis.com/", entry["url"])
        conflicts = {key: {"table": fields[key], "embedded": value} for key, value in mapped.items()
                     if key in {"Ticker Symbol", "Reporting Currency", "ISIN", "SIC Code"}
                     and value is not None and fields.get(key) and str(fields[key]) != str(value)}
        fields.update({key: value for key, value in mapped.items() if value is not None})
        parsing.update(mode="embedded", blocks=blocks, table_conflicts=conflicts)
    except (ValueError, TypeError, AttributeError) as exc:
        parsing["fallback_reason"] = f"内嵌数据解析失败，回退表格：{exc}"
    return fields, parsing
