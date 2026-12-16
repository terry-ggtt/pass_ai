"""Actual-file regression for bulk extraction, current-revision progress and planning-time exam dates."""
from datetime import timedelta
from pathlib import Path
from sqlalchemy import select
from test_api import clients,account,drain
from app.db import SessionLocal
from app.models import Job,Document,now


def upload(client,base,name):
    """Upload a self-authored real PDF as name into owned base; return its independent document ID without running its task."""
    result=client.post(base+'/documents',files={'file':(name,Path('samples/calculus/calculus-2024.pdf').read_bytes(),'application/pdf')},data={'kind':'paper','year':2024})
    assert result.status_code==202,result.text
    return result.json()['document_id']


def test_bulk_reuses_parse_and_extract_jobs_and_keeps_confirmed_content(clients):
    """Bulk current uploads once, chain queued parsing, expose filename/error and hide obsolete failures while keeping other users isolated."""
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'批量提取交互测试'}).json()
    base='/api/v1/courses/'+course['id']
    ids=[upload(a,base,name) for name in ('第一份.pdf','第二份.pdf','已校对.pdf')]
    drain()
    confirmed=next(d for d in a.get(base+'/documents').json() if d['id']==ids[2])
    result=a.put(base+'/documents/'+ids[2],json={**confirmed,'expected_revision':confirmed['revision'],'confirm':True})
    assert result.status_code==200,result.text
    drain()
    upload(a,base,'仍在解析.pdf')
    assert b.post(base+'/documents/extract-all',json={}).status_code==404
    result=a.post(base+'/documents/extract-all',json={})
    assert result.status_code==202,result.text
    assert result.json()['queued']==2 and result.json()['processing']==1 and result.json()['skipped_confirmed']==1
    repeated=a.post(base+'/documents/extract-all',json={}).json()
    assert repeated['queued']==0 and repeated['processing']==3
    single=a.post(base+'/documents/'+ids[0]+'/extract',json={}).json()
    assert single['job_id']==next(r['job_id'] for r in result.json()['documents'] if r['document_id']==ids[0])
    drain()  # Explicit requests fail safely without AI consent; no provider calls are made.
    docs=a.get(base+'/documents').json()
    failed=next(d for d in docs if d['id']==ids[0])
    assert failed['processing']['kind']=='extract' and failed['processing']['state']=='failed' and failed['processing']['error']
    protected=next(d for d in docs if d['id']==ids[2])
    assert protected['confirmed'] and protected['revision']==confirmed['revision']+1
    jobs=a.get(base+'/jobs').json()
    assert any(j['resource_name']=='仍在解析.pdf' and j['kind']=='extract' and j['state']=='failed' for j in jobs)
    assert all('lease_token' not in j and 'input' not in j for j in jobs)
    with SessionLocal() as db:
        assert len(list(db.scalars(select(Job).where(Job.course_id==course['id'],Job.kind=='extract'))))==3
    retried=a.post(base+'/jobs/'+failed['processing']['job_id']+'/retry',json={})
    assert retried.status_code==202
    assert next(d for d in a.get(base+'/documents').json() if d['id']==ids[0])['processing']['state']=='queued'
    other=next(d for d in docs if d['id']==ids[1])
    assert a.put(base+'/documents/'+ids[1],json={**other,'expected_revision':other['revision'],'confirm':False}).status_code==200
    assert next(d for d in a.get(base+'/documents').json() if d['id']==ids[1])['processing'] is None
    drain()


def test_planning_date_updates_priorities_atomically_and_preserves_completion(clients):
    """Ask for date at plan creation; recalculate current priorities with same weights and retain completed tasks without partial changes on failure."""
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'计划日期交互测试'}).json()
    base='/api/v1/courses/'+course['id']
    assert course['exam_date']==''
    assert a.post(base+'/knowledge',json={'name':'导数'}).status_code==201
    weights={'F':.4,'S':.2,'T':.1,'E':.2,'P':.1}
    assert a.post(base+'/analysis',json=weights).status_code==200
    exam_date=(now()+timedelta(days=400)).date().isoformat()
    assert b.post(base+'/study-plan',json={'exam_date':exam_date}).status_code==404
    result=a.post(base+'/study-plan',json={'exam_date':exam_date,'minutes':45})
    assert result.status_code==200,result.text
    assert a.get(base).json()['exam_date']==exam_date
    analysis=a.get(base+'/analysis').json()
    assert not analysis['stale'] and analysis['payload']['target']['exam_date']==exam_date and analysis['payload']['weights']==weights
    plan=result.json()
    item=plan['items'][0]
    assert a.put(base+'/study-plan/'+plan['id'],json={'item_id':item['id'],'state':'done'}).status_code==200
    newer=(now()+timedelta(days=410)).date().isoformat()
    updated=a.post(base+'/study-plan',json={'exam_date':newer})
    assert updated.status_code==200,updated.text
    assert any(i['id']==item['id'] and i['state']=='done' for i in updated.json()['items'])
    assert a.post(base+'/study-plan',json={'exam_date':'2000-01-01'}).status_code==422
    assert a.get(base).json()['exam_date']==newer
    empty=a.post('/api/v1/courses',json={'name':'尚未分析'}).json()
    emptybase='/api/v1/courses/'+empty['id']
    assert a.post(emptybase+'/study-plan',json={'exam_date':exam_date}).status_code==409
    assert a.get(emptybase).json()['exam_date']==''


def test_official_school_prefix_lookup_is_metadata_only(clients):
    """Return official prefix-first school suggestions to logged-in users without creating university bindings or guessing domains."""
    a,b=clients
    result=a.get('/api/v1/course-options/schools',params={'q':'安徽'})
    assert result.status_code==200,result.text
    data=result.json()
    assert len(data['items'])>=10 and all(s['name'].startswith('安徽') for s in data['items'])
    assert data['source_url'].startswith('https://www.moe.gov.cn/')
    assert a.get('/api/v1/course-options/schools',params={'q':'安徽师范大学'}).json()['items'][0]['name']=='安徽师范大学'
    assert a.get('/api/v1/course-options/schools',params={'q':'%_no_school'}).json()['items']==[]
    assert a.get('/api/v1/course-options/schools',params={'q':'安徽','limit':1000}).status_code==422
    assert a.get('/api/v1/identity').json()['binding'] is None
    assert all('domain' not in s and 'id' not in s for s in data['items'])
