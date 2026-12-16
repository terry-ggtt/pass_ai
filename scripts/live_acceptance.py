"""Run a real-provider file-to-review acceptance flow; writes only sanitized results, never secrets."""
from datetime import timedelta
from pathlib import Path
from uuid import uuid4
import json
from hashlib import sha256
from fastapi.testclient import TestClient
from app.main import app
from app.config import settings
from app.models import now,Course,User,Job
from app.db import SessionLocal
from sqlalchemy import select
from app.jobs import run_once


def run(resume: bool = False):
    """Run real acceptance; resume=True reuses only the latest explicitly named synthetic test account/course."""
    if not settings.ai_consent:
        raise ValueError('Set PASSAI_AI_CONSENT=true explicitly for this live test')
    client=TestClient(app)
    email=f'live-{uuid4().hex[:10]}@example.com'
    credentials={'email':email,'password':'Local-acceptance-2026!'}
    def call(method,path,**kwargs):
        """Call scoped API path with kwargs and return JSON; assert non-error responses without dumping private data."""
        response=client.request(method,'/api/v1'+path,**kwargs)
        if response.status_code>=400:
            raise ValueError(f'{method} {path}: {response.status_code} {response.text[:300]}')
        return response.json() if response.content else None
    existing=None
    if resume:
        with SessionLocal() as db:
            existing=db.scalar(select(Course).where(Course.name=='高等数学 · 完整流程验收',Course.deleted.is_(False)).order_by(Course.created_at.desc()))
            if not existing:
                raise ValueError('No synthetic acceptance course to resume')
            owner=db.get(User,existing.owner_id)
            if not owner.email.startswith('live-') or not owner.email.endswith('@example.com'):
                raise ValueError('Refusing to resume a non-test user')
            credentials['email']=owner.email
            for job in db.scalars(select(Job).where(Job.course_id==existing.id,Job.state=='running')):
                job.state='queued'
                job.lease_token=None
            db.commit()
            existing_id=existing.id
    else:
        call('POST','/auth/register',json=credentials)
    login=call('POST','/auth/login',json=credentials)
    client.headers['X-CSRF-Token']=login['csrf']
    course=call('GET','/courses/'+existing_id) if existing else call('POST','/courses',json={'name':'高等数学 · 完整流程验收','teacher':'测试教师','syllabus_version':'v1',
        'exam_date':(now()+timedelta(days=20)).date().isoformat()})
    base='/courses/'+course['id']
    report={'course_id':course['id'],'dataset':'self-authored calculus fixtures, not historical university exams','stages':[]}
    def drain(label):
        """Process bounded durable queue and assert this course has no failed tasks; log stage label only."""
        for _ in range(60):
            if not run_once():
                break
        jobs=call('GET',base+'/jobs')
        failures=[{'kind':j['kind'],'error':j['error']} for j in jobs if j['state']=='failed']
        if failures:
            raise ValueError(json.dumps(failures,ensure_ascii=False))
        report['stages'].append(label)
        print(label,flush=True)
    try:
        if resume:
            for job in call('GET',base+'/jobs'):
                if job['state']=='failed':
                    call('POST',base+'/jobs/'+job['id']+'/retry',json={})
        existing_uploads=call('GET',base+'/documents') if resume else []
        for filename,kind,year in [(f'calculus-{y}.pdf','paper',y) for y in (2023,2024,2025)]+[
            ('derivatives.pptx','slides',None),('teacher-focus.docx','teacher_focus',None),('ocr-notes.png','other',None)]:
            path=Path('samples/calculus')/filename
            if any(d['filename']==filename and d['sha256']==sha256(path.read_bytes()).hexdigest() for d in existing_uploads):
                continue
            data={'kind':kind}
            if year:
                data['year']=str(year)
            call('POST',base+'/documents',files={'file':(filename,path.read_bytes())},data=data)
        drain('uploaded-parsed-automatically-extracted')
        docs=call('GET',base+'/documents')
        for doc in docs:
            if doc['kind']=='paper':
                assert doc['extraction']['questions'],'No automatically extracted questions'
            if doc['confirmed']:
                continue
            call('PUT',base+'/documents/'+doc['id'],json={**doc,'expected_revision':doc['revision'],
                'complete':doc['kind'] in ('paper','slides','teacher_focus'),'confirm':True,
                'paper_key':str(doc['year'])+'-fixture' if doc['year'] else ''})
        drain('human-confirmed-real-embeddings-indexed')
        priorities=call('POST',base+'/analysis',json={})
        assert priorities['payload']['sample_count']==3
        assert any(r['evidence'] for r in priorities['payload']['rows'])
        hits=call('POST',base+'/search',json={'query':'导数的定义与几何意义'})
        assert hits
        report['stages'].append('priority-and-source-retrieval')
        questions=call('GET',base+'/questions')
        subject=next(q for q in questions if q['content']['type']=='short' and q['confirmed'])
        call('POST',base+'/generate',json={'question_id':subject['id'],'kind':'answer'})
        drain('three-answer-versions-and-rubric')
        call('POST',base+'/generate',json={'question_id':subject['id'],'kind':'variant','type':'short','difficulty':'medium'})
        drain('variant-generated-and-independently-reviewed')
        questions=call('GET',base+'/questions')
        generated=next(q for q in questions if q['origin']=='generated')
        call('PUT',base+'/questions/'+generated['id'],json={'content':generated['content'],'confirm':True})
        call('POST',base+'/analysis',json={})
        exam=call('POST',base+'/exams',json={'mode':'historical','document_id':docs[0]['id'],'count':2,'minutes':10})
        responses={item['id']:('A' if item['content']['type']=='choice' else '导数表示切线斜率。') for item in exam['items']}
        call('PUT',base+'/exams/'+exam['id']+'/responses',json={'responses':responses,'expected_version':0})
        call('POST',base+'/exams/'+exam['id']+'/submit',json={})
        drain('exam-submitted-and-graded-with-rationale')
        wrong=call('GET',base+'/wrong-questions')
        assert wrong
        plan=call('POST',base+'/study-plan',json={})
        assert plan['items']
        call('PUT',base+'/study-plan/'+plan['id'],json={'item_id':plan['items'][0]['id'],'state':'done'})
        adjusted=call('POST',base+'/study-plan',json={})
        assert any(i['state']=='done' for i in adjusted['items'])
        report['stages'].append('wrong-question-review-and-adaptive-plan')
        report['result']='passed'
    except Exception as exc:
        report['result']='failed'
        report['error']=str(exc)[:1200]
        raise
    finally:
        Path('docs/live-acceptance-result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print('Report: docs/live-acceptance-result.json',flush=True)


if __name__=='__main__':
    import sys
    run('--resume' in sys.argv)
