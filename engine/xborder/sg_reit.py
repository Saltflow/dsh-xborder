"""CICT distribution and ex-distribution asset sensitivity, in SGD per trust unit."""
import re
from copy import deepcopy
from datetime import datetime, timedelta
from decimal import Decimal

from .cache import Cache, DataUnavailable
from .fund_coverage import coverage, coverage_text, positive
from .providers.sg_reit import BOOK, KEY, NAME, URLS, ZONE, company, observe, require

POLICY = "XBorder SG REIT 2026-12-13 假设"
ROUTE = "sg_reit_dpu_nav"
REJECT = ["SGX 柜台、币种、信托单位冲突", "来源失败、过期或新增公告未复核", "分派期间或资本调整无法核实",
          "报价无效、非收盘时段或超过四个自然日", "净资产、单位增发或债务口径冲突", "现金流非正或压力覆盖不足"]
PAYMENTS = ["2026 29 Apr to 30 Jun 2026 19 Aug 2026 25 Sep 2026 2.04",
            "1 Jan to 28 Apr 2026 27 Apr 2026 8 Jun 2026 3.98"]


def validate(e, now):
    require(e.get("identity") == company().identity_metadata, "信托、柜台、币种或单位冲突")
    checked = datetime.fromisoformat(e["checked_at"])
    require(checked.utcoffset() == timedelta(hours=8) and checked <= now, "核验日期或时区冲突")
    urls = URLS.copy()
    if "sgx_close" in e:
        from .providers.sg_close import verified
        proof = verified(KEY, e["sgx_close"])
        urls["quote"] = proof["url"]
        require(e["quote"]["price"] == proof["row"]["close"] and e["quote"]["observed"] == proof["cutoff"]
                and all(e["sources"]["quote"][k] == proof[k] for k in ("sha256", "retrieved")), "SGX 收盘凭据冲突")
    ids = ["2635853", "2635849", "2635852"]
    if "sg_directory" in e:
        from .providers.sg_reit import SG_NOTICES, SG_PAID, directory
        rows, source, holders = directory(e["sg_directory"], checked)
        require(source == e["sources"]["notices"] and holders == e["holder_notices"], "SGX 公告凭据冲突")
        ids = SG_NOTICES
        urls["notices"] = source["url"]
        for group in SG_PAID:
            for key in group:
                urls["distributions" if key == SG_PAID[0][0] else key] = rows[key]["url"]
    for key, url in urls.items():
        src = e["sources"][key]
        retrieved = datetime.fromisoformat(src["retrieved"])
        require(src["url"] == url and re.fullmatch("[a-f0-9]{64}", src["sha256"])
                and src["stale"] is False and src["refresh_failed"] is False
                and timedelta(0) <= now - retrieved < timedelta(days=1), f"{key} 来源缺失、过期或刷新失败")
    require(e["notice_ids"] == ids, "新增公告未审阅")
    q = e.get("quote") or {}
    require(positive(q.get("price")), "缺少有效报价")
    require((q["counter"], q["currency"], q["unit"], q["timezone"]) ==
            ("C38U", "SGD", "trust_unit", "Asia/Singapore"), "报价身份、币种、单位或时区冲突")
    t = datetime.fromisoformat(q["observed"])
    received = datetime.fromisoformat(e["sources"]["quote"]["retrieved"])
    require(t.utcoffset() == timedelta(hours=8) and t.weekday() < 5 and (t.hour == 17 or "sgx_close" in e)
            and t <= received and t <= checked and 0 <= (now.date() - t.date()).days <= 4,
            "报价非收盘时段、过期或日期冲突")
    b = e["book"]
    require(len(b.get("halves", [])) == 2, "缺连续两个半年的单位分派")
    require(b.get("group", {}).get("nav") and b.get("risk", {}).get("leverage_incl_jv"),
            "集团 NAV 或含合营杠杆缺失")
    a, s, u, r = (b[k] for k in ("group", "september", "latest", "risk"))
    require(b["currency"] == "SGD" and b["unit"] == "trust_unit" and b["dpu_unit"] == "SG cents", "分派币种或单位冲突")
    require(e["payments"] == PAYMENTS and sum(Decimal(x.split()[-1]) for x in e["payments"])
            == Decimal(str(b["halves"][1]["cents"])), "管理人分派期或提前分派核对失败")
    require(all(positive(h["cents"]) and h["distributed"] > h["capital"] + h["fee_units_expense"] > 0
                for h in b["halves"]), "经常性分派不足")
    require(a["assets"] > a["nav"] > 0 and round(a["nav"] * 1000 / a["issued"], 2) == a["nav_sgd"]
            and 0 < a["ex_distribution_sgd"] <= a["nav_sgd"], "集团 NAV 或除分派口径冲突")
    require(a["issued"] + s["acquisition"] + s["management"] == s["issued"]
            and s["issued"] + u["management"] == u["issued"] > 0, "单位增发链不一致")
    require(u["as_of"] <= t.date().isoformat() and (t.date() - datetime.fromisoformat(r["as_of"]).date()).days <= 120,
            "单位或业务更新与报价错期")
    require(0 < r["leverage_incl_jv"] < 1 and r["debt_incl_jv_bn"] >= r["debt_bn"] > 0
            and r["icr"] >= r["stressed_icr"] > 1 and 0 < r["fixed"] <= 1
            and r["maturity_years"] > 0 and r["wale"] >= 3, "杠杆、再融资压力或租约依据不足")
    require(round(a["npi"]/1000 + r["q3_npi_m"], 1) == r["nine_month_npi_m"]
            and round(r["floating_cost_100bp_m"]*1e8/s["issued"], 2) == r["dpu_loss_cents"],
            "物业净收入或利率敏感性无法勾稽")
    require(b == BOOK, "分派、资产、借款或份额与已核披露不符")


