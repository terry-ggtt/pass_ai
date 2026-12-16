"""Course-answer style, source-only repair, idempotent extraction, provisional priorities and safe deletion."""
from pathlib import Path
from sqlalchemy import select
from test_api import clients,drain
from app.db import SessionLocal
from app.models import Job
from app.schemas import Extraction,ExtractionDraft
from app.workflows import finalize_extraction


def test_trial_excluded_signal_is_not_ranked_as_positive_coverage():
    """An unconfirmed exclusion is visible as a pending-check exclusion rather than positive study priority or confirmed exam policy."""
    from app.analysis_preview import preview
    from app.schemas import Weights
    doc={'id':'synthetic','filename':'teacher-focus','sha256':'synthetic-hash','teacher':'','syllabus_version':'',
        'kind':'teacher_focus','confirmed':False,'trust':.8,'pages':[{'page':1,'text':'排除梯度'}],
        'extraction':{'signals':[{'knowledge':'梯度','level':'excluded','source':{'page':1,'quote':'排除梯度'}}]}}
    result=preview({},[doc],[{'id':'k','name':'梯度','aliases':[]}],Weights())['rows']['k']
    assert result['score']==0 and result['priority']=='资料注明排除 · 待核对'


def material(client,base,filename,pages,extraction,confirmed=False,source='calculus-2023.pdf'):
    """Upload source PDF with client into base, then apply supported page/extraction correction; return current document DTO."""
    response=client.post(base+'/documents',files={'file':(filename,Path('samples/calculus/'+source).read_bytes(),'application/pdf')})
    assert response.status_code==202,response.text
    drain()
    doc=next(d for d in client.get(base+'/documents').json() if d['id']==response.json()['document_id'])
    response=client.put(base+'/documents/'+doc['id'],json={**doc,'pages':pages,'extraction':extraction,
        'expected_revision':doc['revision'],'confirm':confirmed})
    assert response.status_code==200,response.text
    drain()
    return next(d for d in client.get(base+'/documents').json() if d['id']==doc['id'])


def test_completed_extraction_skips_bulk_and_deletion_revokes_active_work(clients,monkeypatch):
    """Repeated extraction skips current successes, explicit force works, and deletion cancels tasks and blocks old links/foreign access."""
    from app import extraction_tasks
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'提取幂等与删除'}).json()
    base='/api/v1/courses/'+course['id']
    doc=material(a,base,'paper.pdf',[{'page':1,'text':'原文测试','method':'manual'}],Extraction().model_dump())
    calls=[]
    def extract(course_id,document):
        """Return a source-bound valid paper draft for course_id/document, recording model-turn count without network."""
        calls.append(document)
        return Extraction(questions=[{'type':'short','stem':'原文测试','source':{'page':1,'quote':'原文测试'}}]).model_dump()
    monkeypatch.setattr(extraction_tasks,'extract',extract)
    a.post(base+'/documents/extract-all',json={})
    drain()
    assert len(calls)==1
    assert a.get(base+'/documents').json()[0]['extracted']
    assert a.post(base+'/documents/extract-all',json={}).json()['skipped_completed']==1
    assert a.post(base+'/documents/'+doc['id']+'/extract',json={}).json()['status']=='skipped_completed'
    assert len(calls)==1
    forced=a.post(base+'/documents/'+doc['id']+'/extract?force=true',json={}).json()['job_id']
    assert a.post(base+'/documents/'+doc['id']+'/extract?force=true',json={}).json()['job_id']==forced
    assert b.delete(base+'/documents/'+doc['id']).status_code==404
    assert a.delete(base+'/documents/'+doc['id']).status_code==200
    with SessionLocal() as db:
        assert db.get(Job,forced).state=='cancelled'
    assert a.get(base+'/documents/'+doc['id']+'/download').status_code==404
    assert a.get(base+'/documents').json()==[]
    assert a.get(base+'/questions').json()==[]


