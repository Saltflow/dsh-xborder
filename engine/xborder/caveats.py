"""User-visible receipts for scoped silent-fallback decisions."""
from html import escape
import json
from math import isfinite
from urllib.parse import urlsplit


def source_fields(detail):
    """Keep the display source short without losing its original evidence."""
    value = detail
    if isinstance(detail, dict):
        candidates = [detail[k] for k in ("main_url", "url", "provider", "source")
                      if isinstance(detail.get(k), str) and detail[k].strip()]
        value = next((v for v in candidates if len(v) <= 120), candidates[0] if candidates else None)
    text = " ".join(value.split()) if isinstance(value, str) else ""
    if not text:
        text = "来源未知（原始记录见 source_detail）" if detail else "来源未知"
    elif len(text) > 120 and text.startswith(("https://", "http://")):
        try:
            host = urlsplit(text).hostname
        except ValueError:
            host = None
        text = f"{host} 来源（完整地址见 source_detail）" if host and len(host) <= 80 else "来源地址过长，详见 source_detail"
    elif len(text) > 120 or text.startswith(("{", "[")):
        text = "来源说明过长或含技术结构，详见 source_detail"
    return dict(source=text, **({"source_detail": detail} if detail != text else {}))


def input_caveats(history):
    """Receipts shared by live acquisition, snapshots, reports and panels."""
    from .models import SHARE_ANOMALY_MARKER
    result = []
    def add(code, text, affected, original, replacement, as_of, status, source):
        result.append(dict(code=code, severity="error" if status == "missing" else "warning",
            action="pause_valuation" if status == "missing" else "use_period_shares",
            status=status, user_text=text, reason=text, affected=affected,
            original_input=original, replacement_input=replacement, **source_fields(source), as_of=as_of))
    source = history.source_notes
    balance = json.loads(source.get("balance_sheet") or "{}")
    period = history.latest.period_end.isoformat()
    receipt = balance.get("periods", {}).get(period)
    if receipt and receipt.get("status") != "ok":
        text = (f"该行业资产负债表接口不可用：{balance['template']}，报告期 {period}，"
                f"{receipt.get('reason') or receipt['status']}；已暂停估价，未改用其他模板或期间。")
        result.append(dict(code="A07", severity="error", action="pause_valuation",
            status=receipt["status"], trigger=receipt["status"], user_text=text, reason=text,
            affected=["资产负债表", "归母权益", "股权估值", "每股买入价"],
            original_input=receipt, replacement_input=None,
            source=f"Eastmoney {balance['template']}", as_of=receipt.get("notice_date") or "未知"))
    shares = history.valuation_shares
    if shares is None:
        add("A02", "无可用且有观察日期的股数，已暂停每股估值、市值及当前PE/PB。",
            ["每股估值", "市值", "当前PE/PB"], history.current_shares, None, "未知", "missing", source)
    elif history.current_shares is None or not isfinite(history.current_shares) or history.current_shares <= 0:
        period = next(y for y in reversed(history.years) if y.shares == shares and y.period_end <= history.current_price_date
                      and not any(SHARE_ANOMALY_MARKER in f for f in y.flags))
        as_of = period.period_end.isoformat()
        add("A02", f"使用 {as_of} 期末股本，未核实至报价日；每股估值、市值和当前PE/PB采用该股数。",
            ["每股估值", "市值", "当前PE/PB"], history.current_shares, shares, as_of, "substituted",
            period.sources or source)
    elif history.source_notes.get("shares_as_of"):
        as_of = history.source_notes["shares_as_of"]
        add("A02", f"使用 {as_of} 期末股本，未核实至报价日；每股估值、市值和当前PE/PB采用该股数。",
            ["每股估值", "市值", "当前PE/PB"], history.current_shares, shares, as_of, "substituted", source)
    else:
        add("A02", "使用来源提供的当前股数字段，观察日期未知，未核实至报价日；影响每股估值、市值和当前PE/PB。",
            ["每股估值", "市值", "当前PE/PB"], history.current_shares, shares, "未知", "unverified", source)
        result[-1]["action"] = "use_reported_shares"
    if not history.company.is_financial and history.latest.cash is None:
        add("A03", "缺少现金余额，已暂停股权估值及净债务计算；未假设可用现金为0。",
            ["股权估值", "净债务"], dict(cash=None, debt=history.latest.debt), None,
            history.latest.period_end.isoformat(), "missing", history.latest.sources or source)
    for item in result:
        item["trigger"] = ("invalid" if item["code"] == "A02" and history.current_shares is not None
                           and (not isfinite(history.current_shares) or history.current_shares <= 0)
                           else "missing" if item["original_input"] is None or item["code"] == "A03"
                           else "unverified_date")
    return result