def calculate(e, rates):
    b = e["book"]
    u = b["latest"]["issued"]
    recurring = [(h["distributed"] - h["capital"] - h["fee_units_expense"]) * 1000 for h in b["halves"]]
    annual = 2 * min(recurring) / u
    anchor = b["group"]["ex_distribution_sgd"] * b["group"]["issued"] / u
    shock = b["risk"]["floating_cost_100bp_m"] * 1e6 / u
    require(all(positive(x) for x in rates) and 1 > rates[0] > rates[1] > rates[2], "要求折现率满足压力档 > 中档 > 乐观档 > 0")
    scenarios = {}
    for key, rate, bp, exit_ratio in zip(("low", "base", "high"), rates, (100, 50, 0), (.8, .9, 1.0)):
        dpu = annual - shock * bp / 100
        require(dpu > 0, "利率压力后分派非正")
        income = sum(dpu / (1 + rate)**year for year in (1, 2, 3))
        exit_sgd = anchor * exit_ratio
        terminal = exit_sgd / (1 + rate)**3
        scenarios[key] = dict(discount=rate, rate_shock_bp=bp, net_exit_ratio=exit_ratio, dpu=dpu,
                              distribution_yield=dpu/e["quote"]["price"], exit_sgd=exit_sgd,
                              income_pv=income, exit_pv=terminal, value_sgd=income + terminal)
    return dict(recurring_half_sgd=recurring, annual_dpu=annual, exit_anchor=anchor,
                horizon_years=3, growth=0, loss_100bp=shock, scenarios=scenarios)


def evaluate(inputs, rates=(.09, .07, .05), *, now=None):
    e = deepcopy(inputs)
    model = {}
    errors = []
    try:
        require(not e.get("failure"), e.get("failure"))
        validate(e, now or datetime.now(ZONE))
        model = calculate(e, rates)
    except KeyError as err:
        errors.append(f"已暂停估值，缺少必要字段 {err}")
    except (DataUnavailable, TypeError, ValueError, IndexError, AttributeError, ArithmeticError) as err:
        errors.append(f"已暂停估值，{err}")
    quote = e.get("quote") or {}
    summary = "CICT，SGX C38U，SGD/信托单位"
    if model:
        from .providers.sg_close import close_label
        source = close_label(e["sgx_close"]) if "sgx_close" in e else "管理人延迟报价"
        summary += (f"，{quote['observed']} {source} {quote['price']:.3f}，"
                    "采用截至 2026-06 的连续两半年、9 月业务更新和 11 月 23 日单位数")
        if "sg_directory" in e:
            summary += (f"。管理人页面曾返回空正文，按 {e['checked_at'][:10]} SGX 公告目录和六份分派原文"
                        "核对单位与分派，四月只计替代公告，影响分派及退出估值")
        if e.get("holder_notices"):
            summary += f"。另有 {len(e['holder_notices'])} 份大额持有人变动公告，不作为信托发行单位变动"
    evidence = dict(inputs=e, summary=summary, policy=POLICY, reject_if=REJECT, unit="SGD/trust_unit",
                    assumptions="较低半年经常性分派乘二，单位管理费按现金扣除，持有三年，年末等额分派，"
                                "按六月除分派净资产和最新单位数估计退出，不清算信托，不重估 Paragon 和 AST2",
                    limitations="浮息压力不含合营借款，退出折让含交易摩擦。除单纯大额持有人持仓变动外，公告列表变动即暂停重核")
    q = coverage(ROUTE if model else None, errors, evidence, True)
    if model:
        q["reason"] = "单位分派、再融资压力及除分派资产可复核，已形成三档单位价值"

    return dict(code=KEY, name=NAME, exchange="SGX", currency="SGD", instrument_type="reit",
                as_of=e.get("checked_at"), price=quote["price"] if model else None,
                valuation_basis=ROUTE if model else "unavailable", quality=q, model=model,
                status="ok" if model else "unavailable", discount_rates=list(rates))


