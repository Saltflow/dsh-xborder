"""Request-time availability policy; raw observations are never imputed."""
from copy import deepcopy
from datetime import date
from math import isfinite

from .config import Settings
from .models import Assumptions, Projection, ProjectionYear

POLICY = 'XBorder 可用性保守降级 v1 / 2026-12-11（研究假设）'
CORE = ('revenue', 'net_income', 'equity')


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def anchor(history):
    quote = history.current_price_date
    return next((y for y in reversed(history.years) if isinstance(quote, date)
        and y.currency == history.company.financial_currency and y.period_end <= quote
        and (not y.filing_date or y.filing_date <= quote)
        and any(finite(getattr(y, k)) for k in CORE)), None)


def hard_reasons(history):
    from .fx import cny_per_unit
    from .shares import share_basis
    reasons = []
    unpriced = (history.current_price is history.current_price_fin is None
                and history.source_notes.get("quote_unavailable") == str(history.current_price_date))
    if not unpriced and (not finite(history.current_price) or history.current_price <= 0):
        reasons.append(dict(category='price', reason='没有有效现价', value=history.current_price))
    shares = share_basis(history) if history.years else {}
    if not finite(shares.get('selected_value')) or shares['selected_value'] <= 0:
        reasons.append(dict(category='shares_identity', reason='没有通过身份/口径校验的股本', evidence=shares))
    if not any(finite(getattr(y, k)) for y in history.years for k in CORE):
        reasons.append(dict(category='core_financials', reason='收入、归母净利、归母权益三者均不可得'))
    elif anchor(history) is None:
        reasons.append(dict(category='currency_period', reason='没有报价日前可得、币种一致的核心财务期间'))
    if (history.company.financial_currency not in cny_per_unit() or history.company.price_currency not in cny_per_unit()
            or not finite(history.fx_current) or history.fx_current <= 0
            or (not unpriced and not finite(history.current_price_fin)) or not isinstance(history.current_price_date, date)):
        reasons.append(dict(category='currency_period', reason='报价日、财报币种或换算口径无法成立'))
    return reasons


def soften(caveats):
    """Only called inside an explicitly disclosed valuation-only copy."""
    return [{**c, 'action':'degraded_input', 'severity':'warning', 'original_user_text':c['user_text'],
             'user_text':f"{c['code']} 原路径输入受限；已转财务代理，原始原因见降级证据。"}
            if c.get('action') == 'pause_valuation' and c.get('code') != 'A02' else c for c in caveats]


def view(history):
    result = deepcopy(history)
    selected = anchor(history)
    result.years = [y for y in result.years if y.period_end <= selected.period_end]
    result.source_notes['valuation_only_policy'] = POLICY
    # Do not pair a later TTM period with this annual conservative anchor.
    result.ttm_revenue = result.ttm_net_income = None
    result.interim_balances = []
    return result


def proxy_assumptions(history):
    y = anchor(history)
    if not all(finite(getattr(y, k)) for k in CORE) or y.revenue <= 0:
        return None
    margin = y.net_income / y.revenue
    observed_roe = y.net_income / y.equity if y.equity > 0 else None
    roe = min(.05, observed_roe) if observed_roe and observed_roe > 0 else .01
    scenarios = {name:dict(revenue_growth=0., net_margin=margin*scale,
        reinvestment_roe=roe, perpetual_growth=0.) for name, scale in
        zip(('low','base','high'), (.5,.75,1.) if margin >= 0 else (1.5,1.25,1.))}
    return Assumptions(sector='generic', **scenarios, fixed=dict(transition_years=1),
        diagnostics={}, rationale=dict(policy=POLICY,
        growth='不假设收入扩张或永续增长；这是模型假设，不是缺失增长观测为零',
        margin='正利润率按观测的50%/75%/100%；亏损按150%/125%/100%，不强行转盈',
        funding='不动用未核验现金；归母利润已含融资成本，不另假设零债务',
        roe='正归母ROE与5%取低；不可得时仅用1%再投资参数，不写入历史ROE'))


