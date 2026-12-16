"""V0.3 acceptance: real uploads/indexing, de-duplicated evidence, private adaptation and temporal evaluation."""
from copy import deepcopy
from pathlib import Path
from datetime import timedelta
import pytest
from sqlalchemy import select
from test_api import account,drain
from test_campus import campus,bind_and_verify,setup_shared,share,approve
from app.db import SessionLocal
from app.models import SharedProjection,Question,MaterialGrant,now
from app.shared_analysis import analyze_sources,deduplicate,unique_questions
from app.shared_kb import maintain_shared,collection
from app.retrieval import client as vector_client
from app.evaluation import metrics,rank_metrics,backtest
from app.schemas import Weights
from test_core import question


def source(year=2024,identifier='a'):
    """Return an independent approved source snapshot for deterministic dedup/time-split checks."""
    return {'grant_id':identifier,'shared_course_id':'s','revision':1,'filename':identifier+'.pdf','sha256':identifier,
        'kind':'paper','year':year,'teacher':'t','semester':str(year),'syllabus_version':'v','trust':1.,'complete':True,
        'total_score':10,'confirmed':True,'provenance_kind':'teacher','pages':[{'page':1,'text':'导数 切线斜率'}],
        'extraction':{'questions':[question()],'signals':[]}}


def test_cross_scan_dedup_provenance_conflicts_and_future_split():
    """Same-year re-scans retain per-source pages but one frequency; future/AI/student signals never inflate history."""
    a=source()
    b=source(identifier='b')
    b['extraction']['questions'][0]['source']['page']=3
    duplicate=source(identifier='duplicate')
    duplicate['sha256']='a'
    future=source(2028,'future')
    ai=source(2023,'ai')
    ai['provenance_kind']='ai_inference'
    notes=source(identifier='notes')
    notes.update(kind='teacher_focus',provenance_kind='student_notes')
    notes['extraction']={'questions':[],'signals':[{'knowledge':'导数','level':'explicit','source':{'page':1,'quote':'导数'}}]}
    result=analyze_sources([a,b,duplicate,future,ai,notes],{'exam_date':'2026-01-01','teacher':'t','syllabus_version':'v'},Weights())
    assert result['sample_count']==1
    assert result['rows'][0]['components']['E'] is None
    assert result['coverage']['duplicate_uploads']==2
    canonical=deduplicate([a,b,duplicate])
    assert canonical[0]['paper_id']==deduplicate([a,b])[0]['paper_id']
    refs=unique_questions(canonical)[0]['sources']
    assert len(refs)==3 and next(r for r in refs if r['grant_id']=='b')['page']==3
    conflicting=deepcopy(b)
    conflicting['extraction']['questions'][0]['knowledge']=['另一个考点']
    ambiguous=analyze_sources([a,conflicting],{'exam_date':'2026-01-01'},Weights())
    assert ambiguous['sample_count']==0 and ambiguous['coverage']['mapping_conflicts']==1
    replay=backtest([a,b,future],2024,2025,{'导数':3})
    assert replay['training_papers']==1 and all(r['grant_id']!='future' for r in replay['training_manifest'])
    with pytest.raises(ValueError):
        backtest([a],2025,2025,{})
    conflict=deepcopy(a)
    conflict.update(grant_id='bad-year',year=2025)
    assert analyze_sources([a,conflict],{'exam_date':'2026-01-01'},Weights())['sample_count']==0


