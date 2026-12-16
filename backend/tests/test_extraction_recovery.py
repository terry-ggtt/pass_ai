"""Real-DB queue, cache and checkpoint regressions; deterministic HTTP transport avoids paid calls."""
import json
from pathlib import Path
from collections import Counter
import httpx
import pytest
from sqlalchemy import select
from test_api import clients,drain
from app.config import settings
from app.db import SessionLocal
from app.models import Job,Document,ModelCall,Course
from app.providers import structured,ModelOutputError
from app.schemas import Extraction
from app.extraction_tasks import segments,merge_outputs
from app.jobs import run_once,claim


def test_invalid_candidates_are_discarded_before_confirmation(clients):
    """A broken choice or unsupported quote cannot block valid extraction or enter the trusted bank; invalid candidates are automatically dropped before confirmation."""
    from app.schemas import ExtractionDraft
    from app.workflows import finalize_extraction
    a,b=clients
    pages=[{'page':1,'text':'原文题干，选项甲和乙。','method':'manual'}]
    valid={'type':'choice','stem':'原文题干','source':{'page':1,'quote':'原文题干'},'options':{'A':'甲','B':'乙'}}
    broken={**valid,'stem':'缺少选项的候选','options':{}}
    unsupported={**valid,'stem':'引用错误候选','source':{'page':1,'quote':'不存在的来源'}}
    result=finalize_extraction(ExtractionDraft.model_validate({'questions':[valid,broken,unsupported]}),pages)
    assert len(result['questions'])==1 and len(result['unresolved'])==2
    assert result['unresolved'][0]['candidate']['stem']==broken['stem']
    course=a.post('/api/v1/courses',json={'name':'候选题校验'}).json()
    base='/api/v1/courses/'+course['id']
    a.post(base+'/documents',files={'file':('paper.pdf',Path('samples/calculus/calculus-2023.pdf').read_bytes(),'application/pdf')})
    drain()
    doc=a.get(base+'/documents').json()[0]
    command={**doc,'pages':pages,'extraction':result,'expected_revision':doc['revision'],'confirm':True}
    assert a.put(base+'/documents/'+doc['id'],json=command).status_code==200
    saved=a.get(base+'/documents').json()[0]
    assert saved['revision']==doc['revision']+1 and saved['confirmed']
    assert not saved['extraction']['unresolved'] and saved['extraction']['repair_summary']['discarded']==2
    assert len(saved['extraction']['questions'])==1



def test_whitespace_quotes_preserve_exact_original_and_reject_changed_words():
    """Restore only whitespace differences in source quotes, while changed text and incorrect pages remain invalid."""
    from app.workflows import check_extraction
    pages=[{'page':1,'text':'数据库\n系统的 三级模式结构'}]
    result=Extraction.model_validate({'questions':[{'type':'short','stem':'解释三级模式',
        'source':{'page':1,'quote':'数据库系统的三级模式结构'}}]})
    check_extraction(result,pages)
    assert result.questions[0].source.quote==pages[0]['text']
    result.questions[0].source.quote='数据库系统的四级模式结构'
    with pytest.raises(ValueError,match='来源'):
        check_extraction(result,pages)


def test_adaptive_failure_is_bounded_and_manual_retry_resumes(clients,monkeypatch):
    """Persist successful units while model output failures get at most two small-unit attempts; explicit retry resumes without resending successes."""
    from app import extraction_tasks
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'限次恢复'}).json()
    base='/api/v1/courses/'+course['id']
    a.post(base+'/documents',files={'file':('paper.pdf',Path('samples/calculus/calculus-2023.pdf').read_bytes(),'application/pdf')})
    drain()
    doc=a.get(base+'/documents').json()[0]
    pages=[{'page':i,'text':f'{i}、简答题。\n'+('资料原文。'*170),'method':'manual'} for i in (1,2)]
    a.put(base+'/documents/'+doc['id'],json={**doc,'pages':pages,'confirm':False,'expected_revision':doc['revision']})
    monkeypatch.setattr(settings,'extract_chunk_chars',1100)
    calls=[]
    failing=[True]
    def extract(course_id,document):
        """Simulate output limit for page two only until explicit retry; record each segment call for boundedness assertions."""
        page=document['pages'][0]['page']
        calls.append(page)
        if page==2 and failing[0]:
            raise ModelOutputError('模型输出达到上限')
        return Extraction(questions=[{'type':'short','stem':'说明给定资料','source':{'page':document['pages'][0]['page'],'quote':document['pages'][0]['text'][:20]}}]).model_dump()
    monkeypatch.setattr(extraction_tasks,'extract',extract)
    a.post(base+'/documents/'+doc['id']+'/extract',json={})
    drain()
    failed=a.get(base+'/documents').json()[0]['processing']
    assert failed['state']=='failed' and failed['progress']['completed']==1
    assert calls==[1,2,2]
    failing[0]=False
    a.post(base+'/jobs/'+failed['job_id']+'/retry',json={})
    drain()
    assert calls==[1,2,2,2]
    assert a.get(base+'/documents').json()[0]['processing']['state']=='succeeded'