def test_zero_question_paper_fails_and_can_retry(clients,monkeypatch):
    """A paper extraction with zero questions must preserve diagnostics and fail visibly, while clients may retry; monkeypatch avoids all provider calls."""
    from app import extraction_tasks
    from app.models import Document
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'空题结果不能成功'}).json();base='/api/v1/courses/'+course['id']
    doc=material(a,base,'empty-paper.pdf',[{'page':1,'text':'电路题如图所示','method':'manual'}],Extraction().model_dump())
    with SessionLocal() as db:
        row=db.get(Document,doc['id']);row.kind='paper';db.commit()
    monkeypatch.setattr(extraction_tasks,'extraction_turn',lambda *args:{'questions':[],'warnings':['题图待补全'],'unresolved':[]})
    response=a.post(base+'/documents/'+doc['id']+'/extract?force=true',json={});assert response.status_code==202,response.text
    identifier=response.json()['job_id'];drain()
    with SessionLocal() as db:
        job=db.get(Job,identifier);assert job.state=='failed' and '未能提取可用试题' in job.error
        assert db.get(Document,doc['id']).extraction['warnings']==['题图待补全']
    saved=a.get(base+'/documents').json()[0]
    assert not saved['extracted'] and saved['processing']['state']=='failed'
    assert a.post(base+'/documents/'+doc['id']+'/extract',json={}).json()['status']=='queued'
    assert b.post(base+'/documents/'+doc['id']+'/extract',json={}).status_code==404
    a.delete(base+'/documents/'+doc['id']);drain()


def test_answer_only_fragments_style_is_course_local_and_guides_generation(clients,monkeypatch):
    """Answer-only material supplies traceable exemplars to the real answer graph; a different private course or user cannot supply the style."""
    from app import workflows
    from app.schemas import AnswerBundle,Review
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'高等数学风格'}).json()
    base='/api/v1/courses/'+course['id']
    pages=[{'page':1,'text':'计算一加一。解：先列式，再计算，最后写出结论。答案：二。','method':'manual'}]
    question={'type':'short','stem':'计算一加一','score':1,'knowledge':['加法'],
        'source':{'page':1,'quote':'计算一加一'},'reference_answer':'二','answer_source':{'page':1,'quote':'答案：二'}}
    fragment={'label':'第一题','text':'解：先列式，再计算，最后写出结论。','knowledge':['加法'],
        'source':{'page':1,'quote':'解：先列式，再计算，最后写出结论。'}}
    material(a,base,'试卷和解答.pdf',pages,{'questions':[question],'answer_fragments':[fragment]},True)
    q=a.get(base+'/questions').json()[0]
    style=a.get(base+'/answer-style').json()
    assert style['status']=='available' and style['scope']=='current_course'
    assert style['examples'][0]['source']['page']==1
    assert b.get(base+'/answer-style').status_code==404
    other=a.post('/api/v1/courses',json={'name':'其他课程'}).json()
    assert a.get('/api/v1/courses/'+other['id']+'/answer-style').json()['status']=='insufficient'
    captured=[]
    def structured(course_id,purpose,instruction,data,schema):
        """Provide deterministic node outputs for the actual generation/review graph while inspecting private style/evidence input."""
        captured.append(data)
        assert data['answer_style']['examples']
        if schema is AnswerBundle:
            assert '解题顺序' in instruction
            return AnswerBundle(full='解：一加一等于二。',concise='二',mnemonic='一一得二',structure=['列式','计算','结论'],
                rubric=[{'point':'计算正确','score':1}],evidence_ids=[data['evidence'][0]['id']])
        return Review(knowledge_match=True,clear_answer=True,supported=True,type_match=True,difficulty_match=True,explanation='合成流程验收')
    monkeypatch.setattr(workflows,'structured',structured)
    result=a.post(base+'/generate',json={'kind':'answer','question_id':q['id'],'type':'short','difficulty':'medium'})
    assert result.status_code==202,result.text
    drain()
    saved=a.get(base+'/questions').json()[0]['content']
    assert saved['answer_bundle']['full'].startswith('解：')
    assert saved['answer_provenance']['answer_style']['examples'][0]['document_id']
    assert len(captured)==2
    draft=ExtractionDraft.model_validate({'answer_fragments':[fragment]})
    answer_only=finalize_extraction(draft,pages)
    assert answer_only['questions']==[] and len(answer_only['answer_fragments'])==1