def test_metrics_missing_outputs_and_nonperfect_rank():
    """Missing/unmatched predictions are failures, absent generations unscored, and reversed relevance has NDCG below one."""
    reference={'questions':[{'id':'q','stem':'x','knowledge':['k'],'answer':'2','document_id':'d','page':1}],
        'relevance':{'a':3,'b':1},'variants':[{'id':'bad','valid':False}]}
    result=metrics(reference,{'questions':[],'citations':[],'ranking':['b','a']},{'d':{1:'x'}},2)
    assert result['extraction_recall']==0 and result['knowledge_mapping_accuracy']==0 and result['answer_accuracy']==0
    assert result['question_validity'] is None and result['cross_document_citation_accuracy'] is None
    assert 0<result['ndcg_at_k']<1 and result['recall_at_k']==1
    predicted={'questions':[{'id':'q','stem':'x','knowledge':['k'],'answer':'wrong'}],
        'citations':[{'question_id':'q','document_id':'other','page':1,'quote':'x'}],'variants':[{'id':'bad'}]}
    result=metrics(reference,predicted,{'other':{1:'x'}})
    assert result['answer_accuracy']==0 and result['cross_document_citation_accuracy']==0 and result['question_validity']==0


def confirmed_upload(a,base,year=2024):
    """Upload a real fixture, parse it, and manually confirm exact evidence with two distinct knowledge labels."""
    path=Path(f'samples/calculus/calculus-{year}.pdf')
    response=a.post(base+'/documents',files={'file':(path.name,path.read_bytes(),'application/pdf')},data={'kind':'paper','year':year})
    assert response.status_code==202,response.text
    drain()
    doc=next(d for d in a.get(base+'/documents').json() if d['id']==response.json()['document_id'])
    q={'year':year,'type':'choice','stem':'函数 f(x)=x^2 的导数是？','score':5,'knowledge':['导数计算','幂函数求导'],
        'source':{'page':1,'quote':'导数'},'options':{'A':'x','B':'2x'},'reference_answer':'B',
        'answer_source':{'page':1,'quote':'参考答案：B'},'rubric':[],'children':[],'difficulty':'medium'}
    result=a.put(base+'/documents/'+doc['id'],json={**doc,'expected_revision':doc['revision'],
        'extraction':{'questions':[q]},'complete':True,'total_score':5,'confirm':True})
    assert result.status_code==200,result.text
    drain()
    return doc['id']


