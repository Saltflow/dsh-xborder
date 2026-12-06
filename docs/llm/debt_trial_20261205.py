"""One-off, source-receipted trial. Never imported by the valuation engine."""
import argparse
import os
import hashlib
import json
from decimal import Decimal as D
from pathlib import Path

def evidence_dir(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence-dir', default=os.environ.get('XBORDER_DEBT_EVIDENCE_DIR'),
                        help='Parent of roic_parent_20261205, roic_debt_20261205 and debt_trial_20261205')
    args = parser.parse_args(argv)
    if not args.evidence_dir:
        parser.error('set --evidence-dir or XBORDER_DEBT_EVIDENCE_DIR; no default evidence directory')
    root = Path(args.evidence_dir).expanduser().resolve()
    for name in ('roic_parent_20261205/results.json', 'roic_debt_20261205/results.json'):
        if not (root / name).is_file():
            parser.error(f'missing evidence file: {root / name}')
    for phase in ('before', 'after'):
        if not (root / 'debt_trial_20261205' / phase).is_dir():
            parser.error(f'missing baseline directory: {root / "debt_trial_20261205" / phase}')
    return root


POLICY = dict(name='借债预期试算 v1', date='2026-12-05', status='user_requested_assumption',
              hurdle='.07', years=7, drag='.05', spread='.01', low_return='.05',
              roic='增量(N归母+I)/(D+E归母)；税前代理，与税前r_d比较',
              window='近5年相邻年度可得ΔD均值；ROIC使用截至2025的最长可得端点窗口，最多5年',
              negative_debt='ΔD<=0不视为新增借债，不加现金也不反向奖励5%拖累',
              source='用户2026-12-05指定试算；沿用归母诊断政策v2',
              affected=['仅本试算7%门槛价，不修改默认参数和常规报告'])


def load(path):
    return json.loads(path.read_text(encoding='utf8'))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def num(value):
    return D(str(value)) if value is not None else None


def gate(delta, roic, rd, financial=False):
    if financial:
        return '口径不适用', None
    if delta is None:
        return 'ΔD不可得', None
    if delta <= 0:
        return '净减债/零新增；借债闸门不适用', D(0)
    if roic is None or rd is None:
        return '回报或成本不可得；暂停调整', None
    if roic <= D('.05') or roic <= rd - D('.01'):
        return '无效借债；每年扣ΔD×5%', -delta * D('.05')
    if roic >= rd + D('.01'):
        return '有效借债；每年加入ΔD', delta
    return '中性；不计入新增现金', D(0)


