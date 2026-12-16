"""Rescore frozen generations without another model call. Rates are input/cache-hit/output per million."""
import argparse
import json
from pathlib import Path
from hashlib import sha256
from math import ceil


def score(report,source,rates):
    if report['sha256']!=sha256(source).hexdigest():
        raise ValueError('mismatched generation set')
    expected = {item['id']:item['expected'] for item in json.loads(source)['items']}
    rows = report['rows']
    if {r['id'] for r in rows}!=set(expected) or len(rows)!=len(expected):
        raise ValueError('incomplete or repeated run')
    calls = [c for r in rows for c in r['calls']]
    success = sum(r['success'] for r in rows)
    correct = sum(r['success'] and r['answer'].lower()==expected[r['id']].lower() for r in rows)
    citations = [(r['id'],cid) for r in rows for cid in r.get('citations',[])]
    times = sorted(r['ms'] for r in rows)
    cost = 0.
    for c in calls:
        if c.get('http_status'):
            continue
        if c['model'] not in rates or not all(k in c for k in ('prompt_tokens','completion_tokens')):
            cost=None
            break
        miss,hit,out = rates[c['model']]
        cached = c.get('prompt_cache_hit_tokens',0)
        cost += ((c['prompt_tokens']-cached)*miss+cached*hit+c['completion_tokens']*out)/1e6
    return dict(n=len(rows),accuracy=correct/len(rows),failure_rate=1-success/len(rows),
                citation_id_accuracy=sum(i==c for i,c in citations)/len(citations) if citations else None,
                citation_id_coverage=len({i for i,c in citations if i==c})/len(rows),
                p50_ms=times[ceil(len(rows)*.5)-1],p95_ms=times[ceil(len(rows)*.95)-1],
                calls=len(calls),tokens=report['tokens'],tokens_per_success=report['tokens_per_success'],
                estimated_cost_per_success=cost/success if success and cost is not None else None)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for name in ('before','after','output'):
        p.add_argument(name,type=Path)
    p.add_argument('--rates',type=Path,required=True)
    args=p.parse_args()
    source=Path('samples/evaluation/core/generation.json').read_bytes()
    price=json.loads(args.rates.read_bytes())
    result={k:score(json.loads(getattr(args,k).read_bytes()),source,price['rates']) for k in ('before','after')}
    before,after=result.values()
    result['pricing']=price
    result['regressions']=[k for k in ('accuracy','citation_id_accuracy','citation_id_coverage')
                           if before[k] is not None and (after[k] is None or after[k]<before[k])]
    for key in ('failure_rate','tokens_per_success','estimated_cost_per_success'):
        if before[key] is not None and (after[key] is None or after[key]>before[key]):
            result['regressions'].append(key)
    args.output.write_text(json.dumps(result,indent=2),encoding='utf8')
    print(result)
    raise SystemExit(1 if result['regressions'] else 0)
