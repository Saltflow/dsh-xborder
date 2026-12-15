"""Insurance-only, evidence-gated DPS/EPS; never substitutes financial statements."""
import csv
import json
import re
from math import isclose, isfinite

from .cache import DataUnavailable
from .config import MANUAL_DIR
from .share_bridge import day, positive

POLICY = "XBorder A/H 保险派息补接 v1 / 2026-12-07（研究政策；三完整财年；无缺省派息率）"
RECEIPTS = MANUAL_DIR / "ah_payout_receipts.csv"
NOTE = ("采用 A 股已实施分红记录计算派息比率（DPS/EPS），同发行人同币种；"
        "这是计算指标，不是公司直接披露的 payout。H 股港币结算不改变人民币税前派息比率；"
        "保留原 H 股基本EPS/BVPS；派息补接本身不补现金流三表。")


def cash_note(history):
    missing = [k for k in ("cfo", "capex", "dividends_paid") if getattr(history.latest, k) is None]
    return (("本期现金流仍不可得：" + "/".join(missing) + "。") if missing else
            "本期CFO/capex/普通股现金股息支付已由各自独立来源取得，逐期口径见C01；支付年金额不替代财年归属DPS，准则配对状态另列。")


def _nonnegative(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value) and value >= 0


def _proof(value, cutoff):
    return (isinstance(value, dict) and value.get("source_url", "").startswith("https://")
            and re.fullmatch(r"[0-9a-f]{64}", value.get("sha256", ""))
            and value.get("pages") and value.get("raw_pages") and value.get("retrieved_at")
            and day(value.get("published_at")) is not None
            and day(value["published_at"]) <= cutoff)


