"""Bounded request-time, original-currency cash supplementation; no background work."""
import base64
import hashlib
import io
import json
import re
import time
from datetime import datetime, timezone
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from .share_source import HKEX, issuer_row_codes

VERSION = 'official-cash-tables-1 / 2026-12-09'
POLICY = 'XBorder 科技补数与显式降级 v1 / 2026-12-09；r16决策7–11'


class Fetch:
    def __init__(self, cache):
        self.cache, self.deadline, self.count, self.receipts = cache, time.monotonic()+300, 0, []

    def check(self):
        if time.monotonic() >= self.deadline:
            raise ValueError('补数超过300秒协作式预算；单页解析不可中断')

    def get(self, url, params=None):
        self.check()
        key=self.cache._key(url,params)+'-tech-cash-raw'
        saved=self.cache._read(key)
        if saved and not self.cache.force and self.cache._text_fresh(saved[1]):
            data=saved[0];raw=base64.b64decode(data['base64'])
            if hashlib.sha256(raw).hexdigest()!=data['receipt']['sha256']:
                raise ValueError('补数缓存哈希不符')
            receipt=dict(data['receipt'],from_cache=True)
            self.receipts.append(receipt)
            return raw,receipt
        if self.cache.offline:
            raise ValueError('离线缺有效补数缓存；未联网')
        for attempt in range(2):
            self.check()
            if self.count>=12:
                raise ValueError('补数已达12次HTTP上限（含重试）')
            self.count+=1
            receipt=dict(url=url,params=params,requested_at=datetime.now(timezone.utc).isoformat(),attempt=attempt+1)
            self.receipts.append(receipt)
            try:
                with self.cache.session.get(url,params=params,timeout=min(20,self.deadline-time.monotonic()),stream=True) as r:
                    receipt.update(url=r.url,http_status=r.status_code)
                    r.raise_for_status();chunks=[];size=0
                    for chunk in r.iter_content(65536):
                        self.check();size+=len(chunk)
                        if size>20*1024*1024:raise ValueError('补数原件超过20MB')
                        chunks.append(chunk)
                    raw=b''.join(chunks)
                self.check()
                receipt.update(retrieved_at=datetime.now(timezone.utc).isoformat(),sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw),from_cache=False)
                self.cache._write(key,url,params,dict(base64=base64.b64encode(raw).decode(),receipt=receipt))
                return raw,receipt
            except requests.RequestException as error:
                receipt['error']=str(error)
                if attempt:raise ValueError('补数来源失败：'+str(error)) from error


def row_values(text, label, count):
    matches=re.findall(label+r'\s+([()\d,\s]+)',text,re.I)
    if len(matches)!=1:raise ValueError('现金流行缺失或重复：'+label)
    tokens=matches[0].split()
    if len(tokens)!=count:raise ValueError('现金流列数与财年列头不一致：'+label)
    return [(-1 if t.startswith('(') else 1)*int(t.strip('()').replace(',',''))*1000 for t in tokens]


def parse_pages(pages, name, currency):
    if currency!='USD':raise ValueError('当前原表解析仅支持明确USD；未将CNY直接作为USD')
    flat={n:re.sub(r'\s+',' ',t).strip() for n,t in pages.items()}
    full=[(n,t) for n,t in flat.items() if 'CONSOLIDATED STATEMENT OF CASH FLOWS' in t]
    if not full or not name or re.sub(r'\W','',name).lower() not in re.sub(r'\W','',' '.join(flat.values())).lower():
        raise ValueError('缺同发行人合并现金流原表')
    result={};used=[]
    for n,t in full:
        if not re.search(r"In USD[’']000",t):raise ValueError('原表币种/单位未知或冲突')
        head=re.search(r'For the year ended December 31, (20\d{2}) (?:Notes )?((?:20\d{2} ){1}20\d{2})\b',t)
        if not head:raise ValueError('原表财年列头不唯一或不支持')
        years=list(map(int,head[2].split()))
        if years!=[int(head[1]),int(head[1])-1] or re.search(r'restated|re-presented',t,re.I):
            raise ValueError('原表期间或重述口径需人工核对')
        for field,label in [('cfo',r'Net cash generated from operating activities'),('capex',r'Acquisition of property, plant and equipment')]:
            if re.search(label,t,re.I):
                vals=row_values(t,label,2)
                for y,v in zip(years,vals):
                    if field=='capex' and v>0:raise ValueError('现金购置支出符号不明确')
                    value=abs(v) if field=='capex' else v
                    prior=result.setdefault(y,{}).get(field)
                    if prior and prior['value']!=value:raise ValueError('合并现金流原表重复冲突')
                    result[y][field]=dict(value=value,page=n,raw_value=v/1000,unit="USD'000",origin='official_statement')
                used.append(n)
    summaries=[(n,t.split('(III) MAJOR CASH FLOW DATA',1)[1]) for n,t in flat.items() if '(III) MAJOR CASH FLOW DATA' in t]
    if len(summaries)>1:raise ValueError('现金流汇总表不唯一')
    if not result or any(set(fields)!={'cfo','capex'} for fields in result.values()):
        raise ValueError('合并现金流原表缺CFO或固定资产现金支出；不能仅凭汇总表补齐')
    for n,t in summaries:
        head=re.search(r"in USD[’']000 Year ended December 31, ((?:20\d{2} ){4}20\d{2})\b",t)
        if not head or re.search(r'restated|re-presented',t,re.I):raise ValueError('汇总表币种、财年或重述口径不明')
        years=list(map(int,head[1].split()))
        if years!=list(range(years[0],years[0]-5,-1)):raise ValueError('汇总财年不连续')
        for field,label in [('cfo',r'Net cash generated from operating activities'),('capex',r'Acquisition of property, plant and equipment')]:
            vals=row_values(t,label,5)
            for y,v in zip(years,vals):
                value=abs(v) if field=='capex' else v
                if field=='capex' and v>0:raise ValueError('汇总现金支出符号不明确')
                old=result.get(y,{}).get(field)
                if old and old['value']!=value:raise ValueError('汇总与合并现金流原表不一致')
                result.setdefault(y,{}).setdefault(field,dict(value=value,page=n,raw_value=v/1000,unit="USD'000",origin='official_summary_crosschecked'))
        used.append(n)
    if not result:raise ValueError('原表无可用现金流字段')
    return result,sorted(set(used))


