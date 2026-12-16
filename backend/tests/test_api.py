"""Integration against real PostgreSQL/Redis; manual-confirmed extraction isolates AI availability."""
from datetime import timedelta
from pathlib import Path
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import app
from app.db import SessionLocal
from app.models import Job, Course, Document, Question, Exam, now
from app.jobs import run_once, claim, process
from app.config import settings


def account():
    """Register/login a unique real test account; return an authenticated HTTP client with CSRF headers."""
    client=TestClient(app)
    credentials={'email':f'test-{uuid4().hex}@example.com','password':'PassAI-test-2026!'}
    assert client.post('/api/v1/auth/register',json=credentials).status_code==201
    response=client.post('/api/v1/auth/login',json=credentials)
    assert response.status_code==200,response.text
    client.headers['X-CSRF-Token']=response.json()['csrf']
    return client


def drain():
    """Run pending database jobs locally, bounded to avoid an infinite queue during failed tests."""
    for _ in range(30):
        if not run_once():
            return
    raise AssertionError('Queue did not become idle')


@pytest.fixture
def clients():
    """Provide two private users for isolation checks; model auto-extraction stays disabled in ordinary tests."""
    old=settings.ai_consent
    settings.ai_consent=False
    a,b=account(),account()
    yield a,b
    settings.ai_consent=old


def test_uploaded_course_to_exam_and_wrong_review(clients):
    """Complete real-file upload/parse/manual-confirm/statistics/exam/grade/wrong/plan and prove isolation."""
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'高等数学集成测试','teacher':'测试教师','syllabus_version':'v1',
        'exam_date':(now()+timedelta(days=20)).date().isoformat()}).json()
    base='/api/v1/courses/'+course['id']
    assert b.get(base).status_code==404
    assert b.put(base,json={'name':'窃取'}).status_code==404
    assert b.post(base+'/analysis',json={}).status_code==404
    no_csrf=a.headers.pop('X-CSRF-Token')
    assert a.post('/api/v1/courses',json={'name':'被阻止'}).status_code==403
    a.headers['X-CSRF-Token']=no_csrf
    doc_ids=[]
    for year in (2023,2024,2025):
        path=Path(f'samples/calculus/calculus-{year}.pdf')
        response=a.post(base+'/documents',files={'file':(path.name,path.read_bytes(),'application/pdf')},data={'kind':'paper','year':year})
        assert response.status_code==202,response.text
        doc_ids.append(response.json()['document_id'])
    drain()
    docs=a.get(base+'/documents').json()
    for doc in docs:
        assert doc['pages']
        text=doc['pages'][0]['text']
        q={'year':doc['year'],'type':'choice','stem':'函数 x^2 的导数是？','score':5,'knowledge':['导数的计算'],
           'source':{'page':1,'quote':'导数'},'options':{'A':'x','B':'2x'},'reference_answer':'B',
           'answer_source':{'page':1,'quote':'参考答案：B'},'rubric':[],'children':[]}
        assert '参考答案：B' in text
        response=a.put(base+'/documents/'+doc['id'],json={**doc,'expected_revision':doc['revision'],
            'extraction':{'questions':[q]},'complete':True,'total_score':5,'confirm':True})
        assert response.status_code==200,response.text
        # Confirmed facts are testable independently of external AI; local embedding can still run without remote consent.
        assert a.put(base+'/documents/'+doc['id'],json={**doc,'expected_revision':doc['revision'],'extraction':{},'confirm':False}).status_code==409
    drain()
    assert b.get(base+'/documents').status_code==404
    assert b.get(base+'/documents/'+doc_ids[0]+'/download').status_code==404
    assert b.get(base+'/jobs').status_code==404
    analysis=a.post(base+'/analysis',json={})
    assert analysis.status_code==200,analysis.text
    data=analysis.json()['payload']
    assert data['sample_count']==3
    assert data['rows'][0]['components']['F']==1
    assert len(data['rows'][0]['evidence'])==3
    question=a.get(base+'/questions').json()[0]
    assert b.post(base+'/questions/'+question['id']+'/reference',json={'document_id':doc_ids[0],
        'source':{'page':1,'quote':'参考答案：B'},'answer':'B','rubric':[]}).status_code==404
    linked=a.post(base+'/questions/'+question['id']+'/reference',json={'document_id':question['document_id'],
        'source':{'page':1,'quote':'参考答案：B'},'answer':'B','rubric':[]})
    assert linked.status_code==200,linked.text
    assert linked.json()['content']['linked_reference']['origin']=='human_confirmed_reference'
    assert a.post(base+'/questions/'+question['id']+'/reference',json={'document_id':question['document_id'],
        'source':{'page':1,'quote':'伪造来源'},'answer':'错误答案','rubric':[]}).status_code==422
    assert a.post(base+'/analysis',json={}).status_code==200
    exam=a.post(base+'/exams',json={'mode':'historical','document_id':doc_ids[0],'count':1,'minutes':10})
    assert exam.status_code==201,exam.text
    exam=exam.json()
    assert 'reference_answer' not in exam['items'][0]['content']
    assert b.put(base+'/exams/'+exam['id']+'/responses',json={'responses':{},'expected_version':0}).status_code==404
    item=exam['items'][0]['id']
    assert a.put(base+'/exams/'+exam['id']+'/responses',json={'responses':{item:'A'},'expected_version':0}).status_code==200
    assert a.put(base+'/exams/'+exam['id']+'/responses',json={'responses':{item:'B'},'expected_version':0}).status_code==409
    submitted=a.post(base+'/exams/'+exam['id']+'/submit',json={}).json()
    assert a.post(base+'/exams/'+exam['id']+'/submit',json={}).json()['job_id']==submitted['job_id']
    drain()
    assert a.get(base+'/exams').json()[0]['grading']['score']==0
    wrong=a.get(base+'/wrong-questions').json()
    assert len(wrong)==1 and wrong[0]['history'][0]['response']=='A'
    plan=a.post(base+'/study-plan',json={})
    assert plan.status_code==200,plan.text
    assert plan.json()['items'][0]['reason']=='错题优先'
    assert a.delete(base).status_code==202
    assert a.get(base).status_code==404
    assert a.get(base+'/documents/'+doc_ids[0]+'/download').status_code==404
    drain()


