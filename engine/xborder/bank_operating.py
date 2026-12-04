"""Auditable bank credit-flow and quarterly NIM proxies using existing F10 tables."""
from .bank_capital import observation, _issue, ISSUE_LABELS
from .util import parse_date

MAIN = "RPT_F10_FINANCE_MAINFINADATA"
INCOME = "RPT_F10_FINANCE_GINCOME"
POLICY = "XBorder 银行经营代理 v1 / 2026-12-04（研究假设）"
NIM_POLICY = "XBorder NIM频率感知 v3 / 2026-12-04（研究假设；季度、半年、年度依次选择）"


def obs(row, field, table=MAIN, ratio=False):
    return {**observation(row, field, ratio), "source": f"Eastmoney F10 {table}"}


def usable(item, cutoff):
    return _issue(item, cutoff) is None


def indexed(rows, cutoff):
    result = {}
    for row in rows:
        period = str(row.get("REPORT_DATE") or "")[:10]
        dates = [parse_date(str(row.get(k) or "")[:10]) for k in ("REPORT_DATE", "NOTICE_DATE", "UPDATE_DATE")]
        # Never select a later report or restatement for an earlier anchor.
        if cutoff and all(dates) and any(d > cutoff for d in dates):
            continue
        if period in result:
            raise ValueError(f"银行同报告期重复记录冲突：{period}")
        if parse_date(period):
            result[period] = row
    return dict(sorted(result.items()))


def operating_inputs(main_rows, income_rows, cutoff, income_error=None):
    main, income = indexed(main_rows, cutoff), indexed(income_rows, cutoff)
    credit, nim, quality = [], [], []
    for period, row in main.items():
        year, month = int(period[:4]), int(period[5:7])
        if month not in (3, 6, 9, 12):
            continue
        prior = main.get(f"{year-1}-12-31", {})
        inputs = dict(loss=obs(income.get(period, {}), "CREDIT_IMPAIRMENT_LOSS", INCOME),
                      opening_loans=obs(prior, "GROSSLOANS"), closing_loans=obs(row, "GROSSLOANS"),
                      loss_yoy=obs(income.get(period, {}), "CREDIT_IMPAIRMENT_LOSS_YOY", INCOME, True))
        issues = {k: _issue(v, cutoff) for k, v in inputs.items() if k != "loss_yoy"}
        for key in ("opening_loans", "closing_loans"):
            if issues[key] is None and inputs[key]["value"] <= 0:
                issues[key] = "invalid_nonpositive_balance"
        valid = not any(issues.values())
        average = (inputs["opening_loans"]["value"] + inputs["closing_loans"]["value"]) / 2 if valid else None
        credit.append(dict(as_of=period, year=year, period=f"{year}Q{month//3}",
            value=inputs["loss"]["value"] / average * 12 / month if valid else None,
            average_loans=average, annualization=12/month, basis="group_credit_impairment_over_average_gross_loans",
            status="proxy" if valid else "unavailable", inputs=inputs, input_issues=issues,
            reason=income_error or ("集团信用减值包含非贷款损失；不是披露贷款信用成本率" if valid else "同期期初/期末贷款或累计信用减值证据缺失/无效")))
        cumulative = obs(row, "NET_INTEREST_MARGIN", ratio=True)
        previous_date = f"{year}-{month-3:02d}-" if month > 3 else None
        previous = next((r for p, r in main.items() if previous_date and p.startswith(previous_date)), {})
        previous_nim = obs(previous, "NET_INTEREST_MARGIN", ratio=True)
        valid_nim = usable(cumulative, cutoff) and (month == 3 or usable(previous_nim, cutoff))
        quarter = month // 3
        value = quarter*cumulative["value"] - (quarter-1)*previous_nim["value"] if valid_nim and quarter > 1 else cumulative["value"] if valid_nim else None
        nim.append(dict(as_of=period, year=year, period=f"{year}Q{quarter}", value=value,
            cumulative=cumulative, previous_cumulative=previous_nim if quarter > 1 else None,
            basis="equal_weight_single_quarter_proxy", status="proxy" if valid_nim else "unavailable",
            formula="q*NIM_YTD(q)-(q-1)*NIM_YTD(q-1)", policy=POLICY))
        quality.append(dict(as_of=period, npl=obs(row, "NONPERLOAN", ratio=True),
            npl_balance=obs(row, "NON_PERFORMING_LOAN"),
            prior_year_npl_balance=obs(main.get(f"{year-1}{period[4:]}", {}), "NON_PERFORMING_LOAN"),
            provision=obs(row, "LOAN_PROVISION_RATIO", ratio=True), coverage=obs(row, "RISK_COVERAGE", ratio=True)))
    latest = next(reversed(main), None) if main else None
    row, inc = main.get(latest, {}), income.get(latest, {})
    deposits = dict(status="unavailable", value=None, as_of=latest or "未知",
        deposits=obs(row, "TOTALDEPOSITS"), interest_expense=obs(inc, "INTEREST_EXPENSE", INCOME),
        reason="存款专属利息支出不可得；INTEREST_EXPENSE为集团全部利息支出，不能除以存款冒充存款成本")
    return dict(credit=credit, nim=nim, quality=quality, deposit_cost=deposits,
                income_error=income_error, source=f"Eastmoney F10 {MAIN} + {INCOME}", policy=POLICY)