def official(fetch, history):
    code=history.company.key.split('.')[0].zfill(5)
    raw,_=fetch.get(HKEX+'/search/prefix.do',dict(lang='EN',type='A',name=code,market='SEHK',callback='callback'))
    match=re.fullmatch(r'\s*callback\((.*)\);?\s*',raw.decode('utf-8-sig'),re.S)
    if not match:raise ValueError('年报发行人查询无有效JSONP')
    issuers=[r for r in json.loads(match[1])['stockInfo'] if r['code']==code]
    if len(issuers)!=1:raise ValueError('年报发行人代码不唯一')
    raw,_=fetch.get(HKEX+'/search/titlesearch.xhtml',dict(lang='EN',category=0,market='SEHK',stockId=issuers[0]['stockId']))
    rows=[]
    for tr in BeautifulSoup(raw,'lxml').select('tr'):
        stock=tr.select_one('.stock-short-code');stamp=tr.select_one('.release-time')
        if not stock or not stamp:continue
        issuer_row_codes(stock,code)
        m=re.search(r'\d{2}/\d{2}/\d{4} \d{2}:\d{2}',stamp.get_text())
        if not m:raise ValueError('年报公开时间未知')
        published=datetime.strptime(m[0],'%d/%m/%Y %H:%M').isoformat()+'+08:00'
        if published[:10]>history.current_price_date.isoformat():continue
        for a in tr.select('.doc-link a[href]'):
            if re.search(rf'\b{history.latest.year}\s+Annual Report\b',a.get_text(' ',strip=True),re.I):
                rows.append((published,urljoin(HKEX,a['href'])))
    if len(set(rows))!=1:raise ValueError('缺唯一的最新完整财年官方年报；未以旧年报冒充最新')
    published,url=rows[0]
    if not url.startswith(HKEX+'/listedco/'):raise ValueError('年报原件域名不符')
    raw,receipt=fetch.get(url)
    if not raw.startswith(b'%PDF'):raise ValueError('官方链接未返回PDF')
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError
    try:
        reader=PdfReader(io.BytesIO(raw))
    except PyPdfError as error:
        raise ValueError('年报PDF解析失败：'+str(error)) from error
    if len(reader.pages)>300:raise ValueError('年报超过300页检索上限')
    selected={};funding={}
    for i,p in enumerate(reader.pages,1):
        fetch.check()
        try:text=p.extract_text() or ''
        except Exception as error:raise ValueError('年报页面解析失败：'+str(error)) from error
        fetch.check()
        if 'CONSOLIDATED STATEMENT OF CASH FLOWS' in text or '(III)' in text and 'MAJOR CASH FLOW DATA' in text:selected[i]=text
        if re.search('restricted cash|undrawn|unutili[sz]ed|capital commitments',text,re.I):funding[i]=text
    values,pages=parse_pages(selected,history.company.name_en,history.company.financial_currency)
    folder=fetch.cache.root/'official-cash-pdfs';folder.mkdir(exist_ok=True)
    path=folder/(receipt['sha256']+'.pdf');path.write_bytes(raw)
    source=dict(receipt,published_at=published,pages=pages,parser_version=VERSION,original_path=str(path),raw_pages=selected)
    review=dict(status='insufficient',source_url=url,sha256=receipt['sha256'],published_at=published,
        observed_at=f'{history.latest.year}-12-31',pages=list(funding),raw_pages=funding,
        reason='已定点核对现金/受限资金及融资附注；年末未受限不等于报价日可全部动用，未核实必要保留资金及未来已承诺融资条件',
        available_cash_verified=None,committed_financing_verified=None)
    return values,source,review