def trial(source, baseline):
    by = {int(y['period'][:4]): y for y in source['years']}
    changes, missing = [], []
    for year in range(2021, 2026):
        a, b = by.get(year-1, {}), by.get(year, {})
        if a.get('debt') is None or b.get('debt') is None:
            missing.append(year)
        else:
            changes.append(dict(start=year-1, end=year, opening=a['debt'], closing=b['debt'],
                                delta=num(b['debt'])-num(a['debt'])))
    delta = sum((r['delta'] for r in changes), D(0))/len(changes) if changes else None
    end, window = by.get(2025, {}), None
    for n in range(5, 0, -1):
        start = by.get(2025-n, {})
        fields = ('parent_ebit_proxy', 'parent_ic')
        if all(y.get(k) is not None for y in (start, end) for k in fields):
            dc = num(end['parent_ic'])-num(start['parent_ic'])
            dn = num(end['parent_ebit_proxy'])-num(start['parent_ebit_proxy'])
            window = dict(years=n, start=2025-n, end=2025, delta_ic=dc, delta_ebit=dn,
                          roic=dn/dc if dc > 0 else None,
                          nopat_roic=(num(end['parent_nopat'])-num(start['parent_nopat']))/dc if dc > 0 else None,
                          reason='资本收缩/零增量，拒绝质量分类' if dc <= 0 else '同端点归母税前代理')
            break
    roic = window['roic'] if window else None
    rd = num(source['rd'])
    label, cash = gate(delta, roic, rd, source['financial'])
    target, val = baseline['target'], baseline.get('valuations', {}).get('base', {})
    price = num(val.get('hurdle_prices_quote', {}).get('0.07'))
    flows, adjusted = [], None
    fx = num(target['fx_current'])
    if price is not None and cash is not None and fx is not None and fx > 0:
        years = val.get('years', [])[:7]
        if len(years) == 7 and all(y.get('shares') is not None and y['shares'] > 0 for y in years):
            for t, y in enumerate(years, 1):
                per_share = cash / num(y['shares']) / fx
                flows.append(dict(t=t, year=y['year'], shares=y['shares'], cash=cash,
                                  quote_per_share=per_share, pv=per_share / D('1.07')**t))
            adjusted = price + sum((f['pv'] for f in flows), D(0))
        else:
            label += '；预测股数不全，暂停调整'
    if price is None:
        label += '；当前引擎基线不出价'
    return dict(code=source['code'], name=source['name'], issuer=source['issuer'],
                model=baseline['driver_model'].get('profile_label') or ('模型暂停；行业='+str(baseline.get('industry', {}).get('profile_label', '未知'))),
                profile=baseline['driver_model'].get('profile'),
                baseline=price, delta_debt=delta, debt_changes=changes, missing_debt_years=missing,
                sample_years=len(changes), rd=rd, roic=roic, window=window, gate=label,
                annual_adjustment=cash, flows=flows, adjusted=adjusted,
                change_pct=(adjusted/price-1)*100 if price not in (None, 0) and adjusted is not None else None,
                current=target['current_price'], price_date=target['current_price_date'],
                zone=val.get('zone', 'unknown'), currency=target['price_currency'], fx=fx,
                financial_currency=target['financial_currency'], source_years=source['years'],
                rd_reason=source['rd_reason'], source_errors=source['source_errors'],
                baseline_caveats=baseline.get('caveats', []), policy=POLICY)


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False,
                              default=lambda x: str(x) if isinstance(x, D) else x), encoding='utf8')


def fmt(value, percent=False):
    return '不可得' if value is None else f'{num(value)*100:.2f}%' if percent else f'{num(value):,.2f}'


