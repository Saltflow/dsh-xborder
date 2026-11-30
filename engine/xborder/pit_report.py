"""Manual PIT evaluation stage of the existing historical evaluation workflow."""
import argparse
import csv
import hashlib
import json
from datetime import date
from pathlib import Path

from .pit import (
    comparison,
    grouped_statistics,
    realized_return,
    value_snapshot,
    weighted_implied,
)
from .portfolio import replay
from .portfolio_data import digest
from .util import anniversary


def run(request, root):
    values, rows = [], []
    end = request["observed_through"]
    for bundle in request["securities"]:
        for anchor in bundle["anchors"]:
            value = value_snapshot(dict(bundle, evidence_level=request.get("evidence_level", bundle.get("evidence_level", "严格PIT"))), anchor, root)
            values.append(value)
            for horizon, finish in (("to_date", end), ("7Y", anniversary(date.fromisoformat(anchor), int(anchor[:4])+7).isoformat()),
                                    ("14Y", anniversary(date.fromisoformat(anchor), int(anchor[:4])+14).isoformat())):
                actual = realized_return(bundle.get("realized", {}), anchor, finish, root)
                rows.append(comparison(value, actual, horizon))
    portfolio, ledger = None, None
    if request.get("portfolio"):
        p = request["portfolio"]
        portfolio = weighted_implied(values, p["weights"], p["anchor"])
        portfolio["evidence_level"] = request.get("evidence_level", "严格PIT")
        if portfolio['evidence_level'] == '历史重建':
            portfolio['evidence_note'] = '使用当前可得的重述值，非当时原始版本；静态加权预期与账户实际收益口径不同'
        portfolio.update(anchor=p["anchor"], actual=None, error_pp=None)
        try:
            raw = (Path(root)/p["bundle"]).read_bytes()
            if hashlib.sha256(raw).hexdigest() != p["sha256"]:
                raise ValueError("组合输入摘要不符")
            account = json.loads(raw)
            # Valuation uses anchor close; first execution must be AFTER that cutoff.
            start = next(r["date"] for r in account["days"] if r["date"] > p["anchor"] and r.get("union_open"))
            weights = {s.split('.')[0]: w for s,w in p["weights"].items()}
            actual = replay(account, start, end, weights)
            actual['evidence_gaps'] = account.get('evidence_gaps', [])
            ledger = actual
            portfolio.update(actual=actual["summary"], execution_start=start,
                             convention="人民币、税费后、季度再平衡；锚点收盘后首个并集交易日建仓，含现金等待及提款")
            if portfolio["implied_return"] is not None:
                portfolio["error_pp"] = 100*(portfolio["implied_return"]-actual["summary"]["cagr"])
        except (KeyError, ValueError, OSError, StopIteration) as exc:
            portfolio["actual_gap"] = str(exc)
    return dict(valuations=values, comparisons=rows, portfolio=portfolio, portfolio_replay=ledger,
                statistics={h: grouped_statistics([r for r in rows if r["horizon"] == h]) for h in ("to_date","7Y","14Y")})


def write(result, request, output):
    output.mkdir(parents=True, exist_ok=True)
    hashes = {p.relative_to(Path(__file__).parent).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path(__file__).parent.rglob('*.py'))}
    payload = dict({k:v for k,v in result.items() if k != 'portfolio_replay'}, input_sha256=digest(request), engine_sha256=hashes,
                   methodology="当前版本模型的历史可得信息回放；不是2010年已有的真实预测；不拟合后续收益")
    (output/'pit_results.json').write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str, allow_nan=False), encoding='utf-8')
    if result.get('portfolio_replay'):
        from .portfolio_report import write_results
        write_results({'common-anchor':result['portfolio_replay']},output/'portfolio',
                      dict(input_sha256=payload['input_sha256'],engine_sha256=hashes,
                           condition='继承round3已列日历、税费、汇率、分红及强制事件假设'),
                      result['portfolio_replay'].get('evidence_gaps'))
    metrics = ['price_7','price','implied_return','realized_cagr','error_pp']
    fields = ['symbol','anchor','horizon','profile','model_used','model_kind','downgrade_reason',*metrics,'evidence_level','evidence_note','valuation_status','status']
    with (output/'pit_comparison.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(result['comparisons'])
    lines = ['# PIT估值与后续实现对照', '', payload['methodology'], '',
             '| 标的 | 锚点 | 观察期 | 当时画像 | model_used | 7%价 | 当时价 | 隐含收益 | 实际年化 | 误差pp | evidence_level | 状态 |',
             '|---|---|---|---|---|---:|---:|---:|---:|---:|---|---|']
    for row in result['comparisons']:
        def fmt(k):
            v = row.get(k)
            return '不可评价' if v is None else (f'{v:.2%}' if k in {'implied_return','realized_cagr'} else f'{v:.3f}')
        profile = (row['profile'] or {}).get('subsector', '缺历史行业证据')
        lines.append('| '+' | '.join([row['symbol'],row['anchor'],row['horizon'],profile,row.get('model_used') or '未执行',*[fmt(k) for k in metrics],row['evidence_level'],row['status']])+' |')
    lines += ['', '实际单票回报是报价币、税前、来源复权总回报代理；组合是人民币税费后账户回报，两者分开列示。', '', '## 输入与模型缺口']
    for v in result['valuations']:
        lines.append(f"- {v['symbol']} / {v['anchor']}：model_used={v.get('model_used') or '未执行'}；downgrade_reason={v.get('downgrade_reason') or '无'}")
        lines.append(f"- {v['symbol']} / {v['anchor']}: " + ('；'.join(v['gaps']) or v['status']))
        lines.extend(f"  - 来源核查：{note}" for note in v.get('collection_notes', []))
    for r in result['comparisons']:
        if r['actual'].get('reason'):
            lines.append(f"- {r['symbol']} / {r['anchor']} / {r['horizon']} 实现值: {r['actual']['reason']}")
    lines += ['', '## 分期限、分模型统计（不混算，不设通过线）', '```json', json.dumps(result['statistics'],ensure_ascii=False,indent=2), '```', '', '## 共同锚点组合',
              '```json', json.dumps(result['portfolio'],ensure_ascii=False,indent=2), '```', '', '详细三情景、输入版本、剔除记录、源码摘要见 pit_results.json。']
    if request.get('evidence_level') == '历史重建':
        lines += ['', '使用当前可得的重述值，非当时原始版本。', '', '历史重建，非当时冻结预测。']
    (output/'pit_review.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    request = json.loads(args.input.read_text(encoding='utf-8'))
    result = run(request, args.input.parent)
    write(result, request, args.out)
    available = sum(v['price_7'] is not None for v in result['valuations'])
    print(f"PIT估值 {available}/{len(result['valuations'])}；缺口与实现值见 {args.out}")
    return 0 if available == len(result['valuations']) else 2


if __name__ == '__main__':
    raise SystemExit(main())
