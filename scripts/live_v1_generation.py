"""One bounded real generation check against the configured runtime using only explicitly consented self-authored demo text."""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import secrets
import time
import httpx


def main():
    """Create an isolated synthetic student, consent to demo-only processing, run one variant workflow, record safe evidence and retire its course/consent."""
    parser=argparse.ArgumentParser()
    parser.add_argument('--base-url',default='http://127.0.0.1:8000')
    parser.add_argument('--output',type=Path,default=Path('docs/v1-live-ai.json'))
    args=parser.parse_args()
    report={'checked_at':datetime.now(timezone.utc).isoformat(),'scope':'one real variant workflow, self-authored demo only; not a quality benchmark'}
    base=None
    with httpx.Client(base_url=args.base_url,timeout=60) as client:
        health=client.get('/api/v1/health').json()
        if not health.get('ai_configured') or not health.get('ai_consent'):
            report['state']='blocked_by_platform_configuration'
        else:
            credentials={'email':f'live-v1-{secrets.token_hex(8)}@example.com','password':secrets.token_urlsafe(24)}
            client.post('/api/v1/auth/register',json=credentials).raise_for_status()
            login=client.post('/api/v1/auth/login',json=credentials)
            login.raise_for_status()
            client.headers['X-CSRF-Token']=login.json()['csrf']
            try:
                client.put('/api/v1/account/profile',json={'display_name':'自编资料真实联调账号','ai_consent':True}).raise_for_status()
                demo=client.post('/api/v1/courses/demo',json={})
                demo.raise_for_status()
                base='/api/v1/courses/'+demo.json()['id']
                end=time.monotonic()+120
                while time.monotonic()<end:
                    docs=client.get(base+'/documents').json()
                    if all(d['state']=='ready' for d in docs):
                        break
                    time.sleep(.5)
                question=next(q for q in client.get(base+'/questions').json() if q['confirmed'] and q['content']['type']=='choice')
                start=time.perf_counter()
                response=client.post(base+'/generate',json={'question_id':question['id'],'kind':'variant','type':'choice','difficulty':'easy'})
                response.raise_for_status()
                job_id=response.json()['job_id']
                end=time.monotonic()+360
                while time.monotonic()<end:
                    job=next(j for j in client.get(base+'/jobs').json() if j['id']==job_id)
                    if job['state'] in ('succeeded','failed'):
                        break
                    time.sleep(1)
                report.update(state=job['state'],elapsed_seconds=round(time.perf_counter()-start,2))
                if job['state']=='succeeded':
                    generated=next(q for q in client.get(base+'/questions').json() if q['id']==job['result']['question_id'])
                    provenance=generated['content']['provenance']
                    report.update(generated_type=generated['content']['type'],knowledge=generated['content']['knowledge'],
                        needs_user_confirmation=not generated['confirmed'],source_files=sorted({e['filename'] for e in provenance['evidence']}),
                        evidence_count=len(provenance['evidence']),verification=job['result']['report'])
                else:
                    report['error']=job.get('error','')
            finally:
                client.put('/api/v1/account/profile',json={'ai_consent':False})
                if base:
                    client.delete(base)
        args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
