"""Evidence-gated A/H share denominator bridge; never replaces financial history."""
import csv
import json
import re
from datetime import date
from math import isfinite

from .cache import DataUnavailable
from .config import MANUAL_DIR

POLICY = "XBorder A/H 股数桥接 v1 / 2026-12-07（研究政策；有效观察日距报价日不超过45个日历日）"
RECEIPTS = MANUAL_DIR / "ah_share_receipts.csv"


def positive(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value) and value > 0


def day(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def manual_receipt(h_listing):
    """Read only the packaged, manually verified receipt registry, never automatic evidence."""
    with RECEIPTS.open(encoding="utf-8", newline="") as stream:
        rows = [json.loads(r["receipt_json"]) for r in csv.DictReader(stream) if r["h_listing"] == h_listing]
    if len(rows) != 1 or not isinstance(rows[0], dict):
        raise ValueError("缺少唯一的人工核验股份回执")
    return rows[0]


def collect(provider, original, code):
    """Collect via the existing Cache; selection waits until the quote date exists."""
    from .providers.eastmoney import A_MAIN, EM_BASE, EM_REFERER
    result = dict(status="rejected", identity_status="unavailable", policy=POLICY, original=original,
                  reason="缺少 H 侧法定名称或机构代码，不能确认同一发行人")
    h_rows = original.get("raw_records") or []
    params = dict(reportName="RPT_F10_BASIC_ORGINFO", columns="ALL",
                  filter=f'(STR_CODEH="{code}.HK")', pageNumber=1, pageSize=10, source="HSF10", client="PC")
    try:
        response = provider.cache.get_json(EM_BASE, params=params, headers={"Referer": EM_REFERER})
        result["identity_origin"] = dict(url=response.url, retrieved_at=response.retrieved_at,
            sha256=response.sha256, stale=response.stale, refresh_failed=response.refresh_failed, params=params)
        payload = response.payload
        data = payload.get("result") if isinstance(payload, dict) else None
        rows = data.get("data") if isinstance(data, dict) else None
        empty = (isinstance(payload,dict) and payload.get('success') is False
                 and payload.get('code')==9201 and payload.get('message')=='返回数据为空' and data is None)
        result['identity_response'] = payload
        if response.stale or response.refresh_failed or (not empty and (
                not isinstance(data, dict) or payload.get("success") is not True or not isinstance(rows,list))):
            raise DataUnavailable("A/H 身份来源失败、刷新失败或缓存过期")
        if empty:rows=[]
        if not empty and ((data.get('count') is not None and data['count']!=len(rows))
                or (data.get('pages') or 0)>1 or (not rows and data.get('count')!=0)):
            raise DataUnavailable('A/H身份响应分页或数量不完整，不能据此判定未找到配对')
        result["identity_records"] = rows
        if not rows:
            result.update(identity_status='not_found',reason='本次结构化查询未找到 A 股配对；不等同于证明没有 A 股')
            return result
        result['identity_status']='conflict'
        if len(rows) != 1 or not isinstance(rows[0], dict):
            result["reason"] = "A/H 身份匹配不唯一或响应格式无效"
            return result
        a = rows[0]
        key = str(a.get("SECUCODE") or "")
        if (not h_rows or not a.get('ORG_NAME') or not a.get('ORG_CODE')
                or not re.fullmatch(r"\d{6}\.(SH|SZ|BJ)", key) or a.get("STR_CODEH") != f"{code}.HK"
                or str(a.get("STR_CODEA")) != key.split(".")[0]
                or any(str(h.get("ORG_CODE")) != str(a.get("ORG_CODE"))
                       or h.get("ORG_NAME") != a.get("ORG_NAME") for h in h_rows)):
            result["reason"] = "A/H 代码、法定名称或机构代码不一致"
            return result
        result["a_listing"] = key
        result['identity_status']='matched'
        main = provider._a_report(A_MAIN, key)
        result["observations"] = [{k: row.get(k) for k in
            ("SECUCODE", "TOTAL_SHARE", "REPORT_DATE", "NOTICE_DATE", "UPDATE_DATE", "_source")} for row in main]
        receipt = manual_receipt(f"{code}.HK")
        result.update(status="collected", official=receipt, manual_official=receipt,
                      manual_registry=str(RECEIPTS), reason="已取得候选证据，待按报价日核验")
    except (DataUnavailable, OSError, ValueError, KeyError, TypeError) as error:
        result.update(status="rejected", reason=f"股数桥接来源或官方回执不可用：{error}")
    return result


def select(history, evidence):
    """A dated official receipt corroborates TOTAL_SHARE; financial-row dates do not."""
    result = {**evidence, "status": "rejected", "selected_value": None, "policy": POLICY}
    def reject(reason):
        return {**result, "reason": reason}
    if evidence.get("status") != "collected":
        return reject(evidence.get("reason") or "缺少桥接证据")
    original, official = evidence.get("original", {}), evidence.get("official", {})
    identities = evidence.get("identity_records") or []
    h_rows = original.get("raw_records") or []
    if original.get("status") != "scope_unverified" or not positive(original.get("value")):
        return reject("原 H 股来源不是可桥接的口径问题；不绕过来源失败、无效值或冲突")
    if len(identities) != 1 or not h_rows:
        return reject("缺少唯一的 A/H 发行人证据")
    a = identities[0]
    live = evidence.get("automatic")
    h_key = (a.get("STR_CODEH") if live and history.company.market == "A" else
             history.company.key.split(".")[0].zfill(5) + ".HK")
    if live and history.company.market == "A" and history.company.key.replace(".SS", ".SH") != a.get("SECUCODE"):
        return reject("当前A证券与桥接发行人不一致")
    if live and live.get("status") != "collected":
        return reject(live.get("reason") or "自动股份证据未通过")
    if (a.get("STR_CODEH") != h_key or a.get("SECUCODE") != evidence.get("a_listing")
            or str(a.get("STR_CODEA")) != str(a.get("SECUCODE")).split(".")[0]
            or not a.get("ORG_NAME") or not a.get("ORG_CODE")
            or any(h.get("SECUCODE") != h_key or h.get("ORG_NAME") != a["ORG_NAME"]
                   or str(h.get("ORG_CODE")) != str(a["ORG_CODE"]) for h in h_rows)
            or official.get("h_listing") != h_key or official.get("a_listing") != a["SECUCODE"]
            or str(official.get("org_code")) != str(a["ORG_CODE"])
            or official.get("legal_name") != a["ORG_NAME"]):
        return reject("结构化身份与官方回执不一致，不能确认同一发行人")
    if not official.get("source_url", "").startswith("https://") or not re.fullmatch(r"[0-9a-f]{64}", official.get("sha256", "")) or not official.get("pages"):
        return reject("官方股份回执缺来源、页面或内容哈希")
    observed, published, cutoff = day(official.get("observed_at")), day(official.get("published_at")), history.current_price_date
    if not observed or not published or not observed <= published <= cutoff:
        return reject("官方股数观察日/公告可得日缺失或晚于报价日")
    age = (cutoff - observed).days
    result.update(age_days=age, quote_date=cutoff.isoformat(), observed_at=observed.isoformat())
    if age > 45:
        return reject(f"官方股份观察日距报价日 {age} 天，超过45天；需更新股份回执")
    classes = official.get("classes", {})
    total = official.get("total_shares")
    counts = official.get("counts") if live else None
    h_gross = counts.get("H", {}).get("issued") if counts else classes.get("H")
    gross_total = official.get("issued_total") if counts else total
    if counts:
        if set(counts) != {"A", "H"} or any(
            not positive(v.get("net")) or not isinstance(v.get("treasury"), int) or isinstance(v["treasury"], bool)
            or v["treasury"] < 0 or v.get("issued") != v["net"] + v["treasury"]
            or classes.get(k) != v["net"] for k,v in counts.items()):
            return reject("A/H已发行、库存及净额证据无效，未猜测或重复扣减")
        if (sum(v["issued"] for v in counts.values()) != gross_total
                or sum(v["treasury"] for v in counts.values()) != official.get("treasury_shares")):
            return reject("已发行/库存股份合计不符")
    if (official.get("scope") != "issued_ordinary_shares_excluding_treasury" or (not counts and official.get("treasury_shares") != 0)
            or set(classes) != {"A", "H"} or not all(positive(v) for v in classes.values())
            or not positive(total) or sum(classes.values()) != total):
        return reject("官方 A/H 股份分类、库存口径、合计或 H 股原值冲突；需核实股份变动")
    observations = evidence.get("observations") or []
    if not observations or any(not day(r.get("REPORT_DATE")) for r in observations):
        return reject("A 股 TOTAL_SHARE 缺少报告期证据")
    latest = max(day(r["REPORT_DATE"]) for r in observations)
    same_period = [r for r in observations if day(r["REPORT_DATE"]) == latest]
    origins = [original, evidence.get("identity_origin", {}), *[r.get("_source") or {} for r in same_period]]
    if any(o.get("stale") or o.get("refresh_failed") or not o.get("retrieved_at") or not o.get("sha256") for o in origins):
        return reject("桥接来源失败、缓存过期或来源回执缺失，未沿用缓存股数出价")
    if any(r.get("SECUCODE") != a["SECUCODE"] or not positive(r.get("TOTAL_SHARE")) for r in same_period):
        return reject("A 股总股数缺失、无效或返回证券不符")
    if any(not day(r.get(k)) or day(r[k]) > cutoff for r in same_period for k in ("NOTICE_DATE", "UPDATE_DATE")) or latest > cutoff:
        return reject("A 股财务行报告/公告/更新日期未知或晚于报价日")
    from .share_tolerance import POLICY as tolerance_policy, compare, add_candidate
    start = official.get('monthly', {}).get('counts', {})
    events = official.get('events', [])
    prior_total = sum(v['issued'] for v in start.values()) if start else None
    checks = [compare(original['value'], h_gross, 'H分项', original.get('source'), observed.isoformat(),
                      bool(events and original['value'] == start.get('H', {}).get('issued')))]
    checks += [compare(r['TOTAL_SHARE'], gross_total, 'A总股本', r.get('_source'), observed.isoformat(),
                       bool(events and r['TOTAL_SHARE'] == prior_total)) for r in same_period]
    result['comparisons'] = checks
    if not all(c['accepted'] for c in checks):
        return reject("同期间 A 股权威股数冲突或与官方总股数不一致；存在未解释变动")
    result.update(status="bridged", selected_value=total, reason="结构化身份、官方股份分类与最新 A 股总股数一致",
                  source=f"Eastmoney RPT_F10_FINANCE_MAINFINADATA.TOTAL_SHARE ({a['SECUCODE']})",
                  change_check="最新 A 总股数及 H 股数与官方回执一致；未声称逐日股份变动链已核实至报价日")
    result['tolerance_policy'] = tolerance_policy
    add_candidate(result, total, official['source_url'], observed.isoformat())
    for c in checks:
        if c['status'] == 'tolerated':
            candidate = total + c['left'] - c['right']
            if not positive(candidate):
                return reject('跨来源候选无法形成有效净分母')
            add_candidate(result, candidate, c['source'], c['observed_at'])
    if any(c['status'] == 'tolerated' for c in checks):
        result['reason'] = '独立来源股数存在残差；按3%政策采用较大净分母，非逐股一致'
    if live:
        result.update(policy="XBorder 官方股份自动取证 v1 / 2026-12-08；r10裁决；45天及应披露月份门槛",
                      source=("人工核验股份回执" if live.get("mode") == "manual_fallback" else "港交所官方股份证据") + "与A侧TOTAL_SHARE核对后扣除库存股；" + official["source_url"],
                      current_basis=dict(issued=gross_total, treasury=official.get("treasury_shares"), net=total),
                      historical_basis="历史BVPS保留各财报时点口径；基本EPS保留期间加权平均流通股口径；不以当前净股数回填",
                      change_check=("自动列表未取得，月末后股份变动未核实" if live.get("mode") == "manual_fallback"
                                    else "月末后已公布的股份变动链逐类核对；未解释变动拒绝"))
        zh = official.get('chinese_listing', {})
        if zh.get('status') == 'technical_failed':
            result['change_check'] = zh['disclosure']
        carried = [e for e in events if e.get('treasury_carried_from')]
        if carried:
            result['change_check'] = ('转股公告已接入，累计总数与A股新增量衔接；库存依据截至 '
                + carried[-1]['treasury_carried_from'] + '，后续变动已衔接；未冒充事件日重新披露库存')
        if any(c['status'] == 'tolerated' for c in checks):
            result['change_check'] += '；跨来源残差按3%政策披露并继续，未声称逐股一致'
        if any(r["published_at"][:10] > observed.isoformat() for r in zh.get("reminders", [])):
            result["conditional_shares"] = True
            result["change_check"] += f"；停转提示不含最终股数，每股估值假设沿用 {observed} 股本，未核实最终稀释"
    return result


def price_note(caveats):
    bridge = next((c for c in caveats if c.get("code") == "A02" and c.get("bridge")), None)
    if not bridge:
        return ""
    stops = [f"{c['code']}：{c['user_text']}" for c in caveats if c.get("action") == "pause_valuation" and c is not bridge]
    return bridge["user_text"] + (" 仍暂停估值：" + "；".join(stops) if stops else "")
