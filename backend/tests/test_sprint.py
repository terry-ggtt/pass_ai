"""Sprint acceptance: real private uploads, reproducible ranking, score conservation, temporal isolation and staged jobs."""
from copy import deepcopy
from datetime import date
import pytest
from pydantic import ValidationError
from sqlalchemy import select
from app.sprint import SprintInput, calculate, backtest, fingerprint
from app.models import Job, SprintReport
from app.db import SessionLocal
from test_core import question
from test_api import clients, drain
from test_v03 import confirmed_upload


def fixture():
    """Return three comparable papers, canonical points, published bank and known target for deterministic tests."""
    docs=[]
    bank=[]
    points=[{'id':'k1','name':'导数','aliases':[]},{'id':'k2','name':'极限','aliases':[]}]
    for year in (2022,2023,2024):
        q=question()
        q.update(knowledge=['导数','极限'],difficulty='easy',year=year)
        doc={'id':str(year),'filename':str(year)+'.pdf','sha256':str(year),'revision':1,'year':year,'kind':'paper','state':'ready',
            'confirmed':True,'complete':True,'teacher':'t','syllabus_version':'v','total_score':10,'trust':1,'extraction':{'questions':[q]},'pages':[]}
        docs.append(doc)
        bank.append({'id':'q'+str(year),'document_id':doc['id'],'origin':'historical','confirmed':True,'content':q})
    return docs,points,bank,{'teacher':'t','syllabus_version':'v'}


def test_conservation_repeat_budget_and_unknown_scores():
    """Duplicates retain attribution once, multi-label coverage never doubles points, and daily allocations fit real minutes."""
    docs,points,bank,target=fixture()
    duplicate=deepcopy(docs[0]);duplicate.update(id='rescan',sha256='different-bytes')
    config=SprintInput(days=1,daily_minutes=60)
    result=calculate([*docs,duplicate],points,bank,{},target,config,date(2025,1,1))
    assert result['sample_count']==3 and result['duplicate_uploads']==1
    assert all(r['metrics']['frequency']==1 and r['metrics']['score_share']==.5 for r in result['rows'])
    assert all(r['repeat_year_groups']==[[2022,2023,2024]] for r in result['rows'])
    assert result['coverage_ratio']==1 and all(h['covered']==10 for h in result['history_coverage'])
    assert len(result['selected_knowledge'])==1  # same question's second label adds no coverage
    assert sum(t['minutes'] for t in result['tasks'])==result['scheduled_minutes']<=60
    assert all(sum(t['minutes'] for t in result['tasks'] if t['day']==d)<=60 for d in range(1,2))
    docs[0]['extraction']['questions'][0]['score']=None
    missing=calculate(docs[:1],points,bank,{},target,config,date(2025,1,1))
    assert missing['coverage_ratio'] is None and missing['rows'][0]['metrics']['score_share'] is None
    assert missing['rows'][0]['confidence_label']=='资料有限'
    assert missing['rows'][0]['mastery'] is None
    indexing=deepcopy(docs);indexing[0]['state']='indexing'
    assert fingerprint(indexing,{},target)==fingerprint(docs,{},target)
    conflicting=deepcopy(docs[1]);conflicting.update(id='wrong-year',year=2025)
    conflict=calculate([docs[1],conflicting],points,bank,{},target,config,date(2026,1,1))
    assert conflict['sample_count']==0  # same bytes cannot establish two historical years


def test_source_context_learning_cost_and_provisional():
    """Conflicting teachers/versions never pool, future files cannot alter current ranks, and practice mastery changes learning yield only."""
    docs,points,bank,target=fixture()
    baseline=calculate(docs,points,bank,{},target,SprintInput(),date(2025,1,1))
    wrong=deepcopy(docs[0]);wrong.update(id='wrong',sha256='wrong',teacher='different')
    future=deepcopy(docs[0]);future.update(id='future',sha256='future',year=2029)
    changed=calculate([*docs,wrong,future],points,bank,{'knowledge':[{'name':'导数','mastery':.9,'attempts':20}]},target,SprintInput(),date(2025,1,1))
    assert changed['sample_count']==3 and changed['source_count']==3
    a=next(r for r in changed['rows'] if r['name']=='导数')
    b=next(r for r in baseline['rows'] if r['name']=='导数')
    assert a['priority']==b['priority'] and a['speed_priority']<b['speed_priority']
    draft=deepcopy(docs[0]);draft.update(year=None,complete=False,confirmed=False)
    provisional=calculate([draft],points,bank,{},target,SprintInput(),date(2025,1,1))
    assert provisional['sample_count']==0 and provisional['rows'][0]['basis']=='available_materials'
    assert provisional['coverage_ratio'] is None
    mixed=deepcopy(docs);mixed[-1]['teacher']='other-teacher'
    separated=calculate(mixed,points,bank,{}, {},SprintInput(),date(2025,1,1))
    assert separated['sample_count']==0 and separated['context_conflicts']['teacher']==['other-teacher','t']


