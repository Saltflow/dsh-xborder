"""Offline diagnostic probes only. Uses labelled synthetic fixtures; no repairs."""
import sys,json
import argparse
import os
from pathlib import Path
from copy import deepcopy
from dataclasses import replace
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--input-dir', default=os.environ.get('XBORDER_AUDIT_INPUT_DIR'),
                    help='Evidence directory; or set XBORDER_AUDIT_INPUT_DIR')
args = parser.parse_args()
if not args.input_dir:
 parser.error('set --input-dir or XBORDER_AUDIT_INPUT_DIR; no default evidence directory')
INPUT = Path(args.input_dir).expanduser().resolve()
for name in ('maotai.json', 'cgn.json', 'cnooc-a.json'):
 if not (INPUT / name).is_file():
  parser.error(f'missing evidence file: {INPUT / name}')
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'engine'),str(ROOT)]
from tests.test_driver_models import company,history,panel,assumptions
from xborder.drivers import build_driver_model,_project,DriverScenario,_nuclear_unit_revenue_detail,_nuclear_unit_months
from xborder.valuation import evaluate,price_for_hurdle
from xborder.config import Settings
from xborder.identity import known_company
from xborder.industry import profile_for
out={}
def make(kind):
 h=history(company('TEST.SS','financial' if kind in ('bank','insurance') else 'energy',kind))
 p=panel(kind)
 if kind=='bank':
  for metric in p['tier2']['metrics']:
   for point in metric['points']:point['value']/=100
 return h,p,assumptions(kind in ('bank','insurance'))
def model(kind,override=None):
 h,p,a=make(kind)
 return build_driver_model(h,p,a,7,overrides=override)
def digest(m):
 p=m['projections']['base'];return {'ni':[r.net_income for r in p.years],'eps':[r.eps for r in p.years],'price':price_for_hurdle(p,.07),'revenue':[r.revenue for r in p.years]}
b0,b1=digest(model('bank',{'asset_growth':0})),digest(model('bank',{'asset_growth':.5}))
out['bank_asset_growth']={'zero':b0,'fifty_percent':b1,'same_profit_and_value':b0['ni']==b1['ni'] and b0['price']==b1['price']}
out['bank_loss_floor']=digest(model('bank',{'nim':0,'provision_ratio':.5}))
i0,i1=digest(model('insurance',{'investment_yield':0})),digest(model('insurance',{'investment_yield':.01}))
out['insurance_yield_floor']={'zero':i0['price'],'one_percent':i1['price'],'identical':i0['price']==i1['price']}
h,p,a=make('insurance');cor=p['tier2']['metrics'][0]['points'][-1]['value']
flat=_project(h,'insurance','base',DriverScenario('flat',{'premium_growth':0,'cor':cor,'investment_yield':0},{}),a,7,p)
out['insurance_flat_calibration']={'actual_ni':h.latest.net_income,'flat_ni':flat.years[0].net_income,'ratio':flat.years[0].net_income/h.latest.net_income}
u={'capacity_mw':1000,'utilization_hours':7000,'tariff_cny_kwh':.4,'commercial_date':'2027-07','status':'construction','ownership_pct':0}
out['nuclear_zero_ownership']={'zero':_nuclear_unit_revenue_detail(u,2028,1,1)[0],'hundred':_nuclear_unit_revenue_detail({**u,'ownership_pct':100},2028,1,1)[0]}
out['nuclear_dates']={'missing_construction_months':_nuclear_unit_months({**u,'commercial_date':None},2026),'invalid_month_zero':_nuclear_unit_months({**u,'commercial_date':'2026-00'},2026),'future_operating':_nuclear_unit_months({**u,'status':'operating'},2026)}
h,p,a=make('nuclear');p['profile']='nuclear_platform'
p['tier2']['transaction']['closing_date']='2027-07'
m=build_driver_model(h,p,a,7);q=deepcopy(p);q['tier2']['transaction']['placement_shares_bn']=10
n=build_driver_model(h,q,a,7)
out['nuclear_placement']={'base_placement':.95,'new_placement':10,'same_eps':digest(m)['eps']==digest(n)['eps'],'same_price':digest(m)['price']==digest(n)['price']}
out['nuclear_preclosing']={'first_year':m['projections']['base'].years[0].__dict__,'closing_year':m['projections']['base'].years[1].__dict__}
p['tier2']['units']=[];bad=build_driver_model(h,p,a,7)
result=evaluate(h,a,Settings(),bad);generic=evaluate(h,a,Settings())
out['driver_failure_fallback']={'driver_status':bad['status'],'still_prices':result['base'].buy_price_quote,'same_as_generic':result['base'].buy_price_quote==generic['base'].buy_price_quote}
coal=model('coal');out['cross_cost_labels']=[{'label':x['label'],'cost_factor':x['drivers'].get('cost_factor')} for x in coal['cross'].values() if '成本' in x['label']]
c=known_company('600938.SS');out['stale_business_priority']={'original':profile_for(c),'changed_industry_bank':profile_for(replace(c,subsector='银行',sector='financial'))}
for kind in ['maotai','cgn','cnooc-a']:
 b=json.loads((INPUT/(kind+'.json')).read_text(encoding='utf8'))
 out['real_cached_'+kind]={'headline_quote':b['valuations']['base']['buy_price_quote'],'fx':b['target']['fx_current'],'headline_fin':b['valuations']['base']['hurdle_prices'].get('0.07'),'heatmap_center_fin':b['heatmap']['values'][3][3]}
print(json.dumps(out,ensure_ascii=False,indent=2,default=str))
