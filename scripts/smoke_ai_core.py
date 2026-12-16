"""Loopback only. Exercise real auth, demo ingestion, three search paths and background workers."""
import argparse
from pathlib import Path
import json
import secrets
import time
from urllib.parse import urlparse
import httpx


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--url',default='http://127.0.0.1:8000')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if urlparse(args.url).hostname not in ('localhost','127.0.0.1','::1'):
        parser.error('loopback only')
    report={}
    with httpx.Client(base_url=args.url,timeout=45,trust_env=False) as client:
        report['ready']=client.get('/api/v1/ready').raise_for_status().json()
        assert client.get('/').status_code==200
        cred={'email':secrets.token_hex(9)+'@example.com','password':secrets.token_urlsafe(20)}
        client.post('/api/v1/auth/register',json=cred).raise_for_status()
        csrf=client.post('/api/v1/auth/login',json=cred).raise_for_status().json()['csrf']
        client.headers['X-CSRF-Token']=csrf
        cid=client.post('/api/v1/courses/demo',json={}).raise_for_status().json()['id']
        base='/api/v1/courses/'+cid
        try:
            deadline=time.monotonic()+120
            while time.monotonic()<deadline:
                docs=client.get(base+'/documents').raise_for_status().json()
                if docs and all(d['state']=='ready' for d in docs):
                    break
                if any(d['state']=='index_failed' for d in docs):
                    raise RuntimeError('demo indexing failed')
                time.sleep(.6)
            else:
                raise TimeoutError('worker did not index the course')
            report['documents']=len(docs)
            for mode in ('dense','bm25','hybrid'):
                response=client.post(base+'/search',json={'mode':mode,'query':'导数','explain':True})
                result=response.raise_for_status().json()
                assert result['hits'] and result['sufficient']
                for hit in result['hits']:
                    doc=next(d for d in docs if d['id']==hit['document_id'])
                    assert doc['revision']==hit['revision']
                    page=next(p for p in doc['pages'] if p['page']==hit['page'])
                    assert page['text'][hit['start']:hit['end']]==hit['text']
                report[mode]={'evidence_count':len(result['hits']),'trace':result['trace']}
        finally:
            client.delete(base).raise_for_status()
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(report)


if __name__=='__main__':
    main()