def test_partial_history_counts_years_without_inventing_full_score_coverage():
    """Count verified dated partial papers as observed history; duplicates have one evidence row and cannot imply full-paper score coverage."""
    docs,points,bank,target=fixture()
    for doc in docs:
        doc['complete']=False
        doc['extraction']['questions'].append(deepcopy(doc['extraction']['questions'][0]))
    result=calculate(docs,points,bank,{},target,SprintInput(),date(2025,1,1))
    assert result['sample_count']==3 and result['distinct_years']==3
    assert result['complete_sample_count']==result['scored_sample_count']==0
    assert result['coverage_ratio'] is None and not result['history_coverage']
    assert all(len(row['evidence'])==3 and row['basis']=='history' for row in result['rows'])
    assert all('完整试卷分值统计不可用' in source['reason'] for source in result['source_audit'])


def test_plan_groups_stages_and_labels_budget_continuations():
    """Schedule each knowledge unit contiguously, distinguish necessary cross-day continuation and preserve total allocated minutes."""
    docs,points,bank,target=fixture()
    for doc in docs:doc['complete']=False
    result=calculate(docs,points,bank,{},target,SprintInput(days=3,daily_minutes=20),date(2025,1,1))
    sequence=[]
    for task in result['tasks']:
        if not sequence or sequence[-1]!=task['knowledge_id']:sequence.append(task['knowledge_id'])
    assert len(sequence)==len(set(sequence))==2
    assert sum(task['minutes'] for task in result['tasks'])==result['scheduled_minutes']
    assert any('（续）' in task['label'] for task in result['tasks'])
    assert all(sum(t['minutes'] for t in result['tasks'] if t['day']==day)<=20 for day in (1,2,3))


def test_target_changes_scope_and_time_split_no_future_leakage():
    """Lower coverage target selects fewer independent units; changing held-out answers/teacher notes cannot change training ranking."""
    docs,points,bank,target=fixture()
    for doc in docs:
        second=deepcopy(doc['extraction']['questions'][0]);second.update(stem='求极限的新问题',knowledge=['极限'],score=5)
        doc['extraction']['questions'][0].update(knowledge=['导数'],score=5)
        doc['extraction']['questions'].append(second)
        bank.append({'id':'other'+doc['id'],'document_id':doc['id'],'origin':'historical','confirmed':True,'content':second})
    low=calculate(docs,points,bank,{},target,SprintInput(target_score=40),date(2025,1,1))
    high=calculate(docs,points,bank,{},target,SprintInput(target_score=90),date(2025,1,1))
    assert len(low['selected_knowledge'])==1 and len(high['selected_knowledge'])==2
    replay=backtest(docs,points,bank,target,SprintInput(),2023,2024,1)
    altered=deepcopy(docs)
    altered[-1]['extraction']['questions']=[{**question(),'knowledge':['未来考点']}]
    after=backtest(altered,points+[{'id':'f','name':'未来考点','aliases':[]}],bank,target,SprintInput(),2023,2024,1)
    assert replay['ranking']==after['ranking'] and replay['training_manifest']==after['training_manifest']
    assert all(m['id']!='2024' for m in replay['training_manifest'])
    assert replay['variant_validity'] is None and replay['score_improvement_per_hour'] is None
    empty=backtest(docs,points,bank,target,SprintInput(),2024,2025,1)
    assert empty['top_k_hit_rate'] is None and empty['type_precision'] is None
    with pytest.raises(ValueError):backtest(docs,points,bank,target,SprintInput(),2024,2024)
    with pytest.raises(ValidationError):SprintInput(total_score=50,target_score=60)


