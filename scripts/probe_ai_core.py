"""One optional, paid, self-authored variant via API + leased worker + real provider.
Use an isolated migrated test database. Only claim the demo account's own work.
"""
import argparse
import json
import secrets
from pathlib import Path
from time import perf_counter
from datetime import timedelta
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import app
from app.config import settings
from app.models import Job,uid,now
from app.jobs import process
from app.db import SessionLocal


def run_job(identifier,course):
    with SessionLocal() as db:
        job=db.scalar(select(Job).where(Job.id==identifier,Job.course_id==course,Job.state=='queued').with_for_update())
        if not job:
            raise RuntimeError('requires an isolated database without competing workers')
        token=uid()
        job.state='running'
        job.lease_until=now()+timedelta(seconds=120)
        job.lease_token=token
        job.attempts=1
        db.commit()
    process(identifier,token)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--allow-provider',action='store_true')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if not args.allow_provider or not settings.ai_consent or settings.embedding_provider!='local':
        parser.error('Requires local embeddings, consent and --allow-provider')
    with TestClient(app) as client:
        auth={'email':uid()+'@example.com','password':secrets.token_urlsafe(24)}
        client.post('/api/v1/auth/register',json=auth).raise_for_status()
        client.headers['X-CSRF-Token']=client.post('/api/v1/auth/login',json=auth).json()['csrf']
        profile='/api/v1/account/profile'
        client.put(profile,json={'display_name':'自编样本','ai_consent':True}).raise_for_status()
        try:
            cid=client.post('/api/v1/courses/demo',json={}).json()['id']
            base='/api/v1/courses/'+cid
            for job in client.get(base+'/jobs').json():
                if job['state']=='queued' and job['kind']=='index':
                    run_job(job['id'],cid)
            assert all(d['state']=='ready' for d in client.get(base+'/documents').json())
            question=next(r for r in client.get(base+'/questions').json() if r['content']['type']=='choice')
            start=perf_counter()
            resp=client.post(base+'/generate',json={'question_id':question['id'],'kind':'variant',
                            'type':'choice','difficulty':'easy','variation_mode':'consolidation'})
            resp.raise_for_status()
            key=resp.json()['job_id']
            run_job(key,cid)
            result=next(j for j in client.get(base+'/jobs').json() if j['id']==key)
            data={'scope':'one self-authored course, real variant; no human score','state':result['state'],
                  'elapsed_ms':round((perf_counter()-start)*1000,2),'trace':result['result'].get('trace',[]),
                  'retrieval':result['result'].get('retrieval',{}),'failure':result['result'].get('failure_category'),
                  'error':result['error']}
            if result['state']=='succeeded':
                q=next(r for r in client.get(base+'/questions').json() if r['id']==result['result']['question_id'])
                data.update(confirmed=q['confirmed'],validation=q['content']['validation'],stem=q['content']['stem'],
                            answer=q['content']['reference_answer'],options=q['content']['options'],
                            review=result['result']['report'].get('review'))
                assert not q['confirmed']
            args.output.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
            print(data['state'],data.get('failure'),data['error'])
            raise SystemExit(0 if result['state']=='succeeded' else 1)
        finally:
            client.put(profile,json={'ai_consent':False}).raise_for_status()


if __name__=='__main__':
    main()