def core_model(history, years):
    """Existing finite-period distribution discounting, no imputed history."""
    from .cashflow import anniversary_period
    y = anchor(history)
    field = next(k for k in ('net_income','equity','revenue') if finite(getattr(y, k)))
    value = getattr(y, field)
    earnings = max(value, 0.) * (1. if field == 'net_income' else .01)
    shares = history.valuation_shares
    projections, scenarios = {}, {}
    reason = (f'仅用FY{y.year} {field}={value:g} {y.currency}；'
        + ('归母利润为观测值' if field == 'net_income' else '按核心金额1%假设年度盈利，不是已披露利润')
        + '；仅将盈利的10%/20%/30%作为可分派现金假设，亏损/负权益不产生分派；'
        f'只计未来{years}年，期后价值不计，不使用未知现金/债务余额。不是经验证的估值下界。')
    for name, fraction in zip(('low','base','high'),(.1,.2,.3)):
        cash = earnings * fraction
        rows = [ProjectionYear(year=anniversary_period(history.current_price_date,i)['year'],
            revenue=y.revenue, net_income=y.net_income, equity=y.equity, eps=None, bvps=None,
            dps=cash/shares, fcf=cash, shares=shares) for i in range(1,years+1)]
        projections[name] = Projection(scenario=name,label=name,years=rows,assumptions={},
            cash_flow_basis='dps',terminal_mode='finite_explicit_zero',perpetual_growth=0.,
            warnings=[reason],bridge=dict(terminal_basis='核心字段保守估计：有限期，期后价值不计',
                core_input=dict(field=field,value=value,period=y.period_end.isoformat(),currency=y.currency),
                assumed_cash_conversion=fraction,assumed_earnings=earnings,policy=POLICY))
        scenarios[name] = dict(label=name,drivers={},calibration=dict(policy=POLICY))
    return dict(profile='statement',profile_label='财务代理（核心字段保守估计）',status='ok',
        core_only=True,projections=projections,scenarios=scenarios,reason=reason,caveats=[])


def build_fallback(bundle, settings, route=None, overrides=None):
    from .drivers import build_driver_model
    from .valuation import evaluate
    history = view(bundle.target)
    assumptions = proxy_assumptions(history)
    attempts = []
    if route != 'core_estimate' and assumptions is not None:
        model = build_driver_model(history, dict(profile='statement',research_profile='generic',tier2={}),
            assumptions,settings.forecast_years,overrides={'available_cash_fin':0., **(overrides or {})})
        values = evaluate(history,assumptions,settings,model) if model and model.get('status')=='ok' else {}
        if values:
            return model, values, assumptions, 'statement_proxy', attempts
        attempts.append((model or {}).get('valuation_error') or (model or {}).get('reason') or 'statement未能出价')
    else:
        attempts.append('statement缺少同期间收入/归母利润/权益，使用可得核心字段')
    model = core_model(history,settings.forecast_years)
    assumptions = Assumptions(sector='generic',base={},low={},high={},diagnostics={})
    return model,evaluate(history,assumptions,settings,model),assumptions,'core_estimate',attempts


def settings_for(bundle):
    return Settings(offline=True,forecast_years=bundle.forecast_years,
        buy_hurdle=bundle.hurdles['buy'],sell_hurdle=bundle.hurdles['sell'],
        sensitivity_hurdle=bundle.hurdles['sensitivity'],hurdle_grid=tuple(bundle.hurdles['grid']))


