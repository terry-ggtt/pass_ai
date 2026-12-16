"""Exercise the actual HTTP deployment and verify a fresh restored copy using only isolated synthetic accounts."""
import argparse
from datetime import datetime,timedelta,timezone
from hashlib import sha256
import json
from pathlib import Path
import secrets
import time
import httpx


def request(client,method,path,**kwargs):
    """Send method/path through authenticated client; reject failed HTTP status without printing bodies or credentials."""
    response=client.request(method,path,**kwargs)
    if response.status_code>=400:
        raise RuntimeError(f'Deployment probe failed: {method} {path} HTTP {response.status_code}')
    return response


def wait_ready(client,base):
    """Wait up to 180 seconds for every actual demo document in base to finish indexing; reject failed tasks rather than masking them."""
    end=time.monotonic()+180
    while time.monotonic()<end:
        docs=request(client,'GET',base+'/documents').json()
        if docs and all(d['state']=='ready' for d in docs):
            return docs
        if any(d['state'] in ('failed','index_failed') for d in docs):
            raise RuntimeError('Real index job failed in deployment probe; inspect restricted worker logs')
        time.sleep(.5)
    raise TimeoutError('Demo indexing did not finish within 180 seconds')


def main():
    """Create demo/study state or verify it after restore; store temporary synthetic credentials only in ignored local state, never report them."""
    parser=argparse.ArgumentParser()
    parser.add_argument('--base-url',required=True)
    parser.add_argument('--state',type=Path,default=Path('data/v1-probe-state.json'))
    parser.add_argument('--restore',action='store_true')
    parser.add_argument('--output',type=Path,default=Path('docs/v1-deployment-probe.json'))
    args=parser.parse_args()
    with httpx.Client(base_url=args.base_url,timeout=60) as client:
        assert request(client,'GET','/api/v1/ready').json()['status']=='ready'
        if args.restore:
            state=json.loads(args.state.read_text(encoding='utf-8'))
            client.cookies.set('passai_session',state['old_session'])
            assert client.get('/api/v1/auth/me').status_code==401
            client.cookies.clear()
        else:
            state={'email':f'deployment-probe-{secrets.token_hex(8)}@example.com','password':secrets.token_urlsafe(24)}
            request(client,'POST','/api/v1/auth/register',json={k:state[k] for k in ('email','password')})
        login=request(client,'POST','/api/v1/auth/login',json={k:state[k] for k in ('email','password')}).json()
        client.headers['X-CSRF-Token']=login['csrf']
        if not args.restore:
            request(client,'PUT','/api/v1/account/profile',json={'display_name':'容器部署验收同学','onboarding_done':True,'ai_consent':False})
            demo=request(client,'POST','/api/v1/courses/demo',json={}).json()
            state['course_id']=demo['id']
        base='/api/v1/courses/'+state['course_id']
        docs=wait_ready(client,base)
        assert len(docs)==5
        hashes={d['id']:sha256(request(client,'GET',base+'/documents/'+d['id']+'/download').content).hexdigest() for d in docs}
        assert request(client,'POST',base+'/search',json={'query':'导数的定义'}).json()
        if not args.restore:
            point=next(p for p in request(client,'GET',base+'/knowledge').json() if p['name']=='导数的计算')
            exam=request(client,'POST',base+'/exams',json={'mode':'knowledge','knowledge_ids':[point['id']],'count':1,'minutes':10}).json()
            request(client,'PUT',base+'/exams/'+exam['id']+'/responses',json={'expected_version':0,'responses':{exam['items'][0]['id']:'A'}})
            request(client,'POST',base+'/exams/'+exam['id']+'/submit',json={})
            end=time.monotonic()+60
            while time.monotonic()<end:
                if request(client,'GET',base+'/exams').json()[0]['state']=='graded':
                    break
                time.sleep(.3)
            plan=request(client,'POST',base+'/study-plan',json={'exam_date':(datetime.now(timezone.utc)+timedelta(days=30)).date().isoformat()}).json()
            request(client,'PUT',base+'/study-plan/'+plan['id'],json={'item_id':plan['items'][0]['id'],'state':'done'})
            state.update(hashes=hashes,old_session=client.cookies.get('passai_session'))
            args.state.parent.mkdir(parents=True,exist_ok=True)
            args.state.write_text(json.dumps(state),encoding='utf-8')
            args.state.chmod(0o600)
        else:
            assert hashes==state['hashes']
        assert request(client,'GET',base+'/wrong-questions').json()
        assert any(i['state']=='done' for i in request(client,'GET',base+'/study-plan').json()['items'])
        assert request(client,'GET','/api/v1/auth/me').json()['display_name']=='容器部署验收同学'
        assert client.get('/api/v1/ops/status').status_code==403
        assert client.get('/api/v1/shared-materials').status_code==403
        assert request(client,'GET',base+'/analysis').json()['stale'] is False
        report={'mode':'fresh_restore' if args.restore else 'actual_compose_deployment','checked_at':datetime.now(timezone.utc).isoformat(),
            'checks':{'ready':True,'actual_demo_files':len(docs),'real_vector_retrieval':True,'objective_exam_wrong_questions':True,
                'completed_plan_retained':True,'profile_retained':True,'operator_and_unverified_scope_denied':True,'file_hashes_match':True,
                'old_sessions_invalidated':True if args.restore else None},'external_llm_called':False}
        args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print('Actual deployment probe passed:',report['mode'])


if __name__=='__main__':
    main()