def select(history, evidence, identity):
    """Reject the whole proposed series on any invalid selected-year observation."""
    result = {**evidence, "status": "rejected", "series": [], "policy": POLICY,
              "affected": ["insurance 派息校准", "三情景买卖价", "隐含折现率"],
              "preserved_missing": ["cfo", "capex", "dividends_paid"],
              "requested_years": [y.year for y in history.years[-3:]], "older_window_fallback": False}
    def reject(reason, trigger="invalid"):
        return {**result, "trigger": trigger, "reason": reason,
                "user_text": f"派息补接未采用：{reason}；校验期间 {result['requested_years']}，未退选旧窗口；H01 仍暂停估价，未填默认派息率。"}
    if evidence.get("status") != "collected":
        return reject(evidence.get("reason") or "派息来源失败或缺失", evidence.get("trigger", "source_failed"))
    if identity.get("status") != "bridged":
        return reject("A/H 发行人身份未按股数桥接规则核实", "identity_unverified")
    receipt, cutoff = evidence.get("official", {}), history.current_price_date
    issuer = identity.get("official", {})
    if any(not issuer.get(k) or receipt.get(k) != issuer[k] for k in ("a_listing", "h_listing", "org_code", "legal_name")):
        return reject("派息回执与已核实发行人身份不一致", "conflict")
    if history.company.financial_currency != "CNY" or receipt.get("currency") != "CNY":
        return reject("DPS 与历史基本 EPS 币种不一致或不是 CNY", "conflict")
    origin = evidence.get("origin", {})
    if (origin.get("stale") or origin.get("refresh_failed") or not origin.get("retrieved_at")
            or not origin.get("sha256") or not origin.get("url")):
        return reject("分红接口来源失败、缓存过期或缺来源回执（24小时缓存门槛）", "source_failed")
    years = history.years[-3:]
    wanted = [y.year for y in years]
    if len(set(wanted)) < 3 or wanted != list(range(wanted[-1] - 2, wanted[-1] + 1)):
        return reject("历史资料不足连续三个完整财年", "missing")
    if any(y.period_end.isoformat() != f"{y.year}-12-31" or y.period_end >= cutoff for y in years):
        return reject("财年归属不明或财年尚未结束")
    if not set(wanted) <= set(receipt.get("complete_years", [])) or not _proof(receipt.get("annual_totals_proof"), cutoff):
        return reject("官方完整财年分配清单不足三年或缺年度合计证据", "missing")
    rows, events = evidence.get("records") or [], receipt.get("events") or []
    selected, official = {}, {}
    for event in events:
        period = day(event.get("period_end"))
        if not period or event.get("fiscal_year") != period.year:
            return reject("官方分红事件财年归属不明")
        if period.year not in wanted:
            continue
        key = period.isoformat()
        if key in official:
            return reject(f"官方分红事件重复：{key}", "conflict")
        official[key] = event
    for row in rows:
        period = day(row.get("REPORT_DATE"))
        if not period:
            return reject("分红记录缺报告期，财年归属不明")
        if period.year not in wanted:
            continue
        key = period.isoformat()
        if key in selected:
            return reject(f"分红记录重复或同次分配冲突：{key}；未重复计息或自行择一", "conflict")
        if row.get("SECURITY_CODE") != receipt["a_listing"].split(".")[0]:
            return reject("分红记录返回另一证券，发行人身份不符")
        if row.get("ASSIGN_PROGRESS") != "实施分配":
            return reject(f"{key} 尚未实施分配", "not_implemented")
        if any(not day(row.get(k)) or day(row[k]) > cutoff for k in ("NOTICE_DATE", "EX_DIVIDEND_DATE")):
            return reject(f"{key} 实施日期未知或晚于报价日")
        selected[key] = row
    if not selected or set(selected) != set(official):
        return reject("分红记录缺失或与官方完整事件清单不符；不能跳过缺项年份", "missing")
    annual = {y: 0.0 for y in wanted}
    for key, row in selected.items():
        event = official[key]
        cash = row.get("PRETAX_BONUS_RMB")
        if (not isinstance(cash, (int, float)) or isinstance(cash, bool) or not isfinite(cash) or cash < 0
                or event.get("currency") != "CNY" or event.get("same_ah_rights") is not True
                or not _nonnegative(event.get("gross_dps")) or not isclose(cash / 10, event["gross_dps"], abs_tol=1e-9)):
            return reject(f"{key} 税前 DPS 缺失、币种冲突或 A/H 每股权利金额不一致")
        if (event.get("status") != "implemented" or not _proof(event.get("h_announcement"), cutoff)
                or not _proof(event.get("implementation_proof"), cutoff)):
            return reject(f"{key} 缺官方 H 股权利或已实施分配证明")
        dates = [day(event.get(k)) for k in ("approved_at", "h_ex_date", "h_record_date", "h_payment_date")]
        if any(d is None or d > cutoff for d in dates) or dates != sorted(dates):
            return reject(f"{key} H 股批准/除净/记录/派发日期缺失、冲突或尚未实施")
        if (event.get("settlement_currency") != "HKD" or not positive(event.get("cny_to_hkd"))
                or not _nonnegative(event.get("settlement_dps"))
                or not isclose(event["gross_dps"] * event["cny_to_hkd"], event["settlement_dps"], abs_tol=1e-8)):
            return reject(f"{key} H 股结算币种或汇率证据冲突")
        annual[int(key[:4])] += cash / 10
    series = []
    for year in years:
        dps, total = annual[year.year], receipt.get("annual_dps", {}).get(str(year.year))
        shares = receipt.get("shares_by_year", {}).get(str(year.year), {})
        shares = dict(shares)
        if identity.get("automatic"):
            proofs = shares.get("net_proofs") or []
            if (shares.get("net_unchanged") is not True or not positive(shares.get("net_value"))
                    or not proofs or not all(_proof(p, cutoff) for p in proofs)):
                return reject(f"FY{year.year} 缺年度净股数不变证明；该年payout拒绝，A02当前分母资格不受影响", "missing_net_basis")
            shares["value"] = shares["net_value"]
        if not _nonnegative(total) or not isclose(dps, total, abs_tol=1e-9):
            return reject(f"FY{year.year} 分配合计与官方年度总额不符")
        if year.currency != "CNY" or not positive(year.eps) or not positive(year.net_income) or not year.sources.get("eps"):
            return reject(f"FY{year.year} 原 H 股基本 EPS/归母利润非正、缺失或币种不符")
        if not positive(shares.get("value")) or shares.get("unchanged") is not True or not _proof(shares.get("proof"), cutoff):
            return reject(f"FY{year.year} 缺独立年度总股本及期间无变动证明")
        # Basic EPS is published to RMB0.01; profit is rounded to RMB1 million.
        tolerance = .005 + 500000 / shares["value"]
        cross_eps = year.net_income / shares["value"]
        if abs(cross_eps - year.eps) > tolerance:
            return reject(f"FY{year.year} 基本 EPS 与归母净利润/官方总股本交叉核对冲突", "conflict")
        payout = dps / year.eps
        if not 0 <= payout <= 1.5:
            return reject(f"FY{year.year} 计算派息率越界（0—1.5）")
        series.append(dict(year=year.year, currency="CNY", gross_dps=dps, basic_eps=year.eps,
            payout=payout, net_income=year.net_income, total_shares=shares["value"],
            cross_check_eps=cross_eps, eps_rounding_tolerance=tolerance, eps_source=year.sources.get("eps"),
            share_basis="年度净股数不变证明" if identity.get("automatic") else "原快照年度股数证据（未自动补证）",
            net_basis_proofs=shares.get("net_proofs", []),
            original_payout=year.payout, original_dps=year.dps))
    result.update(status="bridged", trigger="missing_payout", series=series, coverage_years=wanted, reason="逐次实施分配、A/H 同权同额及原币基本EPS核验通过",
                  user_text=NOTE + cash_note(history) + f"覆盖 FY{wanted[0]}—{wanted[-1]}；分红抓取时间 {origin['retrieved_at']}。")
    return result


