"""r16 user-approved cross-source policy; never an in-document arithmetic tolerance."""
from decimal import Decimal

POLICY = 'XBorder 股数跨来源容差 v1 / 2026-12-09（用户批准研究政策；差额/较小可比值≤3%）'


def compare(left, right, label, source, observed_at, explained=False):
    a, b = Decimal(str(left)), Decimal(str(right))
    delta = abs(a-b)
    ratio = delta / min(a,b) if min(a,b) > 0 else Decimal('Infinity')
    accepted = min(a,b) > 0 and (explained or delta * 100 <= min(a,b) * 3)
    return dict(label=label, left=left, right=right, difference=float(delta), relative_difference=float(ratio),
        source=source, observed_at=observed_at, threshold=.03, accepted=accepted,
        status='explained_event' if explained else 'equal' if not delta else 'tolerated' if accepted else 'rejected', policy=POLICY)


def add_candidate(bridge, value, source, observed_at):
    candidates = bridge.setdefault('denominator_candidates', [])
    if not any(c['value'] == value for c in candidates):
        candidates.append(dict(value=value, source=source, observed_at=observed_at, scope='net'))
    bridge['selected_value'] = max(c['value'] for c in candidates)


def disclosure(bridge):
    checks = [c for c in bridge.get('comparisons', []) if c['status'] == 'tolerated']
    parts = [f"{c['label']}差异 {c['relative_difference']:.4%}（{c['left']:,.0f}/{c['right']:,.0f}），在3%跨来源容差内"
             for c in checks]
    if checks:
        parts.append(f"采用较大净分母 {bridge['selected_value']:,.0f} 股；另一候选的价格影响见股数敏感性；非原表算术豁免")
    return '；'.join(parts)


def price_sensitivity(history, assumptions, settings, driver, panel, results):
    """Rebuild the same model with qualified net candidates; never scale prices by a guessed ratio."""
    from copy import deepcopy
    from .shares import share_basis
    from .valuation import ProjectionChain, price_for_hurdle, classify_price
    bridge = share_basis(history).get('bridge') or {}
    candidates = bridge.get('denominator_candidates', [])
    if len(candidates) < 2:
        return
    selected = history.valuation_shares
    for scenario, result in results.items():
        if result.projection.bridge.get("valuation_gap"):
            continue
        rows = [dict(shares=selected, buy=result.buy_price_quote, sell=result.sell_price_quote, zone=result.zone)]
        failures = []
        for candidate in candidates:
            if candidate['value'] == selected:
                continue
            alternate = deepcopy(history)
            alternate._share_sensitivity_value = candidate['value']
            chain = ProjectionChain(alternate, deepcopy(assumptions), settings, driver, panel)
            try:
                p = chain._rebuild_driver(scenario, {}, {}) if chain.driver_active else chain.projection(scenario)
                if p is None:
                    raise ValueError('同模型候选分母未产生有效路径')
                buy, sell = [price_for_hurdle(p, r) for r in (settings.buy_hurdle, settings.sell_hurdle)]
                if buy is None or sell is None:
                    raise ValueError('候选路径DCF不适用')
                zone = classify_price(history.current_price_fin, buy, sell)[0]
                rows.append(dict(shares=candidate['value'], buy=buy/result.fx_current, sell=sell/result.fx_current, zone=zone))
            except ValueError as error:
                failures.append(dict(shares=candidate['value'], reason=str(error)))
        flip = len({r['zone'] for r in rows}) > 1
        result.share_sensitivity = dict(policy=POLICY, candidates=candidates, prices=rows, failures=failures,
            buy_range=[min(r['buy'] for r in rows), max(r['buy'] for r in rows)],
            sell_range=[min(r['sell'] for r in rows), max(r['sell'] for r in rows)],
            status='unavailable' if failures else 'sensitive' if flip else 'stable',
            affected=['三情景买卖价格', '买卖判断'], currency=result.price_currency,
            method='固定同一模型与情景参数，仅替换合格当前净分母并重新计算；不改历史EPS/BVPS')
        if flip or failures:
            result.zone, result.distance, result.distance_kind = 'unknown', None, 'unknown'
            result.warnings.append('结论对股数敏感；暂停确定性买卖判断' if flip else '股数敏感性重算不可用；暂停确定性买卖判断')


def attach_price_disclosure(bundle):
    item = next((c for c in bundle.caveats if c.get('code') == 'A02'), None)
    values = {s:v.share_sensitivity for s,v in bundle.valuations.items() if v.share_sensitivity}
    if not item or not values:
        return
    item['share_sensitivity'] = values
    sentences = []
    for s, data in values.items():
        b, v = data['buy_range'], data['sell_range']
        label = {'low':'悲观', 'base':'基准', 'high':'乐观'}[s]
        sentences.append(f"{label}股数敏感区间：买{b[0]:.6f}–{b[1]:.6f}，卖{v[0]:.6f}–{v[1]:.6f} {data['currency']}")
        if data['status'] != 'stable':
            sentences.append('结论对股数敏感，暂停确定性买卖判断' if data['status']=='sensitive' else '候选重算不可用，暂停确定性买卖判断；原因见展开证据')
    item['user_text'] += ' ' + '；'.join(sentences) + '。'
    item['source_detail']['display_text'] = item['user_text']
    item['source_detail']['share_sensitivity'] = values