def test_shared_incremental_private_adaptive_and_revocation(campus):
    """Two contributors share duplicate actual uploads; reader practices, grades privately, then loses all new access on revocation."""
    operator,a,b,unverified,school=campus
    bind_and_verify(a,operator,school['id'])
    bind_and_verify(b,operator,school['id'])
    base,shared=setup_shared(a,school['id'])
    sid=shared['id']
    sharedbase='/api/v1/shared-courses/'+sid
    assert b.post(sharedbase+'/join',json={}).status_code==200
    private=b.post('/api/v1/courses',json={'name':'我的高数','exam_date':(now()+timedelta(days=10)).date().isoformat()}).json()
    bbase='/api/v1/courses/'+private['id']
    assert b.put(bbase+'/shared-link',json={'shared_course_id':sid}).status_code==200
    did=confirmed_upload(a,base)
    other=confirmed_upload(b,bbase)
    ga=share(a,base,did,sid)
    gb=share(b,bbase,other,sid)
    approve(operator,ga)
    approve(operator,gb)
    drain()
    kb=b.get(sharedbase+'/knowledge-base')
    assert kb.status_code==200,kb.text
    assert kb.json()['indexed_count']==2 and kb.json()['canonical_count']==1 and len(kb.json()['questions'])==1
    assert len(kb.json()['questions'][0]['sources'])==2
    assert unverified.get(sharedbase+'/knowledge-base').status_code==403
    result=b.post(sharedbase+'/analysis',json={})
    assert result.status_code==200,result.text
    assert result.json()['sample_count']==1 and result.json()['coverage']['duplicate_uploads']==1
    assert len(result.json()['rows'][0]['evidence'][0]['sources'])==2
    assert b.post(sharedbase+'/analysis',json={'exam_date':'2026-99-99'}).status_code==422
    before=b.get(bbase+'/learning-profile').json()
    assert all(p['mastery'] is None for p in before['knowledge'])
    # A third reader without own matching questions exercises shared-to-private question import.
    c=account()
    try:
        bind_and_verify(c,operator,school['id'])
        assert c.post(sharedbase+'/join',json={}).status_code==200
        ccourse=c.post('/api/v1/courses',json={'name':'读者高数'}).json()
        cbase='/api/v1/courses/'+ccourse['id']
        assert c.put(cbase+'/shared-link',json={'shared_course_id':sid}).status_code==200
        command={'count':1,'minutes':10,'shared_course_ids':[sid]}
        preview=c.post(cbase+'/adaptive/preview',json=command)
        assert preview.status_code==200,preview.text
        assert 'reference_answer' not in preview.json()['items'][0]['content']
        started=c.post(cbase+'/adaptive/start',json=command)
        assert started.status_code==201,started.text
        exam=started.json()
        item=exam['items'][0]['id']
        assert 'reference_answer' not in exam['items'][0]['content']
        assert c.put(cbase+'/exams/'+exam['id']+'/responses',json={'expected_version':0,'responses':{item:'A'}}).status_code==200
        assert c.post(cbase+'/exams/'+exam['id']+'/submit',json={}).status_code==202
        drain()
        personal=c.get(cbase+'/learning-profile').json()
        assert len(personal['history'])==1 and all(p['mastery']<.5 for p in personal['knowledge'])
        assert c.get(cbase+'/wrong-questions').json()
        assert a.get(cbase+'/learning-profile').status_code==404
        assert b.post(cbase+'/adaptive/start',json={}).status_code==404
        assert not b.get(bbase+'/learning-profile').json()['history']
        assert a.get('/api/v1/contributions/me').json()['uses']==1
        again=c.post(cbase+'/adaptive/start',json=command)
        assert again.status_code==201,again.text
        assert again.json()['items'][0]['question_id']==exam['items'][0]['question_id']
        preview=c.post(cbase+'/adaptive/preview',json=command).json()
        assert preview['items'][0]['components']['wrong']>0
        assert preview['items'][0]['mastery']<.5
        # Daily download/use credit is idempotent even after practice already credited the document.
        assert c.get('/api/v1/shared-materials/'+ga+'/download').status_code==200
        assert a.get('/api/v1/contributions/me').json()['uses']==1
        assert c.post(sharedbase+'/search',json={'query':'导数'}).json()
        correction=b.post(sharedbase+'/corrections',json={'kind':'knowledge_alias','alias':'导数计算','canonical':'幂函数求导'})
        assert correction.status_code==201,correction.text
        cid=correction.json()['id']
        assert b.post('/api/v1/moderation/knowledge-corrections/'+cid,json={'decision':'approved'}).status_code==403
        assert operator.post('/api/v1/moderation/knowledge-corrections/'+cid,json={'decision':'approved'}).status_code==200
        assert b.get(sharedbase+'/knowledge-base').json()['questions'][0]['content']['knowledge']==['幂函数求导']
        # Both sources withdrawn: old vectors must not authorize retrieval or a new adaptive exam.
        assert a.put(base+'/documents/'+did+'/sharing',json={'visibility':'private'}).status_code==200
        assert b.put(bbase+'/documents/'+other+'/sharing',json={'visibility':'private'}).status_code==200
        assert c.get(sharedbase+'/knowledge-base').json()['indexed_count']==0
        assert c.post(sharedbase+'/search',json={'query':'导数'}).json()==[]
        assert c.post(cbase+'/adaptive/start',json=command).status_code==409
        assert c.get('/api/v1/shared-materials/'+ga+'/download').status_code==404
        assert c.get(cbase+'/learning-profile').json()['history']  # Explicit personal practice snapshot remains private.
        with SessionLocal() as db:
            maintain_shared(db)
            db.commit()
            assert all(p.status=='withdrawn' and not p.payload for p in db.scalars(select(SharedProjection).where(SharedProjection.grant_id.in_([ga,gb]))))
    finally:
        from app.identity_service import revoke_identity_grants
        from app.models import UniversityIdentity
        with SessionLocal() as db:
            identity=db.scalar(select(UniversityIdentity).where(UniversityIdentity.user_id==c.get('/api/v1/auth/me').json()['id']))
            revoke_identity_grants(db,identity.user_id)
            identity.state='unverified'
            db.commit()


