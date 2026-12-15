"""Evidence-backed HK accounting pairs and ordinary-share cash distributions."""
import csv
import json
import re
from copy import deepcopy
from datetime import date
from math import isfinite, isclose
from urllib.parse import urlparse

from ..config import MANUAL_DIR
from .hk_statements import FIELDS, Statement

POLICY = 'XBorder 保守口径 v1 / 2026-12-11（研究政策）'
RECEIPTS = MANUAL_DIR / 'hk_basis_receipts.csv'


def load(code, period, kind, currency):
    """A receipt is a dated source observation, never a ticker-to-model override."""
    with RECEIPTS.open(encoding='utf8', newline='') as f:
        rows = [json.loads(r['receipt_json']) for r in csv.DictReader(f)
                if r['listing'] == code+'.HK' and int(r['year']) == period.year and r['kind'] == kind]
    if len(rows) != 1:
        raise ValueError('缺少唯一的官方口径回执')
    r = rows[0]; p = r.get('proof', {})
    host = urlparse(p.get('source_url', '')).hostname
    official = host in {'www1.hkexnews.hk', 'www.hkexnews.hk'}
    if kind == 'ordinary_dividends':
        official = official or host in {'www.chinatelecom-h.com', 'ar2022.chinatelecom-h.com'}
    available = p.get('published_at') or p.get('available_as_of')
    if (r.get('listing') != code+'.HK' or r.get('year') != period.year or r.get('kind') != kind
            or r.get('currency') != currency or p.get('listing') != r['listing'] or p.get('currency') != currency
            or not p.get('issuer') or not official or urlparse(p.get('source_url', '')).scheme != 'https'
            or not re.fullmatch('[0-9a-f]{64}', p.get('sha256', '')) or not p.get('retrieved_at')
            or not p.get('pages') or any(not p.get('raw_pages', {}).get(str(n)) for n in p['pages'])
            or not available or not period <= date.fromisoformat(available) <= date.today()):
        raise ValueError('官方回执身份、期间、币种、日期或原件证据不合格')
    return r


def standard(statement):
    names = set(getattr(statement, 'evidence', {}).get('accounting_standards', []))
    return next(iter(names)) if len(names) == 1 and '未知' not in names else None


def reconcile(income, balance, code, period, currency):
    """Only replace the parent-equity field; keep raw balance rows and their CAS labels."""
    inc, bal = standard(income), standard(balance)
    if inc == bal or not inc or not bal:
        return balance
    mapping = FIELDS.get(next(iter(income))[:3], {})
    if not mapping:
        return balance  # Existing unknown-template gate still rejects this layout.
    key = mapping['equity']; profit = income.get(mapping['net_income']); equity = balance.get(key)
    receipt = dict(status='rejected', policy=POLICY, original=dict(income_standard=inc,
        balance_standard=bal, net_income=profit, equity=equity), selected=None,
        affected=['历史归母权益', '历史BVPS', '历史ROE', '依赖该口径的校准与价格'])
    result = Statement(dict(balance), deepcopy(getattr(balance, 'evidence', {})), getattr(balance, 'rows', []))
    try:
        r = load(code, period, 'accounting_pair', currency); pairs = r['pairs']
        for pair in pairs.values():
            if any(not isinstance(v, (float, int)) or isinstance(v, bool) or not isfinite(v) or v <= 0 for v in pair.values()):
                raise ValueError('官方配对数值无效')
        if (inc != '国际会计准则' or bal != '大陆会计准则' or r['selected'] != 'IFRS'
                or profit != pairs['IFRS']['net_income'] or equity != pairs['CAS']['equity']):
            raise ValueError('接口数值/准则与官方调节表不符，不能套用调节值')
        if pairs['IFRS']['net_income']/pairs['IFRS']['equity'] > pairs['CAS']['net_income']/pairs['CAS']['equity']:
            raise ValueError('指定IFRS配对并非较低ROE，不能声称保守选择')
        result[key] = pairs['IFRS']['equity']
        receipt.update(status='reconciled', selected=dict(standard='IFRS', **pairs['IFRS']), alternatives=pairs, proof=r['proof'])
        receipt['reason'] = '官方调节表核实；按已授权保守政策采用较低ROE的IFRS配对'
        receipt['user_text'] = (f'FY{period.year} 原利润表IFRS/资产表CAS混用；按官方调节采用IFRS归母利润'
            f" {profit:g} / 归母权益 {result[key]:g} {currency}，ROE {profit/result[key]:.6%}；"
            f"CAS配对 {pairs['CAS']['net_income']:g}/{equity:g}，ROE {pairs['CAS']['net_income']/equity:.6%}，并列保留。"
            '仅统一利润/权益及其历史BVPS、ROE；其他资产表项目保留原准则标签，不声称三表全部统一。'
            f"来源 {r['proof']['source_url']}，PDF页 {r['proof']['pages']}，公开日 {r['proof']['published_at']}；{POLICY}。")
    except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError) as error:
        result[key] = None
        receipt.update(reason=str(error), user_text=f'FY{period.year} 利润/权益准则不一致且未取得合格调节证据：{error}；'
            '该期归母权益、BVPS及ROE不可用，不混用准则；最新期缺失则暂停依赖该口径的估价。')
    result.evidence['basis_pairing'] = receipt
    return result


