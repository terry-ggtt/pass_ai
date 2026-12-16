"""One explicitly consented self-authored demo variant through the running API/worker; never use existing student course materials."""
from pathlib import Path
import json
import secrets
import time
import httpx


def main():
    """Verify deduplicated real generation, observable phases and source-linked result; retire consent/demo course and save a content-free report."""
    report={'scope':'one real-model variant on project self-authored demo; not an educational accuracy benchmark'}
    base=None
    with httpx.Client(base_url='http://127.0.0.1:8000',timeout=60,trust_env=False) as client:
        credentials={'email':f'variant-feedback-{secrets.token_hex(8)}@example.com','password':secrets.token_urlsafe(24)}
        client.post('/api/v1/auth/register',json=credentials).raise_for_status()
        login=client.post('/api/v1/auth/login',json=credentials)
        login.raise_for_status()
        client.headers['X-CSRF-Token']=login.json()['csrf']
        try:
            client.put('/api/v1/account/profile',json={'ai_consent':True}).raise_for_status()
            course=client.post('/api/v1/courses/demo',json={})
            course.raise_for_status()
            base='/api/v1/courses/'+course.json()['id']
            source=next(q for q in client.get(base+'/questions').json() if q['confirmed'] and q['content']['type']=='short')
            command={'question_id':source['id'],'kind':'variant','type':'short','difficulty':'medium'}
            submitted=client.post(base+'/generate',json=command)
            submitted.raise_for_status()
            identifier=submitted.json()['job_id']
            duplicate=client.post(base+'/generate',json=command)
            duplicate.raise_for_status()
            report['deduplicated']=duplicate.json()['job_id']==identifier
            started=time.monotonic()
            observed=[]
            while time.monotonic()-started<180:
                jobs=client.get(base+'/jobs').json()
                job=next(j for j in jobs if j['id']==identifier)
                state=job['state']+':'+job['stage']
                if not observed or state!=observed[-1]:
                    observed.append(state)
                if job['state'] in ('succeeded','failed','cancelled'):
                    break
                time.sleep(.5)
            report.update(state=job['state'],elapsed_seconds=round(time.monotonic()-started,2),observed_phases=observed,
                safe_kind=job.get('generation_kind'),error=job.get('error',''))
            assert job['state']=='succeeded', 'Real variant did not complete; see safe status report'
            question=next(q for q in client.get(base+'/questions').json() if q['id']==job['result']['question_id'])
            report['linked_to_original']=question['content']['provenance']['original_question_id']==source['id']
            report['answer_visible']=bool(question['content']['reference_answer'])
            report['awaits_confirmation']=not question['confirmed']
            report['passed']=all(report.get(k) for k in ('deduplicated','linked_to_original','answer_visible','awaits_confirmation'))
        finally:
            client.put('/api/v1/account/profile',json={'ai_consent':False}).raise_for_status()
            report['consent_revoked']=True
            if base:
                client.delete(base).raise_for_status()
                report['temporary_course_deleted']=True
            Path('docs/generation-feedback-live.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':
    main()