def _receipt(code, text, data, period, action, status="proxy"):
    return dict(code=code, severity="warning", status=status, action=action,
        trigger="bank_operating_evidence", user_text=text, reason=text,
        original_input=data, replacement_input=None, source=f"Eastmoney F10 {MAIN} + {INCOME}",
        as_of=period, policy=POLICY, affected=["银行显式期利润", "DPS", "买入价", "隐含折现率"])


def nim_calibration(points, cutoff):
    """Select dated evidence at its actual frequency; never fill missing quarters."""
    eligible, excluded = [], []
    for p in sorted(points, key=lambda p: p["as_of"]):
        item = p["cumulative"]
        issue = _issue(item, cutoff)
        if issue is None and item["value"] <= 0:
            issue = "invalid_nonpositive_nim"
        if issue is None and (cutoff - parse_date(p["as_of"])).days > 730:
            issue = "stale_calibration_window"
        if issue:
            excluded.append(dict(as_of=p["as_of"], issue=issue, input=item))
        else:
            eligible.append(p)
    quarters = eligible[-4:]
    ordinals = [int(p["as_of"][:4])*4 + int(p["as_of"][5:7])//3 for p in quarters]
    complete = len(quarters) == 4 and ordinals == list(range(ordinals[0], ordinals[0]+4))
    complete = complete and all(p.get("value") is not None and p["value"] > 0 and
        (p.get("previous_cumulative") is None or usable(p["previous_cumulative"], cutoff)) for p in quarters)
    # Do not select an old complete run when newer evidence has a missing quarter.
    known_periods = [p["as_of"] for p in points if cutoff and parse_date(p["as_of"]) <= cutoff
                     and not any((parse_date(p["cumulative"].get(k, "")) or cutoff) > cutoff
                                 for k in ("notice_date", "update_date"))]
    complete = complete and quarters[-1]["as_of"] == max(known_periods, default="")
    if complete:
        basis, selected, x = "quarterly_approx", quarters, ordinals
        reason = "最近4个连续季度及所需前期累计NIM有效"
    else:
        selected = [{**p, "value": p["cumulative"]["value"], "basis": "semiannual"}
                    for p in eligible if p["as_of"][5:10] in ("06-30", "12-31")][-4:]
        half_year = len(selected) >= 2 and any(p["as_of"].endswith("06-30") for p in selected)
        if half_year:
            basis = "semiannual"
            x = [int(p["as_of"][:4])*2 + int(p["as_of"][5:7])//6 for p in selected]
            reason = "季度披露不足，采用至少2个有效H1/FY累计观测校准"
        else:
            selected = [{**p, "basis": "annual"} for p in selected if p["as_of"].endswith("12-31")]
            basis = "annual" if len(selected) >= 2 else "unavailable"
            x = [int(p["as_of"][:4]) for p in selected]
            reason = ("季度、半年披露不足，采用至少2个有效年度NIM校准" if basis == "annual" else
                      "有效NIM不足4个连续季度、2个H1/FY或2个年度观测；缺失、失效或全部过期，不回填未来数据")
    slope, declining = None, None
    if basis != "unavailable":
        values = [p["value"] for p in selected]
        mean_x = sum(x)/len(x)
        slope = sum((i-mean_x)*v for i, v in zip(x, values))/sum((i-mean_x)**2 for i in x)
        if basis == "quarterly_approx":
            declining = all(b < a-1e-12 for a, b in zip(values, values[1:]))
    return dict(basis=basis, points=selected, slope=slope, consecutive_decline=declining,
        slope_unit={"quarterly_approx": "fraction_per_quarter", "semiannual": "fraction_per_half_year", "annual": "fraction_per_year"}.get(basis),
        reason=reason, excluded=excluded, policy=NIM_POLICY, max_age_days=730)


def operating_context(history, panel, quarterly=True):
    data = panel.get("tier2", {}).get("operating_inputs") or {}
    anchor = history.latest.period_end.isoformat()
    credit = data.get("credit", [])
    annual = [p for p in credit if p["as_of"].endswith("12-31") and p["as_of"] <= anchor][-7:]
    base = next((p for p in annual if p["as_of"] == anchor), {})
    anchor_nim = next((p["cumulative"] for p in data.get("nim", []) if p["as_of"] == anchor), {})
    valid_annual = [p for p in annual if p.get("value") is not None]
    reasons = []
    if not usable(anchor_nim, history.current_price_date) or anchor_nim["value"] <= 0:
        reasons.append("基期年度NIM缺失或失效，不能使用其他年份缩放利润")
    if len(valid_annual) < 3 or base.get("value") is None:
        reasons.append("信用成本需至少3个有效年度及估值基期同口径损失/平均贷款；不回退拨贷比或零成本")
    if any(issue not in (None, "missing") for p in annual for issue in p.get("input_issues", {}).values()):
        reasons.append("历史信用成本来源失败、过期、日期未知或输入无效；不能当普通缺字段跳过")
    for p in valid_annual:
        if any(not usable(v, history.current_price_date) for k, v in p["inputs"].items() if k != "loss_yoy"):
            reasons.append("信用成本来源失败、过期或日期不可用")
    latest_credit = credit[-1] if credit else {}
    q = data.get("quality", [])
    current = q[-1] if q else {}
    as_of = current.get("as_of", "未知")
    years = [p for p in q if p["as_of"][4:] == as_of[4:] and int(p["as_of"][:4]) >= int(as_of[:4])-2] if q else []
    npl_ok = len(years) == 3 and all(usable(p["npl"], history.current_price_date) for p in years)
    direction = "不可得"
    if npl_ok:
        vals = [p["npl"]["value"] for p in years]
        direction = "上升" if vals[-1] > vals[0] else "下降" if vals[-1] < vals[0] else "持平"
    balance, prior = current.get("npl_balance", {}), current.get("prior_year_npl_balance", {})
    yoy = balance["value"] / prior["value"] - 1 if usable(balance, history.current_price_date) and usable(prior, history.current_price_date) and prior["value"] > 0 else None
    coverage = []
    for key, label in (("provision", "拨贷比"), ("coverage", "拨备覆盖率")):
        item = current.get(key, {})
        coverage.append(f"{label}{item['value']:.2%}" if usable(item, history.current_price_date) else f"{label}不可得（未用不良率替代）")
    latest_text = f"{latest_credit['value']:.3%}" if latest_credit.get("value") is not None else "不可得"
    text = (f"信用成本使用集团信用减值/期初期末平均贷款代理，非贷款专属信用成本；{anchor}为利润桥基期，"
            f"最新{latest_credit.get('as_of', '未知')}年化率{latest_text}，累计值乘12/报告月份。"
            f"历史有效年度{len(valid_annual)}/{len(annual)}个；缺失年份不补零，逐期输入保留于JSON。"
            "情景用有效年度P80/中位/P20，仅扣相对基期的成本差额（可为负），不重复扣基期减值。"
            f" {as_of}同季近3年不良率方向{direction}；不良余额同比{format(yoy, '.2%') if yoy is not None else '不可得'}；"
            + "；".join(coverage) + "。关注/早逾期/新增不良不可得，趋势仅作风险提示，未捏造损失迁徙。"
            f" 来源{MAIN}/{INCOME}；{POLICY}。")
    c = _receipt("B03", text, data, as_of, "replace_provision_stress")
    c["replacement_input"] = dict(baseline=base, annual_sample=valid_annual, npl_direction=direction, npl_balance_yoy=yoy)
    receipts = [c]
    window = data.get("nim", [])[-4:]
    slope, declining = None, None
    selection = dict(basis="annual_control")
    if quarterly:
        selection = nim_calibration(data.get("nim", []), history.current_price_date)
        window, slope, declining = selection["points"], selection["slope"], selection["consecutive_decline"]
        basis = selection["basis"]
        if basis == "unavailable":
            reasons.append(selection["reason"])
        description = ("原字段为累计年化NIM；以q×累计NIM−(q−1)×上期累计NIM得到等权单季近似，"
            "假设年内平均生息资产不变，非披露单季值；未取得生息资产权重及重分类调节。" if basis == "quarterly_approx" else
            "NIM 为半年频，趋势粒度较粗；使用H1/FY披露的累计年化水平校准，不伪造Q1/Q3或独立下半年值；"
            "半年斜率仅描述趋势，不触发单季连续下行增长约束。" if basis == "semiannual" else
            "NIM 为年度频，季度及半年披露不足；使用有效年度累计年化水平校准，不补造季/半年值；年度斜率不触发单季连续下行增长约束。" if basis == "annual" else "NIM证据不足，已暂停估价。")
        unit = {"quarterly_approx": "个百分点/季", "semiannual": "个百分点/半年", "annual": "个百分点/年"}.get(basis, "")
        labels = {**ISSUE_LABELS, "stale_calibration_window": "超出730天校准窗", "invalid_nonpositive_nim": "NIM非正值"}
        excluded_reasons = "、".join(sorted({labels[p['issue']] for p in selection['excluded']})) or "无"
        text = (f"NIM校准截至{window[-1]['as_of'] if window else '未知'}；basis={basis}。{description}"
            f"斜率{format(slope*100, '.4f')+unit if slope is not None else '不可得'}；"
            + ("单季连续下行状态未知。" if declining is None else
               "近似单季连续下行，显式期正增长上限降为0，负增长保留。" if declining else
               "未触发连续下行降级；不等于已确认息差改善。")
            + f"校准仅用报价日前730天内且来源有效的观测；排除{len(selection['excluded'])}项，原因：{excluded_reasons}；逐项原始值见JSON。"
            + f"存款成本不可得：{data.get('deposit_cost', {}).get('reason', '缺少存款及专属利息证据')}。"
            f" 来源{MAIN}/{INCOME}；{NIM_POLICY}。")
        n = _receipt("B04", text, dict(nim=data.get("nim", []), deposit_cost=data.get("deposit_cost")),
                     window[-1]["as_of"] if window else "未知", "frequency_aware_nim")
        n.update(basis=basis, policy=NIM_POLICY, reason=selection["reason"])
        n["replacement_input"] = {**selection, "growth_ceiling": 0 if declining else None}
        receipts.append(n)
    if reasons:
        for receipt in receipts:
            receipt.update(status="unavailable", severity="error", action="pause_valuation")
            receipt["user_text"] = "银行模型已暂停估价：" + "；".join(reasons) + "。" + receipt["user_text"]
    return dict(status="unavailable" if reasons else "proxy", reason="；".join(reasons) + ("；未使用工业财务代理替代" if reasons else ""), caveats=receipts,
        baseline=base, annual=valid_annual, nim_window=window, slope=slope, declining=declining,
        anchor_nim=anchor_nim, nim_basis=selection["basis"])
