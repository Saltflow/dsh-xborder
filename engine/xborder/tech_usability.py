"""Explicit r16-approved route changes over saved evidence, with no IO in replay."""
import json
from copy import deepcopy
from .tech_cash_source import POLICY


def receipt(history):
    return json.loads(history.source_notes.get('tech_cash_supplement') or '{}')


def cash_state(history):
    """Final values determine completeness; fills describe mutations, not availability."""
    proof=receipt(history);periods={y.year:y for y in history.years}
    years=list(range(history.latest.year-2,history.latest.year+1));values={};missing={};origins=set();official=[]
    observations=proof.get('official_observations',{})
    for year in years:
        y=periods.get(year);values[str(year)]={};absent=[]
        for field in ('cfo','capex'):
            value=getattr(y,field,None);key=f'FY{year}.{field}'
            values[str(year)][field]=dict(value=value,source=y.sources.get(field,'未知') if y else '缺财年')
            if value is None:absent.append(field);continue
            fills=[f for f in proof.get('fills',[]) if f.get('year')==year and f.get('field')==field and f.get('value')==value]
            origin=fills[-1].get('origin','unknown') if fills else 'existing_input'
            source=json.loads(y.sources.get('cashflow_evidence') or '{}')
            if not fills and source.get('status')=='ok' and source.get('fields',{}).get(field,{}).get('value')==value:
                origin='original_currency_statement'
                values[str(year)][field]['source']={k:source.get(k) for k in ('table','url','retrieved_at','sha256','currency','accounting_standard')}
            origins.add(origin)
            observed=observations.get(str(year),observations.get(year,{})).get(field,{})
            if observed.get('value')==value and any(r.get('round')==1 and r.get('status')=='ok' and r.get('source') for r in proof.get('rounds',[])):
                official.append(key)
            values[str(year)][field]['origin']=origin
        if absent:missing[str(year)]=absent
    full=not missing;prefix=f"补数期间 FY{years[0]}–FY{years[-1]}"
    if full and origins and all(o.startswith('official_') for o in origins):
        text=prefix+' 已按官方原表补齐 CFO/capex。'
    elif full:
        text=prefix+' 最终对象中的 CFO/capex 已齐；各字段实际来源见最终数据状态。'
        if origins=={'original_currency_statement'}:text+='三年数据均已由原币结构化现金流接口取得。'
    else:
        text=prefix+' 尚未补齐；缺项：'+'；'.join('FY'+y+' '+ '/'.join(fields) for y,fields in missing.items())+'。'
    if len(official)==6:text+='上述三年六项数值已与本轮官方原表逐值核对一致；这不表示本轮重新填入了全部数值。'
    if 'calculated_indicator' in origins:text+='其中按指标计算CFO，非直接披露值；未推算capex。'
    text+='缺项未补零，未将A股CNY换汇填入。'
    return dict(years=years,status='complete' if full else 'missing' if all(v['value'] is None for r in values.values() for v in r.values()) else 'partial',
                values=values,missing=missing,official_verified_fields=official,user_text=text)