def attach(bundle):
    if not bundle.availability_policy or bundle.target.company.is_etf or not bundle.driver_model:
        return  # Old frozen recipes keep their explicit previous policy.
    history = bundle.target
    hard = hard_reasons(history)
    bundle.caveats = [c for c in bundle.caveats if c.get('code') not in ('Q01','U01')]
    original = bundle.driver_model
    prior = next((c for c in bundle.caveats if c.get('code')=='D02'), None)
    if hard:
        bundle.valuations,bundle.sensitivity,bundle.heatmap,bundle.cross_check={},[],{},{}
        bundle.workbench = {}
        bundle.valuation_basis = 'unavailable'
        text='已暂停估价：'+'；'.join(r['reason'] for r in hard)
        bundle.driver_model={**original,'status':'unavailable','scenarios':{},'projections':{},'reason':text}
        bundle.model_failure=[text]
        # No replacement was used: retain the original evidence wording here.
        bundle.caveats=[{**c, 'action':'unavailable_evidence', 'severity':'warning'}
            if c.get('action')=='pause_valuation' and c.get('code')!='A02' else c for c in bundle.caveats]
        bundle.caveats.append(dict(code='U01',action='pause_valuation',severity='error',status='hard_refusal',
            trigger=[r['category'] for r in hard],user_text=text,reason=text,original_input=hard,replacement_input=None,
            source=POLICY,as_of=str(history.current_price_date),affected=['全部估值']))
    elif len(bundle.valuations) != 3 or (prior is None and any(c.get('action')=='pause_valuation' for c in bundle.caveats)):
        if history.current_price is None or original.get("requires_specialized_model") or bundle.industry.get("profile") == "holding":
            # Keep the computed drivers for audit. A financial proxy cannot carry a physical price.
            reason = original.get("valuation_error") or original.get("reason") or next(
                (c["user_text"] for c in bundle.caveats if c.get("action") == "pause_valuation"),
                "指定模型未形成完整三情景估值")
            text = f"已暂停估价，正式配方不使用财务代理。{reason}"
            bundle.valuation_basis = "unavailable"
            bundle.valuations, bundle.sensitivity, bundle.heatmap, bundle.cross_check = {}, [], {}, {}
            bundle.model_failure = [text, *bundle.model_failure]
            bundle.quality = dict(grade=None, status="stopped", summary=text, selected_route="specialized",
                                  policy=POLICY, hard_conditions=[])
            bundle.caveats.insert(0, dict(code="Q01", severity="error", action="pause_valuation",
                                          status="stopped", user_text=text, reason=reason, source=POLICY,
                                          as_of=str(history.current_price_date), affected=["全部估值"]))
            return
        before = deepcopy(bundle.caveats)
        model,values,assumptions,route,attempts=build_fallback(bundle,settings_for(bundle))
        if len(values) != 3:
            raise ValueError('可用性策略实现错误：核心输入有效但保守路径未形成三情景')
        label='降级：原模型输入不足；'+('财务代理（核心字段保守估计）' if route=='core_estimate' else '财务代理')
        reason=original.get('reason') or original.get('valuation_error') or '原模型未形成三情景'
        selected=anchor(history)
        scope = reason.replace("未使用工业财务代理替代", "银行专用计算已停止")
        text = (f'{label}。原路径 {original.get("profile")} 未定价。{scope}。'
                f'另用 FY{selected.year} {selected.currency} 做降级参考，缺项保持未知，不给买卖判断。')
        detail=dict(original_model=original.get('profile'),original_reason=reason,original_caveats=before,
            original_diagnostics=deepcopy(bundle.diagnostics),original_assumptions=deepcopy(bundle.assumptions.rationale),
            attempts=attempts,selected_route=route,anchor=selected.to_dict(),assumptions=assumptions.rationale,
            core_estimate=model.get('reason') if route=='core_estimate' else None,policy=POLICY)
        detail['display_text']=text+' '+(model.get('reason','') if route=='core_estimate' else str(assumptions.rationale))
        d=dict(code='D02',severity='warning',action='use_financial_proxy',status=route,trigger='model_inputs_unavailable',
            user_text=text,reason=reason,original_input=before,replacement_input=detail,source_detail=detail,
            source=POLICY,as_of=selected.period_end.isoformat(),affected=['三情景价格','模型名称','隐含折现率','质量等级'])
        bundle.driver_model={**model,'profile_label':label,'availability_route':route}
        bundle.valuations,bundle.assumptions=values,assumptions
        bundle.diagnostics=assumptions.diagnostics
        bundle.valuation_basis = route
        bundle.cross_check, bundle.sensitivity, bundle.heatmap, bundle.workbench = {}, [], {}, {}
        bundle.model_failure = []
        bundle.data_notes = [n for n in bundle.data_notes if '已停止估值' not in n] + [text]
        bundle.caveats=[c for c in soften(before) if c.get('code') not in ('T01','D02')]+[d]
        prior=d
    else:
        bundle.caveats=soften(bundle.caveats)
    if (not hard and prior and prior.get('status') in ('statement_proxy', 'core_estimate')
            and bundle.driver_model.get("profile") == "statement"):
        # Repair legacy display text without changing the archived failure evidence.
        old = "未使用工业财务代理替代"
        if old in prior.get("user_text", ""):
            detail = prior.get("source_detail") or {}
            def explain(value):
                return value.replace(old, "银行模型已停止，以下财务代理仅供参考")
            bundle.caveats = [
                dict(c, user_text=explain(c["user_text"]),
                     source_detail=dict(detail, display_text=explain(detail.get("display_text", ""))))
                if c.get("code") == "D02" else c for c in bundle.caveats]
            bundle.data_notes = [explain(n) for n in bundle.data_notes]
        for value in bundle.valuations.values():
            value.zone, value.distance, value.distance_kind = "unknown", None, "unknown"
        bundle.valuation_basis = prior["status"]
        bundle.caveats=[{**c,'user_text':'原模型增长校准（不用于本次代理定价）：'+c['user_text']}
            if c.get('code')=='G01' and not c['user_text'].startswith('原模型增长校准') else c for c in bundle.caveats]
    y=anchor(history)
    missing=[k for k in CORE if y is None or not finite(getattr(y,k))]
    secondary=[k for k in ('cash','debt','cfo','capex','payout') if y is None or not finite(getattr(y,k,None))]
    profile=bundle.driver_model.get('profile')
    proxy=profile in ('statement','insurance') or prior is not None or bool(bundle.driver_model.get('usability'))
    grade=None if hard else 'C' if proxy and (len(missing+secondary)>=2 or (prior or {}).get('status')=='core_estimate') else 'B' if proxy or missing else 'A'
    summary=('硬拒绝：'+'；'.join(r['reason'] for r in hard) if hard else
        ('财务代理且多项缺失或核心字段保守估计，缺项见展开证据' if grade=='C' else '财务代理或部分降级；原始缺项仍保留' if grade=='B' else '专用模型可运行，核心财务齐全'))
    if profile == 'holding' and not hard:
        grade, summary = 'B', '控股模型可运行，处置后首年回款与期后净现金含估算，见回款核对'
    bundle.quality=dict(grade=grade,status='stopped' if hard else 'degraded' if grade in ('B','C') else 'normal',
        summary=summary,hard_conditions=hard,missing_core_fields=missing,missing_secondary_fields=secondary,policy=POLICY,
        selected_route=(prior or {}).get('status') or ('existing_proxy' if proxy else 'specialized'))
    # Existing proxies already priced before this policy retain their exact prices.
    if proxy and not hard and prior is None:
        bundle.caveats.append(dict(code='D02',severity='warning',action='retain_disclosed_proxy',status='existing_proxy',
            trigger='existing_financial_proxy',user_text='财务代理：保留原已出价路径，未改专用模型为正常结果。'+summary,
            reason=summary,original_input=dict(profile=profile),replacement_input=None,source=POLICY,
            as_of=str(history.current_price_date),affected=['模型标注','质量等级']))
    bundle.caveats.insert(0,dict(code='Q01',severity='info' if grade=='A' else 'warning',action='disclose_quality',
        status=bundle.quality['status'],trigger='quality_classification',user_text=f"质量等级 {grade or '不可计算'}：{summary}。",
        reason=summary,source=POLICY,as_of=str(history.current_price_date),quality=bundle.quality,affected=['报告摘要']))
