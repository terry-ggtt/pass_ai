"""Private real-model regression on explicitly supplied PDF paths, using an isolated test DB and no shared publication."""
from datetime import timedelta
from pathlib import Path
import json
import secrets
import sys
import time
import hashlib
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.config import settings
from app.main import app
from app.db import SessionLocal
from app.models import Job,Document,Course,Question,User,uid,now
from app.jobs import process,enqueue


def drain_owned(course_id):
    """Run only course_id's queued jobs with normal lease fencing; return safe stage counts and reject failures, never claim unrelated work."""
    turns=0
    while turns<160:
        with SessionLocal() as db:
            job=db.scalar(select(Job).where(Job.course_id==course_id,Job.state=='queued').order_by(Job.created_at,Job.id).with_for_update())
            if not job:
                break
            job.state='running'
            job.lease_token=uid()
            job.lease_until=now()+timedelta(seconds=120)
            job.attempts=0
            identifier,token,kind=job.id,job.lease_token,job.kind
            db.commit()
        process(identifier,token)
        turns+=1
        with SessionLocal() as db:
            job=db.get(Job,identifier)
            print(json.dumps({'turn':turns,'kind':kind,'state':job.state,'stage':job.stage},ensure_ascii=False),flush=True)
            if job.state=='failed':
                raise RuntimeError('Isolated real material job failed: '+kind+' / '+job.error[:180])
    if turns>=160:
        raise TimeoutError('Isolated processing turn budget exhausted')