def test_shared_new_revision_and_refresh_idempotence(campus):
    """Approved source edits stop the old projection immediately, schedule one new version after review, and keep history count stable."""
    operator,a,b,unverified,school=campus
    bind_and_verify(a,operator,school['id'])
    bind_and_verify(b,operator,school['id'])
    base,shared=setup_shared(a,school['id'])
    sharedbase='/api/v1/shared-courses/'+shared['id']
    assert b.post(sharedbase+'/join',json={}).status_code==200
    did=confirmed_upload(a,base)
    grant=share(a,base,did,shared['id'])
    approve(operator,grant)
    drain()
    for _ in range(2):
        assert b.post(sharedbase+'/knowledge-base/refresh',json={}).status_code==200
    with SessionLocal() as db:
        assert len(list(db.scalars(select(SharedProjection).where(SharedProjection.grant_id==grant))))==1
    doc=next(d for d in a.get(base+'/documents').json() if d['id']==did)
    changed=a.put(base+'/documents/'+did,json={**doc,'expected_revision':doc['revision'],'confirm':True})
    assert changed.status_code==200,changed.text
    assert b.get(sharedbase+'/knowledge-base').json()['indexed_count']==0
    approve(operator,grant)
    drain()
    assert b.get(sharedbase+'/knowledge-base').json()['indexed_count']==1
    assert b.post(sharedbase+'/analysis',json={}).json()['sample_count']==1
    with SessionLocal() as db:
        projections=list(db.scalars(select(SharedProjection).where(SharedProjection.grant_id==grant)))
        assert len(projections)==2 and max(p.revision for p in projections)==doc['revision']+1


def test_explicit_teacher_semester_comparison_requires_every_membership(campus):
    """Compare two years/teachers only after joining both coded cohorts; a same-name different-code course cannot merge."""
    operator,a,b,unverified,school=campus
    bind_and_verify(a,operator,school['id'])
    bind_and_verify(b,operator,school['id'])
    base,first=setup_shared(a,school['id'])
    bcourse=b.post('/api/v1/courses',json={'name':'同名高数'}).json()
    bbase='/api/v1/courses/'+bcourse['id']
    second=b.post('/api/v1/shared-courses',json={'university_id':school['id'],'name':'高等数学','course_code':'MATH-101',
        'major':'计算机','teacher':'另一位教师','semester':'2025秋'}).json()
    assert b.put(bbase+'/shared-link',json={'shared_course_id':second['id']}).status_code==200
    one=confirmed_upload(a,base,2024)
    two=confirmed_upload(b,bbase,2023)
    approve(operator,share(a,base,one,first['id']))
    approve(operator,share(b,bbase,two,second['id']))
    drain()
    url='/api/v1/shared-courses/'+first['id']
    assert b.get(url+'/knowledge-base').status_code==403
    assert a.post(url+'/analysis',json={'compare_ids':[second['id']]}).status_code==403
    assert a.post('/api/v1/shared-courses/'+second['id']+'/join',json={}).status_code==200
    result=a.post(url+'/analysis',json={'compare_ids':[second['id']]})
    assert result.status_code==200,result.text
    assert result.json()['sample_count']==2 and len(result.json()['cohorts'])==2
    assert {c['teacher'] for c in result.json()['cohorts']}=={'测试教师','另一位教师'}
    assert all(c['analysis']['sample_count']==1 for c in result.json()['cohorts'])
    assert len(a.get(url+'/knowledge-base').json()['questions'])==1
    wrong=a.post('/api/v1/shared-courses',json={'university_id':school['id'],'name':'高等数学','course_code':'OTHER',
        'major':'计算机','teacher':'测试教师','semester':'2024秋'}).json()
    assert a.post(url+'/analysis',json={'compare_ids':[wrong['id']]}).status_code==422