def share_change_caveat(history):
    return dict(code="A05", severity="warning", action="assume_no_share_change", status="assumed",
        user_text="股数变化不可测，观测保持未知；模型按不回购、不摊薄估算，属于政策假设。",
        reason="没有相邻且可信的年度股数观测", affected=["预测股数", "每股估值"],
        original_input=None, replacement_input=0.0, source="XBorder 股数缺失政策 v1（假设）",
        as_of="2026-12-01")


def cache_caveats(entries):
    result = []
    for entry in entries:
        if not entry.get("from_cache") or not (entry.get("refresh_failed") or entry.get("stale")):
            continue
        source = entry.get("url") or entry.get("source") or "未知"
        as_of = entry.get("retrieved_at") or "未知"
        reason = entry.get("refresh_reason") or (
            "来源刷新失败" if entry.get("refresh_failed") else "缓存已过期")
        result.append(dict(code="A01", severity="warning", action="use_cache",
            user_text=f"{reason}，使用 {as_of} 抓取的缓存；相关资料与估值沿用该次来源。",
            affected=["来源资料", "依赖该来源的估值"], **source_fields(source), as_of=as_of,
            reason=reason, status="substituted", original_input="本次来源请求",
            replacement_input=entry))
    return result


def banner(caveats):
    """Safe HTML in Markdown exports; the client renders the same JSON itself."""
    if not caveats:
        return ""
    def row(item):
        text = f"{item['user_text']} 来源：{source_fields(item.get('source'))['source']}；日期：{item['as_of']}"
        return '<li style="margin:6px 0;overflow-wrap:anywhere">' + escape(text) + '</li>'
    important = [c for c in caveats if c.get("severity") != "info"]
    info = [c for c in caveats if c.get("severity") == "info"]
    rows = ''.join(row(item) for item in important[:3])
    more = ('<details><summary>展开其余 ' + str(len(important) - 3) + ' 条提示</summary><ul>'
            + ''.join(row(item) for item in important[3:]) + '</ul></details>') if len(important) > 3 else ''
    if info:
        more += f'<details><summary>另有 {len(info)} 条说明</summary><ul>' + ''.join(row(c) for c in info) + '</ul></details>'
    return ('<!-- xborder-caveats:start -->\n'
            '<style>@media print{.xb-caveats{color:#000!important;border-color:#665000!important;'
            'print-color-adjust:exact}.xb-caveats details>*{display:block!important}'
            '.xb-caveats details::details-content{display:block!important;content-visibility:visible!important}}</style>'
            '<aside class="xb-caveats" role="note" style="background:#fff4cc;color:#513b00;'
            'border:2px solid #b78400;border-left-width:6px;padding:12px 16px;margin:16px 0;'
            'font:14px/1.6 sans-serif"><strong>提示</strong><ul>' + rows + '</ul>' + more
            + '</aside>\n<!-- xborder-caveats:end -->\n\n')


def growth_caveat(history, diagnostics):
    reason = diagnostics.get("reason") or "缺少收入增长锚"
    return dict(code="A04", severity="error", action="pause_valuation", status="missing",
        user_text=reason + " 受影响的收入预测和估价不可用。", reason=reason,
        affected=["收入增长假设", "收入预测", "依赖增长锚的估价"],
        source=f"{history.company.key} 收入历史（截至期末）；外部来源未核实",
        as_of=history.latest.period_end.isoformat(),
        original_input={key: diagnostics.get(key) for key in ("recent_growth", "trimmed_growth")},
        replacement_input=None, source_notes=history.source_notes)