def test_lease_recovery_and_stale_publication(clients):
    """Expired lease is reclaimed; stale worker token cannot replace newer task output."""
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'租约测试'}).json()
    with SessionLocal() as db:
        job=Job(course_id=course['id'],kind='unknown',resource_id=course['id'],state='running',attempts=1,
                lease_until=now()-timedelta(seconds=1),lease_token='old-token')
        db.add(job)
        db.commit()
        job_id=job.id
    acquired=claim()
    assert acquired and acquired[0]==job_id and acquired[1]!='old-token'
    process(job_id,'old-token')
    with SessionLocal() as db:
        assert db.get(Job,job_id).state=='running'
    process(*acquired)
    with SessionLocal() as db:
        assert db.get(Job,job_id).state=='failed'


def test_knowledge_exam_only_includes_matching_subquestions(clients):
    """A parent question spanning two topics must not bring an unrelated leaf into a knowledge-filtered exam."""
    from app.content import remap
    from app.models import KnowledgePoint
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'子题组卷测试'}).json()
    def child(name):
        """Return a valid five-point objective leaf for the named knowledge point."""
        return {'type':'choice','stem':name+'例题','score':5,'knowledge':[name],'source':{'page':1,'quote':name},
            'options':{'A':'正确','B':'错误'},'reference_answer':'A','answer_source':{'page':1,'quote':'A'},'children':[],'rubric':[]}
    with SessionLocal() as db:
        row=Question(course_id=course['id'],ordinal=0,origin='generated',confirmed=True,content={
            'type':'short','stem':'分别完成以下题目','score':10,'knowledge':[],
            'source':{'page':1,'quote':'题目'},'children':[child('导数'),child('积分')]})
        db.add(row)
        db.flush()
        remap(db,row)
        db.commit()
        point=db.scalar(select(KnowledgePoint).where(KnowledgePoint.course_id==course['id'],KnowledgePoint.name=='导数'))
        point_id=point.id
    response=a.post('/api/v1/courses/'+course['id']+'/exams',json={'mode':'knowledge','knowledge_ids':[point_id],'count':10})
    assert response.status_code==201,response.text
    items=response.json()['items']
    assert len(items)==1 and '导数' in items[0]['content']['stem'] and '积分' not in items[0]['content']['stem']
