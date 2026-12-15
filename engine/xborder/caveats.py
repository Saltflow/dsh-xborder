"""User-visible receipts for scoped silent-fallback decisions."""
from html import escape
import json
from math import isfinite
from urllib.parse import urlsplit


def bank_tax_caveat(bundle):
    """Disclose the existing bank policy using the actual calculation trace."""
    if bundle.driver_model.get("profile") != "bank" or not bundle.valuations:
        return []
    paths = [v.projection.bridge.get("operating_path", []) for v in bundle.valuations.values()]
    rows = [r for path in paths for r in path]
    verified = (all(paths) and all(isinstance(r.get("tax_rate"), (int, float))
                and isfinite(r["tax_rate"]) for r in rows))
    rates = sorted({r["tax_rate"] for r in rows}) if verified else []
    periods = sorted({f"{r.get('period_start') or '起日未知'} 至 {r.get('period_end') or r['year']}" for r in rows})
    span = (f"{periods[0].split(' 至 ')[0]} 至 {periods[-1].split(' 至 ')[-1]}（逐期）" if periods else "期间未知")
    source = "XBorder 银行简化代理固定税率政策（假设；披露版本 v1 / 2026-12-02；原始设定日期未知）"
    reason = "银行简化利润桥采用固定研究税率，未以公司逐期有效税率或税务资料校准"
    text = (("按 " + "/".join(f"{r:.0%}" for r in rates) + " 税率假设估算") if verified else
            "税率轨迹缺失或无效，税率说明不可核验；未补为零或默认25%")
    text += (f"；适用三情景预测期间：{span}。{reason}；影响税前利润还原、增量信用减值税后额、"
             f"利润、分红及估值。依据：{source}，不是外部事实或公司实际税率。")
    return [dict(code="R04", severity="warning", action="disclose_tax_policy", status="assumed" if verified else "unverified",
                 trigger="bank_fixed_tax_policy" if verified else "missing_or_invalid_trace", user_text=text, reason=reason,
                 original_input=None, replacement_input=rates or None, source=source, as_of="2026-12-02",
                 periods=periods, input_path="driver_model.projections.*.bridge.operating_path.*.tax_rate",
                 affected=["税前利润还原", "增量信用减值税后额", "预测利润", "分红", "估值"])]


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


def input_caveats(history, debt_used=False):
    """Receipts shared by live acquisition, snapshots, reports and panels."""
    result = []
    def add(code, text, affected, original, replacement, as_of, status, source):
        result.append(dict(code=code, severity="error" if status == "missing" else "warning",
            action="pause_valuation" if status == "missing" else "use_period_shares",
            status=status, user_text=text, reason=text, affected=affected,
            original_input=original, replacement_input=replacement, **source_fields(source), as_of=as_of))
    source = history.source_notes
    if source.get("price_provider") == "tencent_us_close":
        from .providers.us_close import KLINE
        result.append(dict(code="US_CLOSE", severity="warning", action="use_closed_session",
            user_text=source["price"], affected=["证券身份", "股价", "历史倍数", "历史全收益", "同业"],
            original_input="StockAnalysis + Yahoo Finance chart", replacement_input=history.current_price,
            source=source["identity_sources"] + " ; " + KLINE, as_of=history.current_price_date.isoformat(),
            reason="服务器访问公司页与历史行情受限", status="substituted"))
    if source.get("price_provider") == "tencent_hk_close":
        from .providers.hk_close import KLINE
        result.append(dict(code="HK_CLOSE", severity="warning", action="use_closed_session",
            user_text=source["price"], affected=["股价", "历史倍数", "历史全收益"],
            original_input="Yahoo Finance chart", replacement_input=history.current_price,
            source=KLINE, as_of=history.current_price_date.isoformat(),
            reason="服务器需使用可访问且已收盘的港股行情", status="substituted"))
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
    from .shares import share_caveat
    result.append(share_caveat(history))
    from .providers.hk_statements import caveat as hk_caveat
    result.extend(hk_caveat(history))
    if not history.company.is_financial and history.latest.cash is None:
        add("A03", "缺少现金余额，已暂停股权估值及净债务计算；未假设可用现金为0。",
            ["股权估值", "净债务"], dict(cash=None, debt=history.latest.debt), None,
            history.latest.period_end.isoformat(), "missing", history.latest.sources or source)
    for item in result:
        if item["code"] == "A02" or (item["code"] == "H01" and item.get("payout_bridge")):
            continue
        item["trigger"] = ("invalid" if item["code"] == "A02" and history.current_shares is not None
                           and (not isfinite(history.current_shares) or history.current_shares <= 0)
                           else "missing" if item["original_input"] is None or item["code"] == "A03"
                           else "unverified_date")
    from .providers.debt import debt_caveat
    result.extend(debt_caveat(history, debt_used))
    for year in history.years:
        evidence = year.roe_evidence
        if not evidence:
            continue
        blocked = evidence.get("status") != "paired" or evidence.get("scope") != "parent"
        text = evidence["user_text"]
        if blocked:
            text += " 已暂停依赖归母ROE的估价及再投资推导；不改用合并ROE、旧年ROE或默认收益率。"
        result.append(dict(code="SEC_ROE_SCOPE", severity="error" if blocked else "info",
            action="pause_valuation" if blocked else "disclose_roe_scope", status=evidence["status"],
            trigger=evidence["reason"], user_text=text, reason=evidence["reason"],
            original_input=evidence["candidates"], replacement_input=evidence["selected"],
            source=evidence["source"], as_of=evidence["as_of"], affected=evidence["affected"]))
    if history.source_notes.get('valuation_only_policy'):
        from .usability import POLICY, soften
        if history.source_notes['valuation_only_policy'] == POLICY:
            return soften(result)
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
        detail = item.get("source_detail", {})
        if item.get("code") in ("A02", "D02") and isinstance(detail, dict) and detail.get("display_text"):
            return ('<li style="margin:6px 0;overflow-wrap:anywhere">' + escape(item['user_text'])
                    + '<details><summary>' + ('展开降级依据与研究假设' if item['code']=='D02' else '展开股数来源与口径') + '</summary>'
                    + escape(detail['display_text']) + '</details></li>')
        text = f"{item['user_text']} 来源：{source_fields(item.get('source'))['source']}；日期：{item['as_of']}"
        return '<li style="margin:6px 0;overflow-wrap:anywhere">' + escape(text) + '</li>'
    important = [c for c in caveats if c.get("severity") != "info"]
    info = [c for c in caveats if c.get("severity") == "info"]
    rows = ''.join(row(item) for item in important[:3])
    more = ('<details><summary>展开其余 ' + str(len(important) - 3) + ' 条提示</summary><ul>'
            + ''.join(row(item) for item in important[3:]) + '</ul></details>') if len(important) > 3 else ''
    if info:
        more += f'<details><summary>另有 {len(info)} 条说明</summary><ul>' + ''.join(row(c) for c in info) + '</ul></details>'
    quality = next((c for c in caveats if c.get('code') == 'Q01'), None)
    if quality:
        alerts = [c for c in important if c["code"] in ("AH_SOURCE", "AH_SKIP")]
        rows = row(quality) + ''.join(row(c) for c in alerts)
        more = '<details><summary>展开缺项、降级与来源证据</summary><ul>' + ''.join(
            row(c) for c in caveats if c != quality and c not in alerts) + '</ul></details>'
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