def price_note(caveats):
    return next((c["payout_bridge"]["user_text"] for c in caveats if c.get("code") == "H01" and c.get("payout_bridge")), "")


def collect(provider, identity):
    from .providers.eastmoney import A_DIVIDEND, EM_BASE, EM_REFERER
    result = dict(status="rejected", reason="未取得派息资料", records=[])
    try:
        key = identity["official"]["h_listing"]
        with RECEIPTS.open(encoding="utf8", newline="") as stream:
            receipts = [json.loads(r["receipt_json"]) for r in csv.DictReader(stream) if r["h_listing"] == key]
        if len(receipts) != 1:
            result["trigger"] = "missing"
            raise DataUnavailable("缺少唯一的官方 A/H 派息回执")
        result["official"] = receipts[0]
        params = dict(reportName=A_DIVIDEND, columns="ALL", pageNumber=1, pageSize=100,
            filter=f'(SECURITY_CODE="{identity["a_listing"].split(".")[0]}")',
            sortColumns="REPORT_DATE", sortTypes=-1, source="F10", client="PC")
        response = provider.cache.get_json(EM_BASE, params=params, headers={"Referer": EM_REFERER})
        result["origin"] = dict(url=response.url, retrieved_at=response.retrieved_at, sha256=response.sha256,
            stale=response.stale, refresh_failed=response.refresh_failed, age_seconds=response.age_seconds,
            ttl_seconds=response.ttl_seconds, params=params)
        payload = response.payload
        data = payload.get("result") if isinstance(payload, dict) else None
        rows = data.get("data") if isinstance(data, dict) else None
        result["records"] = rows or []
        if response.stale or (response.age_seconds or 0) > 86400:
            result['trigger'] = 'expired'
            raise DataUnavailable("分红缓存超过24小时；需刷新，未沿用旧资料")
        if (response.refresh_failed or not isinstance(data, dict) or payload.get("success") is False or not isinstance(rows, list)
                or data.get("pages") != 1 or data.get("count") != len(rows) or any(not isinstance(r, dict) for r in rows)):
            raise DataUnavailable("分红接口来源失败、24小时缓存过期或响应不完整；未沿用旧资料")
        result.update(status="collected", reason="已取得分配记录和官方回执，待核验")
    except (DataUnavailable, OSError, ValueError, KeyError, TypeError) as error:
        result.update(status="rejected", trigger=result.get("trigger", "source_failed"), reason=f"派息来源不可用：{error}")
    return result


def apply(history, provider):
    """Only the live repository path may acquire evidence; saved snapshots stay frozen."""
    from .industry import profile_for
    from .providers.hk_statements import caveat
    from .shares import share_basis
    if (history.company.market != "HK" or profile_for(history.company) != "insurance"
            or history.series("payout") or not history.source_notes.get("hk_statement_evidence")):
        return
    h01 = caveat(history)
    if not h01 or h01[0]["action"] != "pause_valuation":
        return
    if not positive(history.latest.net_income) or not positive(history.latest.equity):
        return  # Other core-statement gaps cannot be cured by a payout bridge.
    identity = share_basis(history).get("bridge") or {}
    evidence = (collect(provider, identity) if identity.get("status") == "bridged" else
                dict(status="rejected", trigger="identity_unverified", reason="A/H 身份及股数证据未通过，未请求替代派息资料"))
    result = select(history, evidence, identity)
    if result["status"] == "bridged":
        values = {r["year"]: r for r in result["series"]}
        for year in history.years:
            if year.year in values:
                year.payout = values[year.year]["payout"]
                year.sources["payout"] = "calculated: A 已实施税前 DPS / H 原币基本 EPS；" + POLICY
    history.source_notes["payout_bridge"] = json.dumps(result, ensure_ascii=False)


def disclose(history, item):
    raw = history.source_notes.get("payout_bridge")
    if not raw:
        return item
    bridge = json.loads(raw)
    if bridge["status"] == "bridged":
        suffix = bridge["user_text"].partition("覆盖 FY")[2]
        bridge["user_text"] = NOTE + cash_note(history) + ("覆盖 FY" + suffix if suffix else "")
        bridge["remaining_cash_fields"] = [k for k in ("cfo", "capex", "dividends_paid") if getattr(history.latest, k) is None]
    item = {**item, "payout_bridge": bridge, "policy": POLICY, "trigger": bridge["trigger"],
            "reason": bridge["reason"], "replacement_input": bridge["series"] or None,
            "source": item["source"] + "；Eastmoney RPT_SHAREBONUS_DET；HKEX/PICC 定点分红公告及附注",
            "user_text": item["user_text"] + " " + bridge["user_text"]}
    if bridge["status"] == "bridged" and item["action"] != "pause_valuation":
        item.update(action="use_calculated_payout", status="partial_calculated_payout", severity="warning")
    item["source_detail"] = dict(display_text=item["user_text"], evidence=bridge,
                                 accounting_pairings=item.get('accounting_pairings', []))
    return item