def test_private_upload_sprint_completion_training_and_replay(clients):
    """Upload/parse/confirm real sample, save/reload plan, keep completion, stage five jobs idempotently and enforce ownership on every route."""
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'考试速通端到端'}).json()
    base='/api/v1/courses/'+course['id']
    confirmed_upload(a,base,2024)
    result=a.post(base+'/sprint',json={'days':1,'daily_minutes':120})
    assert result.status_code==200,result.text
    report=result.json();payload=report['payload']
    assert payload['sample_count']==1 and payload['tasks'] and payload['examples']
    read=a.get(base+'/sprint')
    assert read.json()['stale'] is False
    assert "font-src 'self' data:" in read.headers['content-security-policy']
    assert "frame-ancestors 'none'" in read.headers['content-security-policy']
    assert a.post(base+'/sprint',json={'days':1,'daily_minutes':120}).json()['id']==report['id']
    task=payload['tasks'][0]
    changed=a.put(base+'/sprint/'+report['id']+'/tasks',json={'task_id':task['id'],'done':True})
    assert changed.status_code==200 and changed.json()['payload']['tasks'][0]['state']=='done'
    regenerated=a.post(base+'/sprint',json={'days':1,'daily_minutes':120}).json()
    assert regenerated['payload']['tasks'][0]['state']=='done'
    created=a.post(base+'/sprint/exam',json={'focus':'selected','count':5,'minutes':10})
    assert created.status_code==201,created.text
    frozen=created.json()
    assert frozen['items'] and all('reference_answer' not in item['content'] for item in frozen['items'])
    assert frozen['selection_meta']['actual_types']=={'choice':1}
    repeated=a.post(base+'/sprint/exam',json={'focus':'selected','count':5,'minutes':10}).json()
    assert repeated['id']==frozen['id'] and repeated['resumed'] is True
    listed=a.get(base+'/exams').json()
    assert len(listed)==1 and listed[0]['sprint_report_id']==report['id']
    assert a.post(base+'/sprint/exam',json={'focus':'s_level'}).status_code==409
    assert b.post(base+'/sprint/exam',json={}).status_code==404
    q=payload['examples'][0]['question_id']
    command={'question_id':q,'request_key':'stable-test-batch','count':5}
    first=a.post(base+'/sprint/train',json=command)
    assert first.status_code==202,first.text
    assert first.json()['job_ids']==a.post(base+'/sprint/train',json=command).json()['job_ids']
    with SessionLocal() as db:
        queued=list(db.scalars(select(Job).where(Job.id.in_(first.json()['job_ids']))))
        assert len(queued)==5 and {j.input['batch_slot'] for j in queued}=={1,2,3,4,5}
        assert queued[0].input['sprint_batch']=='stable-test-batch'
        # Simulate one failed slot while siblings remain queued: retry must not return a sibling job.
        failed=next(j for j in queued if j.input['batch_slot']==1)
        failed.state='failed';failed.error='试题质量未通过';failed_id=failed.id
        db.commit()
    retried=a.post(base+'/jobs/'+failed_id+'/retry',json={})
    assert retried.status_code==202 and retried.json()['job_id'] not in first.json()['job_ids']
    repeat=a.post(base+'/sprint/train',json=command)
    assert repeat.status_code==202 and len(repeat.json()['job_ids'])==5
    replay=a.post(base+'/sprint/backtest',json={'cutoff':2023,'holdout_year':2024}).json()
    assert replay['training_papers']==0 and replay['holdout_papers']==1 and replay['unstable']
    for path,body,method in [('/sprint',None,'get'),('/sprint',{},'post'),('/sprint/train',command,'post'),('/sprint/backtest',{'cutoff':2023,'holdout_year':2024},'post'),('/sprint/'+report['id']+'/tasks',{'task_id':task['id'],'done':True},'put')]:
        response=getattr(b,method)(base+path,**({'json':body} if body is not None else {}))
        assert response.status_code==404,(path,response.text)
    # Delete cancels paid jobs before cleanup; no real model request is necessary for ranking.
    assert a.delete(base).status_code==202
    drain()
    with SessionLocal() as db:
        assert not db.scalar(select(SprintReport).where(SprintReport.course_id==course['id']))