def load(args):
    e = observe(Cache(offline=args.offline, force=args.refresh))
    unsupported = ("assumptions", "growth_from_quarters", "tech_inputs", "set", "driver", "peers")
    if any(getattr(args, k, None) for k in unsupported) or args.residual_per_unit is not None:
        e["failure"] = "新加坡信托不接受境内残值、增长、同业或企业模型输入"
    return evaluate(e, (args.sensitivity_hurdle, args.buy_hurdle, args.sell_hurdle))


def report(payload):
    # Rebuild before displaying any derived number. Never trust a saved grade or price grid.
    inputs = payload["quality"]["evidence"]["inputs"]
    current = evaluate(inputs, payload["discount_rates"])
    q, model = current["quality"], current["model"]
    lines = ["# 凯德综合商业信托 C38U.SI ｜ 分派与资产价值", "", coverage_text(q), "",
             "金额为新元/信托单位，使用分派收入与持有期末资产价值，不折现企业利润。"]
    if not model:
        lines.append("不展示旧价格或收益率。请重新核对柜台、公告、分派、负债及报价。")
    else:
        b = inputs["book"]
        h, a = b["halves"], b["group"]
        lines += ["", "## 现金流与退出依据", "",
                  "按归属期统计，2025 下半年分派 5.96 新分，2026 上半年 6.02 新分已含提前分派 3.98 和余款 2.04。",
                  "按以下顺序列示可分派收入、扣除的资本分派及视同现金支付的单位管理费（千新元）。"]
        for period, cash in zip(h, model["recurring_half_sgd"]):
            lines.append(f"- {period['start']} 至 {period['end']}，{period['distributed']:,} − "
                         f"{period['capital']:,} − {period['fee_units_expense']:,} = {cash/1000:,.0f}。")
        lines += [f"取较低半年乘二，除以 11 月 23 日的 {b['latest']['issued']:,} 单位，压力前年度分派 {model['annual_dpu']:.6f} 元。"
                  "未来单位管理费按现金成本处理，不另扣未来增发。",
                  f"6 月末集团 NAV {a['nav_sgd']:.2f} 元，扣分派后 {a['ex_distribution_sgd']:.2f} 元，"
                  f"按 {a['issued']:,} 单位折合最新单位数，退出基准 {model['exit_anchor']:.6f} 元。"
                  "未重估 7 月 Paragon 收购和 9 月 AST2 出售，未外推新增物业收入。该基准并非最新 NAV。",
                  "9 月末出租率 96.1%，加权平均剩余租期 3.1 年。借款 111 亿，含合营份额 119 亿，杠杆 39.7%，"
                  "固定利率占 76%，成本 2.8%，平均到期 4.2 年。含合营的 2026 至 2028 年到期额分别为 201、417、2,137 百万新元。",
                  "全债利率上行 100 基点时利息覆盖由 3.8 降至 2.9 倍。分派压力仅按非合营浮息借款每 100 基点年增 2,638 万元线性估计，"
                  "未涵盖全部续借风险。", "", "## 三年敏感性", "",
                  POLICY + "，参考租期持有三年，分派不增长，年末收取，第三年按表列净比例卖出单位，信托不清算。"
                  "价值为三笔分派及退出款的折现和，报价只用于计算年分派率。退出比例已含折让及交易摩擦假设，不保证成交。",
                  "", "| 情景 | 利率压力 bp | 折现率 | 净退出比例 | 年分派 | 分派率 | 退出款现值 | 每单位价值 |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|"]
        for key, label in (("low", "低"), ("base", "中"), ("high", "高")):
            v = model["scenarios"][key]
            lines.append(f"| {label} | {v['rate_shock_bp']} | {v['discount']:.2%} | {v['net_exit_ratio']:.0%} | "
                         f"{v['dpu']:.6f} | {v['distribution_yield']:.3%} | {v['exit_pv']:.4f} | {v['value_sgd']:.4f} |")
    lines += ["", "## 来源与限制", "", "拒算条件包括" + "、".join(REJECT) + "。",
              "最近三条非大额持有人变动公告与 11 月 23 日清单不一致时暂停估值，须重新核对。"]
    for key, src in inputs.get("sources", {}).items():
        lines.append(f"- [{key}]({src.get('url')})，抓取 {src.get('retrieved', '未知')}")
    for item in [*BOOK["halves"], BOOK["september"], BOOK["risk"], BOOK["latest"]]:
        src = item["source"]
        lines.append(f"- [CICT {src['published']}]({src['url']})，第 {src['pages']} 页，核验 {src['retrieved']}")
    return "\n".join(lines)