def apply(history, cache):
    """Live pipeline only; frozen replay consumes the saved receipt without acquiring sources."""
    recent=sorted(history.years,key=lambda y:y.year)[-3:]
    wanted={y.year:[k for k in ('cfo','capex') if getattr(y,k) is None] for y in recent}
    receipt=dict(policy=POLICY,requested=wanted,rounds=[],requests=[],fills=[],funding_review=dict(status='not_checked'),
                 budget=dict(rounds=3,requests=12,seconds=300,hard_wall_clock=False),currency=history.company.financial_currency)
    fetch=Fetch(cache)
    def fill(values,source):
        for y in recent:
            for k,item in values.get(y.year,{}).items():
                if k not in ('cfo','capex') or getattr(y,k) is not None:continue
                proof=dict(item,year=y.year,field=k,currency=history.company.financial_currency,source=source)
                setattr(y,k,item['value']);y.sources[k]='补数：'+json.dumps(proof,ensure_ascii=False)
                receipt['fills'].append(proof)
            if any(x['year'] == y.year for x in receipt['fills']):
                y.refresh_cash_derivatives()
    # The official original is first by the user's r17 instruction, superseding the generic priority.
    try:
        values,source,review=official(fetch,history)
        receipt['official_observations']=values  # Keep observations even when existing inputs need no fill.
        fill(values,source);receipt['funding_review']=review
        receipt['rounds'].append(dict(round=1,status='ok',source=source))
    except (ValueError,KeyError,TypeError,OSError) as error:
        receipt['rounds'].append(dict(round=1,status='unavailable',reason=str(error)))
    if any(y.cfo is None for y in recent):
        from .providers.eastmoney import EM_BASE
        code=history.company.key.split('.')[0].zfill(5)
        params=dict(reportName='RPT_HKF10_FN_GMAININDICATOR',columns='ALL',filter=f'(SECURITY_CODE="{code}")',pageNumber=1,pageSize=100,source='F10',client='PC')
        try:
            raw,source=fetch.get(EM_BASE,params)
            rows=json.loads(raw).get('result',{}).get('data',[])
            values=indicator_values(rows,history)
            fill(values,source)
            receipt['rounds'].append(dict(round=2,status='ok',source=source))
        except (ValueError,KeyError,TypeError) as error:
            receipt['rounds'].append(dict(round=2,status='unavailable',reason=str(error)))
    if any(y.cfo is None or y.capex is None for y in recent):
        # A data can only corroborate; no approved currency/accounting reconciliation means no filling.
        receipt['rounds'].append(dict(round=3,status='not_applicable',reason='A侧CNY及长期资产合计与USD固定资产现金支出不可直接互换；无已核实调节表，未换汇补值'))
    receipt['requests']=fetch.receipts
    receipt['remaining']={y.year:[k for k in ('cfo','capex') if getattr(y,k) is None] for y in recent}
    receipt['status']='complete' if not any(receipt['remaining'].values()) else 'partial'
    history.source_notes['tech_cash_supplement']=json.dumps(receipt,ensure_ascii=False)


def indicator_values(rows,history):
    """Only a documented annual ratio and same-currency revenue; never infer capex."""
    from math import isfinite
    result={}
    for y in history.years[-3:]:
        matches=[r for r in rows if str(r.get('REPORT_DATE',''))[:10]==y.period_end.isoformat() and '/FY' in str(r.get('REPORT_TYPE',''))]
        if len(matches)!=1:continue
        r=matches[0]
        if r.get('CURRENCY_ABBR')!=history.company.financial_currency or str(r.get('SECURITY_CODE'))!=history.company.key.split('.')[0].zfill(5):continue
        if not r.get('NOTICE_DATE') or str(r['NOTICE_DATE'])[:10]>history.current_price_date.isoformat():continue
        revenue,ratio=r.get('OPERATE_INCOME'),r.get('OCF_SALES')
        if not all(isinstance(v,(int,float)) and not isinstance(v,bool) and isfinite(v) for v in [revenue,ratio]) or revenue<=0:continue
        if revenue!=y.revenue:continue
        result[y.year]=dict(cfo=dict(value=revenue*ratio/100,origin='calculated_indicator',
            formula='OCF_SALES/100 × OPERATE_INCOME',ratio=ratio,revenue=revenue,raw_record=r,note='按指标计算；不是直接披露CFO，可能有比率舍入误差'))
    return result