def ordinary_dividends(cashflow, code, period, currency):
    """Never use consolidated dividend/interest payments as ordinary-share distributions."""
    if not isinstance(cashflow, Statement):
        return cashflow
    original = cashflow.pop('007004', None)
    receipt = dict(status='unavailable', original_group_payment=original, value=None,
        basis='payment_year', scope='ordinary_shareholders', policy=POLICY)
    raw = cashflow.evidence.get('fields', {}).get('dividends_paid', {}).get('raw_record', {})
    name = raw.get('ORIG_ITEM_NAME', '')
    try:
        if original is not None and '普通股' in name and not re.search('少数|少數|利息|优先|優先', name):
            cashflow['007004'] = original
            receipt.update(status='observed', value=original, source='原币现金流明确普通股科目', original_record=raw)
            receipt['zero_confirmed'] = original == 0
        else:
            r = load(code, period, 'ordinary_dividends', currency)
            if r.get('status') == 'conflict':
                raise ValueError(r.get('crosscheck') or '普通股支付口径冲突')
            if (r.get('scope') != 'ordinary_shareholders' or r.get('basis') != 'payment_year' or r.get('status') != 'paid'
                    or not r.get('components') or any(not isinstance(v, (int,float)) or isinstance(v,bool)
                    or not isfinite(v) or v < 0 for v in [r['value'], *r['components']])
                    or not isclose(sum(r['components']), r['value'], abs_tol=1)
                    or r['value'] == 0 and not r.get('zero_confirmed')
                    or r.get('crosscheck_value', r['value']) != r['value']
                    or original is not None and r['value'] > original):
                raise ValueError('普通股支付范围、期间、分项合计或集团上限不符')
            cashflow['007004'] = r['value']
            receipt.update(status='observed', value=r['value'], proof=r['proof'], components=r['components'], source='官方年报股东已支付股息明细')
            receipt.update(zero_confirmed=r.get('zero_confirmed', False), events=r.get('events', []),
                crosscheck=r.get('crosscheck'), crosscheck_value=r.get('crosscheck_value'))
        receipt['user_text'] = (f"FY{period.year} 普通股股东现金分红 {receipt['value']:g} {currency}，按支付年列示，"
            '剔除少数股东与利息；不替代财年归属DPS/EPS派息率。集团支付原数仅留作证据，不进入普通股分红累计。')
        if receipt.get('proof'):
            p = receipt['proof']
            receipt['user_text'] += (f"来源 {p['source_url']}，PDF页 {p['pages']}，抓取 {p['retrieved_at']}；"
                f"公开日 {p.get('published_at') or '未知，仅确认抓取日可得'}。")
    except (OSError, ValueError, KeyError, TypeError) as error:
        receipt.update(reason=str(error), user_text=f'FY{period.year} 普通股股东现金分红不可用：{error}；集团支付不替代，缺失不补零。')
    cashflow.evidence['ordinary_dividends'] = receipt
    return cashflow


def apply_ordinary_history(history):
    """Use reviewed payment-year receipts on either A/H entry; never alter DPS/payout."""
    candidates = [history.company.key, history.company.dual_listing]
    with RECEIPTS.open(encoding='utf8', newline='') as f:
        covered = {r['listing'] for r in csv.DictReader(f) if r['kind'] == 'ordinary_dividends'}
    listing = next((key for key in candidates if key in covered), None)
    if not listing:
        return
    for y in history.years:
        evidence = json.loads(y.sources.get('cashflow_evidence') or '{}')
        old = evidence.get('ordinary_dividends', {})
        original = old.get('original_group_payment')
        cash = Statement({'007004': original} if original is not None else {}, deepcopy(evidence))
        # This entry uses reviewed receipts, not an attribution-year DPS estimate.
        cash.evidence.pop('fields', None)
        cash = ordinary_dividends(cash, listing.split('.')[0], y.period_end, history.company.financial_currency)
        receipt = cash.evidence['ordinary_dividends']
        receipt['original_history_value'] = old.get('original_history_value', y.dividends_paid)
        receipt['affected'] = ['dividends_paid', 'total_dividends', 'net_payout_ratio', 'A06', 'C01']
        evidence['ordinary_dividends'] = receipt
        y.dividends_paid = receipt['value']
        y.sources['dividends_paid'] = receipt['source'] if receipt['status'] == 'observed' else receipt['reason']
        y.sources['cashflow_evidence'] = json.dumps(evidence, ensure_ascii=False)