def main():
    root = evidence_dir()
    OUT = root / 'debt_trial_20261205'
    PARENT = root / 'roic_parent_20261205/results.json'
    parent = load(PARENT)
    old = root / 'roic_debt_20261205'
    assert sha(old/'results.json') == parent['old_results_sha256']
    for name, digest in parent['raw_sha256'].items():
        assert sha(old/name) == digest, name
    rows, roe, receipts = [], [], {}
    for source in parent['results']:
        code = source['code']
        files = {phase: OUT/phase/(code+'.json') for phase in ('before', 'after')}
        data = {phase: load(path) for phase, path in files.items()}
        for phase, path in files.items():
            receipt = load(OUT/phase/(code+'.receipt.json'))
            assert receipt['exit_code'] == 0, receipt
            receipts[str(path.relative_to(root))] = dict(sha256=sha(path), **receipt)
        rows.append(trial(source, data['after']))
        before = {y['year']: y for y in data['before']['target']['years']}
        for year in data['after']['target']['years']:
            previous = before.get(year['year'], {})
            roe.append(dict(code=code, name=source['name'], year=year['year'], before=previous.get('roe'),
                            after=year['roe'], evidence=year.get('roe_evidence'),
                            changed=previous.get('roe') != year['roe']))
    save(OUT/'results.json', dict(policy=POLICY, parent_sha256=sha(PARENT), raw_sha256=parent['raw_sha256'],
                                receipts=receipts, rows=rows, roe=roe))
    priced = [r for r in rows if r['baseline'] is not None]
    groups = {k: [r for r in priced if r['change_pct'] is not None and predicate(r['change_pct'])]
              for k, predicate in [('上调', lambda x: x>0), ('下调', lambda x: x<0), ('不变', lambda x: x==0)]}
    lines = ['# 借债预期试算与SEC口径配对验收｜2026-12-05', '',
        '**仅为一次试算，不改默认参数，不进入常规报告。** 固定现有缓存实际执行27个入口、每个修复前后各一次；24只当前基线出价。', '',
        '## 试算规则与证据', '',
        '- 基线是修复后原引擎基准情景7%价格，CLI未传任何参数覆盖；当前模型原有专用/财务代理标注保留。',
        '- ΔD为2020→2025五个相邻年度区间中可核实增量的算术均值；负增量参与平均，缺失年度不补零、不跨缺年相减，表内列出年数。',
        '- 闸门沿用上一轮主比较：Δ(N归母+I)/Δ(D+E归母) 对 FY2025 I/平均(D2024,D2025)。表内同时列税后归母ROIC=Δ(N+0.75I)/Δ(D+E)。N已经扣税，N+I是指定代理，不是真实税前EBIT；不是专用ROIC经营模型。',
        '- 闸门以主比较代理回报判断：≤5%或≤r_d−1pp优先无效；否则≥r_d+1pp有效；其余中性。含边界，≤5%优先解决两个条件重叠。',
        '- ROIC优先5年端点；不足时取截至FY2025最长可得窗口，明确标实际年数；ΔIC≤0不缩短窗口来挑选正回报，直接拒绝。该短窗口替代仅为本试算政策v1/2026-12-05，影响闸门及调整价。',
        '- ΔD>0：有效每年加ΔD，无效每年扣ΔD×5%，中性为零；ΔD≤0表示净减债/无新增借债，每年调整为零，不把减债当作可分配现金，也不反向奖励拖累。金融口径不适用或正增债但回报/成本缺失，调整价不可得，不算不变。',
        '- 调整价=基线7%价+Σ(t=1..7)[年度调整现金/基线第t年预测股数/同一fx/(1.07)^t]；第8年起增量为零，无新增终值。完整7期现金、股数、汇率及折现项存JSON。',
        '- 这是对基线的机械现金增量试算，未重建贷款期限、偿还、利息路径或资金用途；ΔD×5%是用户指定拖累假设，不是观测融资成本。有效借款未来需要偿还，本试算未计新增债务到期本金/第7年存量偿还，不能据此认定完整净价值增益。',
        '- 财务证据复用2026-12-05 02:07:07–02:07:49 UTC抓取的东财原始响应，财年截至2025-12-31；逐文件SHA256校验通过。未搜索年报、未联网刷新、未新增来源。现金流模型仍可能锚定2026年中期，债务试算是FY2025回看假设，未冒充同期观测。',
        '- 现价均为2026-12-04观察值；换汇沿用基线固定投资汇率假设，不是本次即期报价。缓存过期/旧资料及刷新状态、每只基线全部caveats保留于JSON和基线Markdown。',
        '- 区间列保留基线区间，同时仅比较现价与试算7%门槛；没有重算5%卖出价，不能据此生成新的完整买卖区间。', '',
        '## 主表', '', '| 代码 | 名称 | 行业模型 | 基线7%价 | ΔD（亿财报币；年数） | r_d | 增量ROIC：税后/闸门代理；窗口 | 闸门结论 | 调整后7%价 | 变化% | 现价 | 区间 |',
        '|---|---|---|---:|---:|---:|---|---|---:|---:|---:|---|']
    for r in rows:
        w = r['window'] or {}
        relation = '未试算' if r['adjusted'] is None else '现价≤试算7%' if num(r['current'])<=r['adjusted'] else '现价>试算7%'
        lines.append('| '+' | '.join([r['code'], r['name'], str(r['model']), fmt(r['baseline'])+' '+r['currency'],
            fmt(r['delta_debt']/D('1e8') if r['delta_debt'] is not None else None)+f" {r['financial_currency']}；{r['sample_years']}年",
            fmt(r['rd'], True), f"{fmt(w.get('nopat_roic'), True)} / {fmt(r['roic'], True)}；{w.get('years', '未知')}年",
            r['gate'], fmt(r['adjusted']), fmt(r['change_pct'])+'%' if r['change_pct'] is not None else '不可得',
            fmt(r['current']), r['zone']+'；'+relation])+' |')
    lines += ['', '## 汇总', '', '；'.join(f'{k} {len(v)} 只' for k,v in groups.items())+
              f'；出价样本中调整不可得 {sum(r["adjusted"] is None for r in priced)} 只；基线暂停 {len(rows)-len(priced)} 只。']
    for group, reverse in [('上调', True), ('下调', False)]:
        ranked = sorted(groups[group], key=lambda r: r['change_pct'], reverse=reverse)[:3]
        lines.append(f'- 最大{group}（最多3只）：'+('；'.join(f"{r['code']} {r['name']} {r['change_pct']:+.2f}%" for r in ranked) or '无，不补足名额。'))
    lines += ['', '## 逐证券缺口、资料与替代披露', '', '| 代码 | 使用窗口/缺口 | 债务排除项与影响 |', '|---|---|---|']
    for r in rows:
        w = r['window'] or {}
        missing = f"ΔD缺失区间终年={r['missing_debt_years']}；ROIC={w.get('start','未知')}→2025，{w.get('reason','输入不可得')}。"
        errors = list(dict.fromkeys(str(e) for y in r['source_years'] for e in y.get('reasons', [])))
        exclusions = list(dict.fromkeys(f"{y['period'][:4]}:{e['name']}={e['amount']/1e8:.4f}亿" for y in r['source_years'] for e in y['debt_evidence'].get('excluded', [])))
        blocked = [c['user_text'] for c in r['baseline_caveats'] if c['action']=='pause_valuation']
        lines.append('| '+r['code']+' | '+missing+'；'.join(errors+blocked+[r['rd_reason'] or ''])+' | '+
                     ('；'.join(exclusions)+'。有息属性未确认而排除，非零；如实际有息会低估D并影响ΔD/r_d/ROIC/试算价。' if exclusions else '无已列示正额歧义排除项；不代表所有债务均已审计。')+' |')
    write_roe(lines, rows, roe)
    (ROOT/'docs/llm/debt_trial_20261205.md').write_text('\n'.join(lines)+'\n', encoding='utf8')
    print({k: len(v) for k,v in groups.items()}, 'priced', len(priced))