def test_structured_cache_rejects_bad_outputs_and_accounts_usage(clients,monkeypatch):
    """Bad/truncated and legacy cached output never become successes; valid result is reused and all attempts remain budgeted."""
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'缓存恢复'}).json()
    assert a.put('/api/v1/account/profile',json={'ai_consent':True}).status_code==200
    monkeypatch.setattr(settings,'ai_consent',True)
    monkeypatch.setattr(settings,'api_key','synthetic-test-only')
    monkeypatch.setattr(settings,'llm_base','https://api.deepseek.com')
    monkeypatch.setattr(settings,'llm_model','deepseek-flash')
    calls=[]
    original=httpx.Client
    def handle(request):
        """Record synthetic request and return capped, malformed, then valid completion bodies without network access."""
        calls.append(json.loads(request.content))
        finish='length' if len(calls)==1 else 'stop'
        text='' if len(calls)==1 else '{' if len(calls)==2 else '{"year":2024}'
        return httpx.Response(200,json={'choices':[{'finish_reason':finish,'message':{'content':text}}],
            'usage':{'completion_tokens':10000 if finish=='length' else 10}})
    def client(**kwargs):
        """Return a bounded real HTTP client routed exclusively through the synthetic transport; kwargs preserve caller timeout."""
        return original(transport=httpx.MockTransport(handle),**kwargs)
    monkeypatch.setattr('app.providers.httpx.Client',client)
    arguments=(course['id'],'extract-cache-regression','extract',{'pages':[]},Extraction)
    with pytest.raises(ModelOutputError,match='上限'):
        structured(*arguments)
    with pytest.raises(ModelOutputError,match='格式'):
        structured(*arguments)
    assert structured(*arguments).year==2024
    assert structured(*arguments).year==2024 and len(calls)==3
    assert all(c['thinking']=={'type':'disabled'} for c in calls)
    with SessionLocal() as db:
        rows=list(db.scalars(select(ModelCall).where(ModelCall.course_id==course['id'])))
        assert len(rows)==3 and sum(bool(c.output) for c in rows)==1
        assert all(c.usage for c in rows)
        valid=next(c for c in rows if c.output)
        valid.output={'choices':[{'finish_reason':'length','message':{'content':''}}]}
        db.commit()
    assert structured(*arguments).year==2024 and len(calls)==4
    monkeypatch.setattr(settings,'daily_user_model_calls',4)
    with pytest.raises(ValueError,match='账号今日 AI 额度不足'):
        structured(course['id'],'extract-new-input','extract',{'different':True},Extraction)
    assert len(calls)==4


def test_segments_keep_text_pages_and_merge_deduplicates():
    """Preserve source coverage and cross-page context within bounded segments; remove overlap duplicates without collapsing different source pages."""
    pages=[{'page':1,'text':('第一题：说明事务。\n'*500)},{'page':2,'text':'第二题：说明索引。'}]
    units=segments(pages,1000)
    assert len(units)>2
    for page in pages:
        pieces=[p['text'] for unit in units for p in unit['pages'] if p['page']==page['page']]
        assert all(line in ''.join(pieces) for line in page['text'].splitlines())
    assert len(units[-1]['pages'])==2
    q={'type':'short','stem':'说明事务。','source':{'page':1,'quote':'第一题：说明事务。'}}
    out={'questions':[q],'warnings':[]}
    result=merge_outputs([out,out],pages)
    assert len(result['questions'])==1 and result['warnings']


