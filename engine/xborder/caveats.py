"""User-visible receipts for the scoped A01/A04 decisions."""
from html import escape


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
            affected=["来源资料", "依赖该来源的估值"], source=source, as_of=as_of,
            reason=reason, status="substituted", original_input="本次来源请求",
            replacement_input=entry))
    return result


def banner(caveats):
    """Safe HTML in Markdown exports; the client renders the same JSON itself."""
    if not caveats:
        return ""
    def row(item):
        text = f"{item['user_text']} 来源：{item['source']}；日期：{item['as_of']}"
        return '<li style="margin:6px 0;overflow-wrap:anywhere">' + escape(text) + '</li>'
    rows = ''.join(row(item) for item in caveats[:3])
    more = ('<details><summary>展开其余 ' + str(len(caveats) - 3) + ' 条提示</summary><ul>'
            + ''.join(row(item) for item in caveats[3:]) + '</ul></details>') if len(caveats) > 3 else ''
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