def test_material_estimate_works_without_confirmed_complete_year_and_is_deduplicated(clients):
    """Available draft materials get numeric trial evidence while confirmed historical scores stay absent; duplicate uploads and deleted sources do not increase coverage."""
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'资料试算'}).json()
    base='/api/v1/courses/'+course['id']
    pages=[{'page':1,'text':'说明梯度。','method':'manual'}]
    question={'type':'short','stem':'说明梯度','knowledge':['梯度'],'score':5,'source':{'page':1,'quote':'说明梯度'}}
    one=material(a,base,'draft.pdf',pages,{'questions':[question]})
    material(a,base,'duplicate.pdf',pages,{'questions':[question]})
    result=a.post(base+'/analysis',json={}).json()['payload']
    assert result['sample_count']==0 and result['available_source_count']==1
    row=next(r for r in result['rows'] if r['name']=='梯度')
    assert row['score'] is None and row['estimate']['score']>0
    assert row['estimate']['evidence'][0]['fact']=='unconfirmed_material'
    assert b.get(base+'/analysis').status_code==404
    material(a,base,'课件.pdf',[{'page':1,'text':'课件中提及梯度及方向导数。','method':'manual'}],Extraction().model_dump(),source='calculus-2024.pdf')
    with_raw=a.post(base+'/analysis',json={}).json()['payload']
    assert with_raw['available_source_count']==2
    assert any(e['fact']=='raw_text_mention' for e in with_raw['rows'][0]['estimate']['evidence'])
    for doc in a.get(base+'/documents').json():
        a.delete(base+'/documents/'+doc['id'])
    fresh=a.get(base+'/analysis').json()
    assert fresh['stale'] and fresh['payload']['available_source_count']==0
    assert not fresh['payload']['rows'][0]['estimate']['evidence']


def test_automatic_repair_uses_original_options_and_rejects_invention(clients,monkeypatch):
    """A real extraction turn automatically recovers a split question, retains invented-option proposals as unresolved and records source traces."""
    from app import extraction_tasks,question_repair
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'相邻页补全'}).json()
    base='/api/v1/courses/'+course['id']
    pages=[{'page':1,'text':'第一题：选择颜色。\nA. 红色\n第二题：选择大小。\nA. 大','method':'manual'},
        {'page':2,'text':'第一题续：B. 蓝色\n第二题续：B. 小','method':'manual'}]
    candidates=[{'type':'choice','stem':'第一题：选择颜色','source':{'page':1,'quote':'第一题：选择颜色'},'options':{'A':'红色'}},
        {'type':'choice','stem':'第二题：选择大小','source':{'page':1,'quote':'第二题：选择大小'},'options':{'A':'大'}}]
    output=finalize_extraction(ExtractionDraft.model_validate({'questions':candidates}),pages)
    doc=material(a,base,'paper.pdf',pages,Extraction().model_dump())
    def extract(course_id,document):
        """Return intentionally split candidates for automatic source recovery without external calls."""
        return output
    calls=[]
    def structured(course_id,purpose,instruction,data,schema):
        """Propose one source-supported completion and one invented option to test deterministic rejection."""
        calls.append(data)
        return schema.model_validate({'repairs':[{'candidate_index':0,'question':{**candidates[0],'options':{'A':'红色','B':'蓝色'}}},
            {'candidate_index':1,'question':{**candidates[1],'options':{'A':'大','B':'凭空选项'}}}]})
    monkeypatch.setattr(extraction_tasks,'extract',extract)
    monkeypatch.setattr(question_repair,'structured',structured)
    a.post(base+'/documents/'+doc['id']+'/extract',json={})
    drain()
    result=a.get(base+'/documents').json()[0]
    assert len(result['extraction']['questions'])==1
    assert len(result['extraction']['unresolved'])==0
    assert result['extraction']['repair_summary']['discarded']==1
    assert result['extraction']['questions'][0]['options']['B']=='蓝色'
    assert result['extraction']['repairs'][0]['method']=='adjacent_original_pages'
    assert not result['confirmed'] and len(calls)==1
    assert a.post(base+'/documents/extract-all',json={}).json()['skipped_completed']==1
    assert b.post(base+'/documents/'+doc['id']+'/repair',json={}).status_code==404
    repair=a.post(base+'/documents/'+doc['id']+'/repair',json={})
    assert repair.status_code==202
    assert a.post(base+'/documents/'+doc['id']+'/repair',json={}).json()['job_id']==repair.json()['job_id']
    a.delete(base+'/documents/'+doc['id'])
    drain()
    assert a.get(base+'/documents').json()==[]
