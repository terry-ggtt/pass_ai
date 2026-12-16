"""Cost/privacy regression: no paid test calls, source-only recovery and observed-question chronological replay."""
from copy import deepcopy
from uuid import uuid4
import pytest
import httpx
from sqlalchemy import select,func
from app.config import settings
from app.db import SessionLocal
from app.models import ModelCall,Job,Course
from app.providers import request_model
from app.answer_allocation import normalize
from app.recovery_policy import finalize
from app.workflows import model_context
from app.sprint import backtest,SprintInput
from test_api import clients,drain
from test_core import question
from test_course_material_feedback import material
from test_automatic_preparation import authorize


def test_ai_point_allocation_does_not_reject_valid_math_or_invent_unknown_marks():
    """Known totals use exact deterministic reference allocation; children with unknown scores remain unscored and source metadata is unchanged."""
    original={**question(),'score':19,'children':[{**question(),'score':None},{**question(),'score':7}]}
    before=deepcopy(original)
    draft={'full':'策略','structure':['公式','计算','结论'],'rubric':[{'point':'公式','score':2},{'point':'计算','score':1}],
        'parts':[{'path':[0],'full':'第一问完整推导','answer':'结果1','rubric':[{'point':'步骤','score':10}]},
                 {'path':[1],'full':'第二问完整推导','answer':'结果2','rubric':[{'point':'结论','score':1}]}]}
    normalized=normalize(draft,original,'answer')
    assert sum(p['score'] for p in normalized['rubric'])==19 and original==before
    assert normalized['parts'][0]['rubric']==[] and sum(p['score'] for p in normalized['parts'][1]['rubric'])==7
    assert '第一问完整推导' in normalized['full'] and '第二问完整推导' in normalized['full']


def test_semantic_request_cache_excludes_job_ids_and_bounds_context():
    """A new job ID cannot defeat content caching; only requested semantic retry identifiers change the payload."""
    state={'course_id':'private','attempt_key':'job1','lease_token':'secret-runtime','question':question(),'kind':'answer',
        'evidence':[{'id':str(i),'text':'证据'*2000,'page':i+1} for i in range(8)],'answer_style':{'examples':[{'text':'样例'*1000}]*6}}
    first=model_context(state)
    second=model_context({**state,'attempt_key':'job2','lease_token':'other'})
    assert first==second and 'attempt_key' not in first and 'course_id' not in first
    assert sum(len(e['text']) for e in first['evidence'])<=6000 and len(first['evidence'])<=3
    assert len(first['answer_style']['examples'])==1 and len(first['answer_style']['examples'][0]['text'])<=600


def test_402_breaks_followup_calls_and_usage_is_owner_only(clients,monkeypatch):
    """One rejected provider call opens the scoped circuit, blocks a second network request and reveals actionable aggregates only to its owner."""
    a,b=clients
    authorize(a,monkeypatch)
    monkeypatch.setattr(settings,'api_key',uuid4().hex)
    course=a.post('/api/v1/courses',json={'name':'预算熔断'}).json()
    sent=[]
    def post(self,url,**kwargs):
        """Record a synthetic provider request and reject it with 402; no network connection occurs."""
        sent.append(url)
        return httpx.Response(402)
    body={'model':'synthetic','messages':[{'role':'user','content':'自编内容'}],'max_tokens':100}
    with monkeypatch.context() as patch:
        patch.setattr(httpx.Client,'post',post)
        with pytest.raises(ValueError,match='余额不足'):request_model(course['id'],'test-budget',body)
        with pytest.raises(ValueError,match='余额不足'):request_model(course['id'],'test-budget',{**body,'temperature':.2})
    assert len(sent)==1
    base='/api/v1/courses/'+course['id']
    result=a.get(base+'/ai-usage').json()
    assert result['provider_blocked'] and not result['can_request'] and result['course']['tokens']==0
    assert b.get(base+'/ai-usage').status_code==404
    assert a.post('/api/v1/ops/model-circuit/reset',json={}).status_code==403


def test_token_reservation_blocks_before_network(clients,monkeypatch):
    """Reserve input plus maximum output before paying, rather than counting only completed calls."""
    a,b=clients
    authorize(a,monkeypatch)
    monkeypatch.setattr(settings,'api_key',uuid4().hex)
    monkeypatch.setattr(settings,'daily_token_budget',1000)
    course=a.post('/api/v1/courses',json={'name':'token预算'}).json()
    with pytest.raises(ValueError,match='额度不足'):
        request_model(course['id'],'test-budget',{'model':'synthetic','messages':[],'max_tokens':2000})
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(ModelCall).where(ModelCall.course_id==course['id']))==0