def test_real_upload_checkpoint_retry_and_stale_revision(clients,monkeypatch):
    """Real PDF upload -> parse -> incremental extraction -> failure -> API retry -> resume; prevent stale tasks and hidden checkpoint leakage."""
    from app import extraction_tasks
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'分段恢复验收'}).json()
    base='/api/v1/courses/'+course['id']
    response=a.post(base+'/documents',files={'file':('paper.pdf',Path('samples/calculus/calculus-2023.pdf').read_bytes(),'application/pdf')})
    assert response.status_code==202
    drain()
    doc=a.get(base+'/documents').json()[0]
    monkeypatch.setattr(settings,'extract_chunk_chars',1000)
    # Keep real parser pages but make a multi-segment source through the supported correction API.
    pages=[{'page':1,'text':'说明事务。\n'+'测试资料内容。\n'*800,'method':'manual'}]
    assert a.put(base+'/documents/'+doc['id'],json={**doc,'pages':pages,'confirm':False,'expected_revision':doc['revision']}).status_code==200
    calls=Counter()
    fail=[True]
    def extract(course_id,document):
        """Return source-valid synthetic extraction; interrupt once after a saved segment to prove real checkpoint recovery."""
        text=document['pages'][-1]['text']
        calls[text]+=1
        if len(calls)>1 and fail[0]:
            fail[0]=False
            raise ValueError('合成临时故障，测试断点恢复')
        return Extraction(questions=[{'type':'short','stem':'说明给定资料','source':{'page':document['pages'][0]['page'],'quote':document['pages'][0]['text'][:20]}}]).model_dump()
    monkeypatch.setattr(extraction_tasks,'extract',extract)
    first=a.post(base+'/documents/'+doc['id']+'/extract',json={}).json()['job_id']
    assert run_once() and run_once()
    failed=a.get(base+'/documents').json()[0]['processing']
    assert failed['state']=='failed' and failed['progress']['completed']==1
    assert b.post(base+'/jobs/'+first+'/retry',json={}).status_code==404
    assert all('extraction' not in j['result'] for j in a.get(base+'/jobs').json())
    retry=a.post(base+'/jobs/'+first+'/retry',json={})
    assert retry.status_code==202
    drain()
    assert a.get(base+'/documents').json()[0]['processing']['state']=='succeeded'
    assert next(iter(calls.values()))==1  # Completed segment was not sent again.
    doc=a.get(base+'/documents').json()[0]
    a.post(base+'/documents/'+doc['id']+'/extract?force=true',json={})
    assert run_once()
    assert a.put(base+'/documents/'+doc['id'],json={**doc,'expected_revision':doc['revision'],'confirm':False}).status_code==200
    drain()
    assert a.get(base+'/documents').json()[0]['revision']==doc['revision']+1
    assert a.get(base+'/documents').json()[0]['processing'] is None


def test_queue_admission_and_owner_fairness(clients,monkeypatch):
    """Limit pending uploads across one owner's courses, fairly admit another owner and cap simultaneous claims without deleting files."""
    a,b=clients
    courses=[a.post('/api/v1/courses',json={'name':f'批量{i}'}).json() for i in range(2)]
    other=b.post('/api/v1/courses',json={'name':'另一个学生'}).json()
    monkeypatch.setattr(settings,'max_pending_jobs_per_user',2)
    data=Path('samples/calculus/calculus-2023.pdf').read_bytes()
    for _ in range(2):
        assert a.post('/api/v1/courses/'+courses[0]['id']+'/documents',files={'file':('a.pdf',data,'application/pdf')}).status_code==202
    assert a.post('/api/v1/courses/'+courses[1]['id']+'/documents',files={'file':('b.pdf',data,'application/pdf')}).status_code==429
    assert a.get('/api/v1/courses/'+courses[1]['id']+'/documents').json()==[]
    assert b.post('/api/v1/courses/'+other['id']+'/documents',files={'file':('c.pdf',data,'application/pdf')}).status_code==202
    first=claim()
    second=claim()
    assert first and second and claim() is None
    with SessionLocal() as db:
        owners={db.get(Course,db.get(Job,item[0]).course_id).owner_id for item in (first,second)}
        assert len(owners)==2
    from app.jobs import process
    process(*first)
    process(*second)
    drain()
