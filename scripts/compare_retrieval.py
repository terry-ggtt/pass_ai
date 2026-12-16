"""Compare two frozen runs, saving per-query misses, gains, losses and regression signals."""
import argparse
import json
from pathlib import Path


def compare(before,after,base,candidate,tolerance=0.,p95_limit=None):
    for field in ('dataset','sha256','parser','split','status','k'):
        if before[field]!=after[field]:
            raise ValueError('incompatible benchmark: '+field)
    a,b = before['plans'][base],after['plans'][candidate]
    left,right = [{r['id']:r for r in plan['rows']} for plan in (a,b)]
    if not left or left.keys()!=right.keys() or len(left)!=len(a['rows']) or len(right)!=len(b['rows']):
        raise ValueError('different, empty or repeated cases')
    quality = ['recall_at_k','precision_at_k','mrr_at_k','ndcg_at_k']
    delta = {k:round(b['metrics'][k]-a['metrics'][k],6) for k in [*quality,'p50_ms','p95_ms']}
    failures = [k for k in quality if delta[k] < -tolerance]
    if p95_limit is not None and b['metrics']['p95_ms']>p95_limit:
        failures.append('p95_ms')
    changes = []
    for key,old in left.items():
        new = right[key]
        if new['recall_at_k']<1 or new['ndcg_at_k']!=old['ndcg_at_k'] or new['mrr_at_k']<1:
            changes.append({'id':key,'before':old['pages'],'after':new['pages'],
                'ndcg_delta':round(new['ndcg_at_k']-old['ndcg_at_k'],5),'miss':new['recall_at_k']==0})
    return dict(before=base,after=candidate,delta=delta,regressions=failures,badcases_and_changes=changes)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('before',type=Path)
    p.add_argument('after',type=Path)
    p.add_argument('--base',default='baseline')
    p.add_argument('--candidate',default='A')
    p.add_argument('--tolerance',type=float,default=0.)
    p.add_argument('--p95-limit',type=float)
    p.add_argument('--output',type=Path)
    args=p.parse_args()
    result=compare(*(json.loads(file.read_text(encoding='utf8')) for file in (args.before,args.after)),
                   args.base,args.candidate,args.tolerance,args.p95_limit)
    report=json.dumps(result,ensure_ascii=False,indent=2)
    if args.output:
        args.output.write_text(report,encoding='utf8')
    print(report)
    raise SystemExit(1 if result['regressions'] else 0)