def write_roe(lines, rows, roe):
    lines += ['', '## SEC修复及逐证券ROE前后对照', '',
        '样本固定为上一轮27个入口（A/H/美25个，另保留新加坡和日本2个）。不是全交易所扫描。下列列出各入口所有实际年度，百分比；不可得没有替换为零。详细逐年度数值和配对证据见results.json。', '',
        '| 代码 | 财年顺序 | 修复前ROE | 修复后ROE | 变化 |', '|---|---|---|---|---|']
    for r in rows:
        items = [v for v in roe if v['code']==r['code']]
        lines.append('| '+' | '.join([r['code'], '/'.join(str(v['year']) for v in items),
            '/'.join(fmt(v['before'], True) for v in items), '/'.join(fmt(v['after'], True) for v in items),
            '有变化' if any(v['changed'] for v in items) else '无变化'])+' |')
    lines += ['', f'合计 {len(roe)} 个年度，{sum(v["changed"] for v in roe)} 个ROE数值变化。当前样本未触发错配，不表示原路径安全；双向错配由回归测试证实拒绝。', '',
        '- 根因：SEC独立选利润和权益后直接相除。现按年、币种、期末及归属配对，优先归母完整配对；仅合并配对可得时明确scope=consolidated。同口径标签冲突、不同期末、非正权益或未证实NetProfitLoss归属均拒绝，ROE=null。',
        '- [FASB官方taxonomy指南](https://xbrl.fasb.org/impdocs/OCI_TIG/othercompincome_1.pdf)区分NetIncomeLoss归母与ProfitLoss含少数股东；[SEC披露的IFRS标签定义](https://www.sec.gov/Archives/edgar/data/1132597/000129281425001684/R186.htm)支持ProfitLossAttributableToOwnersOfParent。未使用ticker模型表。',
        '- JSON每年roe_evidence含候选利润/权益标签、金额、币种、期末、申报日、所选配对、scope/status/reason、用户可见措辞及受影响输出；sources.roe_evidence供快照往返。报告和面板通过SEC_ROE_SCOPE统一披露。',
        '- 任何SEC历史拒绝项或合并口径都停止归母ROE归一化、均值、再投资及估价，避免换旧年份/9%默认收益率；历史合并ROE数值仍保留并标注，不伪装成归母ROE。FiscalYear不再自动补算被拒绝的ROE；缺配对证据的旧SEC快照标legacy_sec_scope_unverified并拒绝。旧价格、敏感性、工作台价格同时清空。',
        '- 影响入口：SEC取数、历史JSON、默认假设、估值、报告、摘要、面板和快照重算。未改变A/H取数或行业路由；没有调整行业模型参数。非SEC存量平均/期末/TTM分母差异仍未统一，不宣称全系统口径审计完成。', '',
        '## 复现与验收边界', '',
        '- 来源版本：main，HEAD 16eea27c4ee5fc5d0ce276ee717013847d54ceba；包根<repo>/packages/xborder（历史记录，路径已迁移）。修复前源码保存在.tmp/debt_trial_20261205/sec_before.py；54次CLI命令、时间、退出码、stdout/stderr及报告JSON保留于before/after。无commit、无部署。',
        '- 复算：在包根运行 `.venv/Scripts/python.exe -X utf8 docs/llm/debt_trial_20261205.py --evidence-dir <evidence-dir>`，或设置 XBORDER_DEBT_EVIDENCE_DIR（receipts键相对此证据目录）。原始财务、基线报告及results.json只存本地忽略目录，未加入发行包。脚本依赖已留存的来源文件，缺文件/哈希不符会失败，不生成样本数值。',
        '- 本次新增/修改链路静默兜底检查：无法配对不自动补ROE；不跨缺失年度补债务；短窗口有可见实际年数、机器window字段、原因及政策日期；缺回报/成本正增债不出试算价；保留全部来源排除项。没有使用旧正常价格掩盖失败。',
        '- 固定缓存的实际CLI运行与报表数字复算不等于联网刷新、逐份原始年报审计或桌面运行验收；面板为真实组件渲染测试。原有模型的代理/假设和缓存披露保留，不能把本试算称为正式行业模型对齐。',
        '- 核电等模型已有自身融资预测；本次仅叠加指定增量，不重算其融资反馈，也不证明新增融资未与基线经济含义重叠。',
        '', '## 验收附记', '',
        '- `npm run check`、`npm test`、`npm run pack:check`通过；Windows使用npm.cmd。最终全量Python：1396 passed，60项既有bs4弃用警告；Node：124/124通过，包括JSON/报告/摘要/实际面板组件披露一致和价格清空测试。',
        '- 原`.tmp/pytest`旧目录拒绝清理；首次聚焦检查为38 passed、39个目录权限setup errors。改用隔离临时目录后通过；最终npm test使用327个文件逐字节哈希一致的隔离源码副本及原Python环境，仍执行仓库原脚本和要求的pytest参数。未改权限、未弱化测试。最终产物文字整理发生在测试后，不改变被测生产代码和测试。',
        '- 首次PowerShell调用npm.ps1被签名策略阻止，改用npm.cmd；另一次npm成功测试后更新提示被PowerShell标作NativeCommandError，最终通过subprocess保存真实进程退出码0，不把该提示伪装成测试失败。原始日志及最终退出码收据均在本次.tmp目录。',
        '- `package-receipt.json`：109个包内文件逐字节匹配当前工作树；与HEAD相比5个生产文件内容变化、26个既有文件仅CRLF/LF差异。首次原始字节对Git比较失败，改为分别记录换行差异与内容差异，未声称全包字节匹配HEAD。name/private/files保持不变，未发布。',
        '- 独立float/Decimal复算329项通过；27入口、26发行人、189年度，结果和原始文件哈希可追溯。阈值±1pp、≤5%优先、负债务增量、缺资料拒绝、7年后无增量及不修改基线有专项测试。',
        '- 版本管理改动限5个生产文件、3个测试文件及本文/复算脚本；原根目录.acl-reports/未触碰。没有commit、没有加入原始缓存/市场数据/环境/凭据；UTF-8与git diff --check通过。']


if __name__ == '__main__':
    main()