def test_temporarily_disabled_limits_preserve_usage_and_balance_circuit(clients,monkeypatch):
    """Disable both course/account call and token gates without erasing records; provider balance failures still block admission, no network is used."""
    from app.ai_budget import check_admission,provider_scope
    a,b=clients
    monkeypatch.setattr(settings,'api_key',uuid4().hex)
    course=a.post('/api/v1/courses',json={'name':'临时取消额度'}).json()
    monkeypatch.setattr(settings,'daily_model_calls',1)
    monkeypatch.setattr(settings,'daily_token_budget',1000)
    with SessionLocal() as db:
        db.add(ModelCall(course_id=course['id'],cache_key=uuid4().hex,purpose='limit-test',model='fixture',usage={'total_tokens':2000}))
        db.commit()
        owner=db.get(Course,course['id'])
        with pytest.raises(ValueError,match='额度不足'):check_admission(db,owner,10000000)
        monkeypatch.setattr(settings,'ai_budget_enabled',False)
        status=check_admission(db,owner,10000000)
        assert status['can_request'] and not status['budget_enabled'] and status['course']['tokens']==2000
        scope=provider_scope(settings.llm_base,settings.api_key,'chat/completions')
        db.add(ModelCall(course_id=course['id'],cache_key=uuid4().hex,purpose='balance-test',model='fixture',usage={'http_status':402,'provider_scope':scope}))
        db.commit()
        with pytest.raises(ValueError,match='余额不足'):check_admission(db,owner)
    assert b.get('/api/v1/courses/'+course['id']+'/ai-usage').status_code==404


def test_local_recovery_promotes_complete_text_and_drops_missing_options():
    """A literal complete candidate need not be sent to another model; malformed choices leave only a discard count and the original file remains outside this function."""
    valid={**question(),'stem':'说明导数的完整定义以及它的几何意义'}
    broken={**valid,'type':'choice','stem':'选择一个正确的答案但原始文件没有提供选项','options':{}}
    output={'questions':[],'unresolved':[{'page':1,'candidate':valid},{'page':1,'candidate':broken}],'warnings':[]}
    result=finalize(output,[{'page':1,'text':valid['stem']+' 导数 切线斜率'}])
    assert len(result['questions'])==1 and not result['unresolved']
    assert result['repair_summary']['local_accepted']==1 and result['repair_summary']['discarded']==1


def test_partial_papers_have_observed_backtest_without_fake_score_coverage():
    """Academic-period end dating admits known partial questions, excludes enrolment-only names and keeps future papers out of training."""
    sources=[]
    for first in (2021,2022,2023,2024):
        sources.append({'id':str(first),'filename':f'{first}-{first+1}.pdf','sha256':str(first),'revision':1,'kind':'paper','confirmed':True,
            'complete':False,'year':None,'teacher':'','syllabus_version':'','trust':.8,'total_score':10,'state':'ready',
            'pages':[{'page':1,'text':f'{first}~{first+1}学年 第一学期试卷 导数 切线斜率'}],'extraction':{'questions':[question()]}})
    unknown={**sources[0],'id':'unknown','filename':'2019级试卷.pdf','year':None,'pages':[{'page':1,'text':'导数 切线斜率'}]}
    result=backtest([*sources,unknown],[{'id':'k','name':'导数'}],[],{},SprintInput(),2023,2024)
    assert result['training_papers']==2 and result['holdout_papers']==1
    assert result['question_coverage']==1 and result['score_weighted_coverage'] is None
    assert all(m['id'] not in ('2023','2024','unknown') for m in result['training_manifest'])
    assert next(a for a in result['source_audit'] if a['document_id']=='unknown')['eligible'] is False


def test_default_preparation_does_not_generate_all_missing_answers(clients,monkeypatch):
    """Source publication/matching still works when default on-demand answer policy stages zero paid solution jobs."""
    a,b=clients
    authorize(a,monkeypatch)
    monkeypatch.setattr(settings,'auto_generate_answers',False)
    course=a.post('/api/v1/courses',json={'name':'默认按需解答'}).json()
    base='/api/v1/courses/'+course['id']
    q={**question(),'reference_answer':'','answer_source':None,'rubric':[]}
    material(a,base,'paper.pdf',[{'page':1,'text':'导数 切线斜率','method':'manual'}],{'questions':[q]})
    a.post(base+'/prepare',json={})
    drain()
    with SessionLocal() as db:
        assert not db.scalar(select(Job).where(Job.course_id==course['id'],Job.kind=='generate'))