def disclose(model,history,route,attempts):
    proof=receipt(history)
    if not proof:return model
    years=[y.year for y in history.years[-3:]]
    label='财务代理（原科技周期模型不可用）' if route=='statement_proxy' else '科技周期财务代理（short_window：两年校准）' if route=='short_window' else '科技周期财务代理'
    text=f"{label}；补数期间FY{years[0]}–FY{years[-1]}，币种{history.company.financial_currency}。"
    final=cash_state(history);text+=final['user_text']
    if route=='short_window':text+=f"排除FY{years[0]}，原因：{attempts[0]['reason']}；CFO/capex及利润率按最近两年中位数校准，周期代表性降低；收入CAGR仍需四期，最新年度锚未降级。"
    if route=='statement_proxy':
        text+=' 原模型停止原因：'+attempts[-1]['reason']+'。'
        text+='代理以收入、利润及再投资ROE估算现金，不代表已验证科技资本开支路径；资金可动用性未核实，代理按不动用现有现金的研究假设，非零现金事实。'
        text+='增长资金若不足，沿既有statement模型假设按现价增发并计入摊薄；这不是已承诺融资或公司计划，不能据此断言实际可融资；未假设无限续贷。'
    if model.get('status')!='ok':text+=' 已暂停估价：'+str(model.get('reason') or model.get('status'))+'；未保留旧价格。'
    detail=dict(policy=POLICY,route=route,original_model='tech_cycle',selected_model=model.get('profile'),
        attempts=attempts,supplement=proof,final_cash_state=final,affected=['科技校准','三情景价格','隐含折现率','模型名称'],user_text=text)
    model.update(profile_label=label,usability=detail)
    c=dict(code='T01',severity='warning',action='use_financial_proxy' if route=='statement_proxy' else 'use_short_window' if route=='short_window' else 'use_supplemented_cash',
        status=route,trigger=attempts[-1]['reason'] if attempts else 'cash_source_missing',user_text=text,
        source=POLICY,as_of=history.current_price_date.isoformat(),reason=detail['trigger'] if 'trigger' in detail else (attempts[-1]['reason'] if attempts else '按来源补齐'),
        original_input=proof.get('requested'),replacement_input=proof.get('fills'),affected=detail['affected'],
        source_detail=dict(display_text=text,**detail),policy=POLICY)
    if model.get('status')!='ok':c.update(severity='error',action='pause_valuation')
    model['caveats']=[c for c in model.get('caveats',[]) if c.get('code')!='T01']+[c]
    return model


def choose(history,panel,assumptions,forecast_years,overrides,primary):
    from . import tech_cycle
    from .drivers import build_driver_model
    if not receipt(history):return primary
    if primary.get('status')=='ok':
        return disclose(primary,history,'short_window' if panel.get('tech_calibration_window')==2 else 'tech_cycle',panel.get('tech_route_attempts',[]))
    attempts=[dict(route='tech_cycle',reason=primary.get('reason'),status=primary.get('status'))]
    if primary.get('status')=='growth_unmodelled' or overrides:
        return disclose(primary,history,'unavailable',attempts)
    short=tech_cycle.build(history,tech_cycle.HORIZON,lookback=2)
    if short.get('status')=='ok':
        panel.update(tech_calibration_window=2,tech_route_attempts=attempts)
        return disclose(short,history,'short_window',attempts)
    attempts.append(dict(route='short_window',reason=short.get('reason'),status=short.get('status')))
    # Existing statement formulas are retained; explicitly disable consuming unverified existing cash.
    proxy_panel=deepcopy(panel);proxy_panel.update(profile='statement',research_profile='generic')
    proxy=build_driver_model(history,proxy_panel,assumptions,forecast_years,
        overrides={'available_cash_fin':0.})
    if not proxy:
        proxy=dict(profile='statement',status='unavailable',scenarios={},reason='现有statement缺必要输入，不能安全出价')
    panel.update(profile='statement',original_profile='generic',profile_label='财务代理（原科技周期模型不可用）')
    result=disclose(proxy,history,'statement_proxy',attempts)
    history.source_notes['tech_route_receipt']=json.dumps(result['usability'],ensure_ascii=False)
    return result


def attach(bundle):
    proof=receipt(bundle.target)
    if not proof:return
    # Replayed statement snapshots preserve the route; don't relabel them as successful original technology models.
    previous=bundle.driver_model.get('usability') or json.loads(bundle.target.source_notes.get('tech_route_receipt') or '{}')
    if previous.get('route') and (bundle.driver_model.get('usability') or bundle.driver_model.get('profile')=='statement'):
        disclose(bundle.driver_model,bundle.target,previous['route'],previous['attempts'])
    extra=[c for c in bundle.driver_model.get('caveats',[]) if c.get('code')=='T01']
    bundle.caveats=[c for c in bundle.caveats if c.get('code')!='T01']+extra
    if extra:
        bundle.target.source_notes['tech_route_receipt']=json.dumps(bundle.driver_model['usability'],ensure_ascii=False)
