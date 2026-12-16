"""Policy routes, usage, stale data, regression gates and failure observability."""
import json
import httpx
import pytest
from app.config import settings
from app.evaluation import rank_metrics,validate_dataset,metrics
from app.math_checks import verify
from app.schemas import AnswerBundle,Review
from app.quality import cost,model_for
from app import workflows
from test_api import clients,drain
from test_course_material_feedback import material


def state(stem='计算 3+4'):
    return dict(kind='answer',course_id='isolated',target_type='fill',difficulty='easy',answer_style={},
                question=dict(type='fill',stem=stem,difficulty='easy',knowledge=['算术'],source=dict(page=1,quote=stem)),
                evidence=[dict(id='ground',page=1,text=stem)])


def test_local_answer_and_missing_context(monkeypatch):
    monkeypatch.setattr(workflows,'structured',lambda *args:pytest.fail('no provider needed'))
    out=workflows.generation_graph.invoke(state())
    assert out['draft']['answer']=='7' and out['report']['validation']['status']=='verified'
    with pytest.raises(ValueError,match='证据不足'):
        workflows.generation_graph.invoke({**state(),'evidence':[]})


def test_failed_math_repairs_with_bounded_structured_feedback(monkeypatch):
    calls=[]
    def provider(course,purpose,instruction,data,schema):
        assert not ({'trace','rejected','lease_token','failure'} & data.keys())
        calls.append(purpose)
        if schema is Review:
            return Review(knowledge_match=True,clear_answer=True,supported=True,type_match=True,
                          difficulty_match=True,explanation='checked')
        if len(calls)==2:
            assert data['repair_feedback']['code']=='math' and '独立验算' in data['retry_feedback']
        return AnswerBundle(answer='8' if len(calls)==1 else '7',full='按算术规则相加得到结论',
            concise='相加',mnemonic='加法',structure=['相加'],evidence_ids=['ground'])
    monkeypatch.setattr(workflows,'structured',provider)
    out=workflows.generation_graph.invoke({**state(),'difficulty':'hard'})
    assert calls==['generation-v3','generation-v3','review-v2']
    assert out['report']['repairs']==1 and out['draft']['answer']=='7'
    calls.clear()
    monkeypatch.setattr(settings,'retry_call_budget',0)
    with pytest.raises(ValueError,match='独立验算失败'):
        workflows.generation_graph.invoke({**state(),'difficulty':'hard'})
    assert len(calls)==1


def test_derivative_live_badcase():
    q={'type':'choice','stem':'函数 $f(x)=x^3$ 的导数是？',
       'options':{'A':'$3x^2$','B':'$x^2$','C':'$3x^3$','D':'$3x$'}}
    assert [verify({**q,'reference_answer':label})['status'] for label in q['options']]==['verified','failed','failed','failed']
    assert verify({**q,'stem':'函数 f(x)=x^3 的导数在 x=2 处是多少？','reference_answer':'A'})['status']=='review_required'


def test_router_and_rates(monkeypatch):
    monkeypatch.setattr(settings,'simple_model','small')
    monkeypatch.setattr(settings,'complex_model','large')
    monkeypatch.setattr(settings,'review_model','critic')
    assert model_for('generation-v3',state())=='small'
    assert model_for('generation-v3',{**state(),'difficulty':'hard'})=='large'
    assert model_for('review-v2',{})=='critic'
    monkeypatch.setattr(settings,'model_rates',{'small':(1.,.1,2.)})
    assert cost({'prompt_tokens':100,'prompt_cache_hit_tokens':10,'completion_tokens':10},'small')==.000111
    assert cost({},'small') is None


def test_labels_and_metrics():
    assert rank_metrics(['d','d','c'],{'c':2},3)['mrr_at_k']==.5
    d={'sources':{'os':{}},'cases':[dict(id='1',course='os',split='dev',query='a',status='confirmed',relevance={'1':2})]}
    with pytest.raises(ValueError,match='review'):
        validate_dataset(d)
    d['cases'][0].update(status='pending')
    d['cases'].append({**d['cases'][0],'id':'2','split':'holdout'})
    with pytest.raises(ValueError,match='duplicate'):
        validate_dataset(d)
    m=metrics({'questions':[dict(id='a',stem='hello',document_id='doc',page=1)]},
              {'citations':[dict(question_id='a',document_id='doc',page=1,quote='invented')]},{'doc':{1:'hello'}})
    assert m['citation_coverage']==m['cross_document_citation_accuracy']==0


def test_api_worker_local_and_fenced_evidence(clients,monkeypatch):
    a,b=clients
    cid=a.post('/api/v1/courses',json={'name':'独立计算'}).json()['id']
    base='/api/v1/courses/'+cid
    material(a,base,'q.pdf',[dict(page=1,text='计算 3+4',method='manual')],
             {'questions':[state()['question']]},confirmed=True)
    monkeypatch.setattr(workflows,'structured',lambda *args:pytest.fail('unexpected provider call'))
    question=a.get(base+'/questions').json()[0]
    for mode in ('bm25','hybrid','dense'):
        data={'query':'计算 3+4','mode':mode,'explain':True}
        assert b.post(base+'/search',json=data).status_code==404
        response=a.post(base+'/search',json=data).json()
        assert response['sufficient'] and response['trace']['mode']==mode
    assert not a.post(base+'/search',json={'query':'xyzalien','mode':'bm25','explain':True}).json()['sufficient']
    job=a.post(base+'/generate',json=dict(question_id=question['id'],kind='answer')).json()
    drain()
    result=next(r for r in a.get(base+'/jobs').json() if r['id']==job['job_id'])
    assert result['state']=='succeeded' and result['result']['report']['route']=='sympy'
    summary=a.get(base+'/generation-metrics').json()
    assert summary['failure_rate']==0 and summary['estimated_cost_per_success']==0
    assert summary['stages']['math']['n']==1


def test_model_fallback_and_cache_version(clients,monkeypatch):
    from test_automatic_preparation import authorize
    from app.quality import STAGE
    from app.providers import structured
    a,_=clients
    authorize(a,monkeypatch)
    cid=a.post('/api/v1/courses',json={'name':'模型路由'}).json()['id']
    monkeypatch.setattr(settings,'simple_model','primary')
    monkeypatch.setattr(settings,'fallback_model','backup')
    calls=[]
    def post(self,url,**kwargs):
        model=kwargs['json']['model']
        calls.append(model)
        if len(calls)==1:
            return httpx.Response(503)
        output=AnswerBundle(answer='7',full='解答',concise='7',mnemonic='加',structure=['加'],evidence_ids=['ground'])
        return httpx.Response(200,json={'choices':[{'message':{'content':output.model_dump_json()}}],
                                       'usage':{'total_tokens':100}})
    token=STAGE.set(dict(job=None,phase='generate',calls=[]))
    try:
        with monkeypatch.context() as patch:
            patch.setattr(httpx.Client,'post',post)
            for version in ('v1','v1','v1','v2'):
                patch.setattr(settings,'model_cache_version',version)
                structured(cid,'generation-v3','test',state(),AnswerBundle)
        assert calls==['primary','backup','primary','primary']
        assert STAGE.get()['calls'][3]['cached']
    finally:
        STAGE.reset(token)