def main(paths):
    """Validate uploads from paths through the real parser/model; write aggregate report and retire temporary course/consents in finally."""
    if '/passai_test?' not in settings.database_url:
        raise ValueError('This validation requires the isolated passai_test database')
    report={'scope':'two user-supplied real mathematics documents; private isolated functional regression, not expert quality benchmark'}
    settings.auto_study_processing=False
    client=TestClient(app)
    credentials={'email':f'math-regression-{secrets.token_hex(8)}@example.com','password':secrets.token_urlsafe(24)}
    client.post('/api/v1/auth/register',json=credentials).raise_for_status()
    login=client.post('/api/v1/auth/login',json=credentials)
    login.raise_for_status()
    client.headers['X-CSRF-Token']=login.json()['csrf']
    client.put('/api/v1/account/profile',json={'ai_consent':True,'image_ai_consent':True}).raise_for_status()
    base=None
    started=time.monotonic()
    try:
        course=client.post('/api/v1/courses',json={'name':'真实数学资料隔离回归'})
        course.raise_for_status()
        course_id=course.json()['id']
        base='/api/v1/courses/'+course_id
        for path in paths:
            result=client.post(base+'/documents',data={'kind':'paper'},files={'file':(path.name,path.read_bytes(),'application/pdf')})
            result.raise_for_status()
            if '--reuse-transcripts' in sys.argv:
                with SessionLocal() as db:
                    current=db.get(Document,result.json()['document_id'])
                    cache=Path('data/math-validation-cache')/(current.sha256+'.json')
                    cached=db.scalar(select(Document).join(Course,Course.id==Document.course_id).join(User,User.id==Course.owner_id).where(
                        User.email.like('math-regression-%@example.com'),Document.sha256==current.sha256,Document.course_id!=course_id)
                        .order_by(Document.created_at.desc()))
                    cached_pages=cached.pages if cached else []
                    if cache.exists():
                        stored=json.loads(cache.read_text(encoding='utf-8'))
                        cached_pages=stored['pages'] if stored['sha256']==hashlib.sha256(path.read_bytes()).hexdigest() else []
                    if cached_pages and all(p.get('method')=='ai_vision' or p.get('layout',{}).get('role')=='answer_sheet' for p in cached_pages):
                        current.pages=cached_pages
                        current.state='review_required'
                        current.extraction={'vision_recovery':{'revision':current.revision,'completed':True,'method':'validated_same_hash_transcript'}}
                        job=db.get(Job,result.json()['job_id'])
                        job.state='cancelled'
                        extraction_job=enqueue(db,course_id,'extract',current.id,{'revision':current.revision})
                        if '--reuse-extraction' in sys.argv and cache.exists():
                            from app.schemas import ExtractionDraft
                            from app.workflows import finalize_extraction
                            prior=stored['extraction']
                            raw={**prior,'questions':prior['questions']+[u['candidate'] for u in prior.get('unresolved',[])]}
                            validated=finalize_extraction(ExtractionDraft.model_validate(raw),cached_pages)
                            extraction_job.result={'extraction':{'version':3,'segments':[{'pages':cached_pages,
                                'output':validated,'failures':0,'depth':0}]}}
                            report['structured_outputs_revalidated']=True
                        db.commit()
                        report['same_hash_transcripts_reused']=True
        drain_owned(course_id)
        with SessionLocal() as db:
            cache_dir=Path('data/math-validation-cache')
            cache_dir.mkdir(parents=True,exist_ok=True)
            for document in db.scalars(select(Document).where(Document.course_id==course_id)):
                (cache_dir/(document.sha256+'.json')).write_text(json.dumps({'sha256':document.sha256,'pages':document.pages,
                    'extraction':document.extraction},ensure_ascii=False),encoding='utf-8')
        # Exercise production adoption/matching, while forbidding speculative missing-answer generation during this corpus check.
        from app.study_automation import reconcile,summary
        settings.auto_study_processing=True
        settings.daily_model_calls=0
        with SessionLocal() as db:
            current=db.get(Course,course_id)
            matched=reconcile(db,current)
            db.commit()
            report['preparation']=summary(db,current)
            report['matching']=matched
            report['documents']=[{'filename':d.filename,'pages':len(d.pages),'questions':len(d.extraction.get('questions',[])),
                'unresolved':len(d.extraction.get('unresolved',[])),
                'fragments':len(d.extraction.get('answer_fragments',[])),
                'identity':[{'page':p['page'],'variant':p.get('layout',{}).get('variant',''),'role':p.get('layout',{}).get('role','')} for p in d.pages]}
                for d in db.scalars(select(Document).where(Document.course_id==course_id))]
            rows=list(db.scalars(select(Question).where(Question.course_id==course_id,Question.confirmed.is_(True))))
            report['question_map']=[{'document_index':next(i for i,d in enumerate(report['documents']) if d['filename']==db.get(Document,q.document_id).filename),
                'number':q.content.get('number',''),'variant':q.content.get('paper_label',''),
                'question_page':q.content['source']['page'],'provided':bool(q.content.get('reference_answer')),
                'answer_pages':([q.content['answer_source']['page']] if q.content.get('answer_source') else [])+
                    [m['reference']['source']['page'] for m in q.content.get('answer_matches',[])]} for q in rows]
        report['elapsed_seconds']=round(time.monotonic()-started,2)
        report['completed']=True
        expected={path.name:(30 if path.name.startswith('2021') else 17) for path in paths}
        report['acceptance']={
            'question_counts':all(d['questions']==expected[d['filename']] for d in report['documents']),
            'no_unrecovered_questions':report['preparation']['unrecovered']==0,
            'all_questions_have_provided_answers':report['preparation']['answered']==sum(expected.values()) and report['preparation']['ai_answers']==0,
            'paper_variants_isolated':all(not row['variant'] in ('A卷','B卷') or
                all(page==(3 if row['variant']=='A卷' else 6) for page in row['answer_pages']) for row in report['question_map'])}
        report['passed']=all(report['acceptance'].values())
        print(json.dumps({k:v for k,v in report.items() if k!='question_map'},ensure_ascii=False),flush=True)
        if not report['passed']:
            raise AssertionError('Real mathematics corpus acceptance did not pass; see aggregate report')
    finally:
        client.put('/api/v1/account/profile',json={'ai_consent':False,'image_ai_consent':False}).raise_for_status()
        report['consent_revoked']=True
        if base:
            client.delete(base).raise_for_status()
            report['temporary_course_deleted']=True
        Path('docs/math-material-regression.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


if __name__=='__main__':
    main([Path(value) for value in sys.argv[1:] if not value.startswith('--')])
