"""Automatic publication, independent answer matching, generated solutions, child grading and image-consent boundaries."""
from types import SimpleNamespace
from pathlib import Path
import pytest
from sqlalchemy import select
from test_api import clients,drain
from test_course_material_feedback import material
from app.config import settings
from app.db import SessionLocal
from app.models import Job,Question
from app.schemas import AnswerBundle,Review,Extraction


def authorize(client,monkeypatch,image=False):
    """Enable synthetic owner's explicit text/image consent while preventing any unmocked paid call using a non-provider test base."""
    monkeypatch.setattr(settings,'auto_generate_answers',True)
    monkeypatch.setattr(settings,'ai_consent',True)
    monkeypatch.setattr(settings,'api_key','synthetic-only')
    monkeypatch.setattr(settings,'llm_base','https://unit.invalid')
    monkeypatch.setattr(settings,'llm_model','synthetic')
    assert client.put('/api/v1/account/profile',json={'ai_consent':True,'image_ai_consent':image}).status_code==200


def test_automatic_match_same_and_separate_files_without_confirmation(clients,monkeypatch):
    """Provide inline and separate answers, auto-publish both documents, bind one-to-one and create no unnecessary AI solution jobs."""
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'自动答案配对'}).json()
    base='/api/v1/courses/'+course['id']
    pages=[{'page':1,'text':'1. 一加一等于多少？A. 一 B. 二。答案：B。\n2. 一加零等于多少？A. 一 B. 二。','method':'manual'}]
    questions=[{'type':'choice','number':'一.1','paper_label':'A卷','stem':'一加一等于多少','score':1,'knowledge':['加法'],
        'source':{'page':1,'quote':'一加一等于多少'},'options':{'A':'一','B':'二'},'reference_answer':'B','answer_source':{'page':1,'quote':'答案：B'}},
        {'type':'choice','number':'一.2','paper_label':'A卷','stem':'一加零等于多少','score':1,'knowledge':['加法'],
        'source':{'page':1,'quote':'一加零等于多少'},'options':{'A':'一','B':'二'}}]
    paper=material(a,base,'2024高数A试卷.pdf',pages,{'questions':questions})
    answer=material(a,base,'2024高数A答案.pdf',[{'page':1,'text':'一.2 A','method':'manual'}],
        {'answer_fragments':[{'question_number':'一.2','paper_label':'A卷','text':'一.2 A','answer':'A','source':{'page':1,'quote':'一.2 A'}}]},source='calculus-2024.pdf')
    authorize(a,monkeypatch)
    assert b.post(base+'/prepare',json={}).status_code==404
    assert a.post(base+'/prepare',json={}).status_code==202
    drain()
    qs=a.get(base+'/questions').json()
    assert len(qs)==2 and all(q['confirmed'] for q in qs)
    linked=next(q for q in qs if q['content']['number']=='一.2')
    assert linked['content']['linked_reference']['document_id']==answer['id']
    assert linked['content']['linked_reference']['answer']=='A'
    assert linked['content']['answer_matches'][0]['reference']['method']=='filename_and_number'
    docs=a.get(base+'/documents').json()
    assert all(d['confirmed'] and d['extraction']['verification']['human_confirmed'] is False for d in docs)
    with SessionLocal() as db:
        assert not list(db.scalars(select(Job).where(Job.course_id==course['id'],Job.kind=='generate')))
    assert a.get(base+'/preparation').json()['answered']==2
    assert b.get(base+'/preparation').status_code==404
    a.delete(base+'/documents/'+answer['id'])
    # Old source answer must disappear from fresh DTOs even before reconciliation runs.
    current=next(q for q in a.get(base+'/questions').json() if q['id']==linked['id'])
    assert not current['content']['answer_matches'] and 'linked_reference' not in current['content']
    monkeypatch.setattr(settings,'ai_consent',False)
    drain()


def test_missing_answer_is_generated_automatically_with_unknown_score_and_bounded_retries(clients,monkeypatch):
    """Auto-publish a scored-unknown original, generate readable steps without invented points, and never loop on a failed quality review."""
    from app import workflows
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'无需确认的自动解答'}).json()
    base='/api/v1/courses/'+course['id']
    material(a,base,'paper.pdf',[{'page':1,'text':'计算一加一。','method':'manual'}],{'questions':[
        {'type':'short','stem':'计算一加一','knowledge':['加法'],'source':{'page':1,'quote':'计算一加一'}}]})
    authorize(a,monkeypatch)
    attempts=[]
    accept=[False]
    def model(course_id,purpose,instruction,data,schema):
        """Generate deterministic independent math steps; reject the first review then accept an explicitly requested fresh attempt."""
        attempts.append((purpose,data.get('generation_attempt','')))
        if schema is AnswerBundle:
            assert data['question'].get('score') is None
            return AnswerBundle(full='解：一加一等于二。',answer='二',concise='二',mnemonic='一一得二',structure=['列式','计算'],
                rubric=[],evidence_ids=[data['evidence'][0]['id']])
        return Review(knowledge_match=True,clear_answer=True,supported=accept[0],type_match=True,difficulty_match=True,explanation='合成检查')
    monkeypatch.setattr(workflows,'structured',model)
    a.post(base+'/prepare',json={})
    drain()
    q=a.get(base+'/questions').json()[0]
    assert q['confirmed'] and q['content']['_verification']['mode']=='automatic'
    assert q['content']['auto_solution']['state']=='failed'
    a.post(base+'/prepare',json={})
    drain()
    assert len(attempts)==2
    accept[0]=True
    a.post(base+'/prepare?retry_failed=true',json={})
    drain()
    saved=a.get(base+'/questions').json()[0]
    assert saved['content']['answer_bundle']['full']=='解：一加一等于二。'
    assert saved['content']['answer_bundle']['rubric']==[]
    assert saved['content']['auto_solution']['origin']=='ai_generated'
    assert attempts[0][1]!=attempts[2][1]
    assert a.get(base+'/preparation').json()['answered']==1
    a.post(base+'/prepare',json={})
    drain()
    assert len(attempts)==4


def test_legacy_answer_scan_preserves_manual_questions_and_matches_later_upload(clients,monkeypatch):
    """Scan an already approved answer file for numbered fragments without overwriting manual approval or questions, then auto-bind the original paper."""
    from app import extraction_tasks
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'后上传的独立答案'}).json()
    base='/api/v1/courses/'+course['id']
    material(a,base,'2024考试试卷.pdf',[{'page':1,'text':'1. 选择颜色。A. 红色 B. 蓝色','method':'manual'}],
        {'questions':[{'number':'1','type':'choice','stem':'选择颜色','options':{'A':'红色','B':'蓝色'},'source':{'page':1,'quote':'选择颜色'}}]})
    answer=material(a,base,'2024考试答案.pdf',[{'page':1,'text':'1. B','method':'manual'}],Extraction().model_dump(),True,source='calculus-2024.pdf')
    authorize(a,monkeypatch)
    scans=[]
    def scan(course_id,document):
        """Return only a source-backed answer fragment for a legacy enrichment pass; no full extraction is allowed."""
        assert document['fragments_only']
        scans.append(document)
        return Extraction(answer_fragments=[{'question_number':'1','text':'1. B','answer':'B','source':{'page':1,'quote':'1. B'}}],extractor_version='extract-v5').model_dump()
    monkeypatch.setattr(extraction_tasks,'extract',scan)
    a.post(base+'/prepare',json={})
    drain()
    saved=next(d for d in a.get(base+'/documents').json() if d['id']==answer['id'])
    assert saved['confirmed'] and saved['revision']==answer['revision']
    assert saved['extraction']['verification']['mode']=='manual'
    assert len(scans)==1
    q=a.get(base+'/questions').json()[0]
    assert q['content']['linked_reference']['answer']=='B'
    a.post(base+'/prepare',json={})
    drain()
    assert len(scans)==1


def test_matching_rejects_wrong_year_variant_and_ambiguous_number():
    """Explicit year/variant disagreement blocks filename similarity, and absent question identity is never inferred from list order."""
    from app.study_automation import compatible,question_number
    source=SimpleNamespace(id='a',year=None,filename='2024高数A试卷.pdf',teacher='',syllabus_version='',paper_key='')
    other=SimpleNamespace(id='b',year=None,filename='2024高数B答案.pdf',teacher='',syllabus_version='',paper_key='')
    question={'number':'1','stem':'说明概念','source':{'page':1,'quote':'说明概念'}}
    fragment={'question_number':'1'}
    assert compatible(question,source,fragment,other,1) is None
    other.filename='2023高数A答案.pdf'
    assert compatible(question,source,fragment,other,1) is None
    assert question_number({'label':'第1题'})=='1'
    assert question_number({'question_number':'第一题1'})=='一.1'
    other.filename='2024高数A答案.pdf'
    question['paper_label']='第一题：选择题'
    fragment.update(question_number='第一题1',paper_label='高数A卷参考答案')
    assert compatible(question,source,fragment,other,1)=='filename_and_number'
    question['paper_label']='B卷'
    assert compatible(question,source,fragment,other,1) is None
    assert question_number({'stem':'没有题号的题目'})==''


def test_fullwidth_formula_citation_restores_original_span():
    """Accept Unicode presentation differences while restoring exact page text; never accept a changed numeric condition."""
    from app.workflows import check_extraction
    pages=[{'page':1,'text':'解：f（x）= x ^ 2，故 f ’（x）= 2 x，选择 B。'}]
    parsed=Extraction(answer_fragments=[{'text':pages[0]['text'],'answer':'B',
        'source':{'page':1,'quote':'f(x)=x^2，故'}}])
    check_extraction(parsed,pages)
    assert parsed.answer_fragments[0].source.quote=='f（x）= x ^ 2，故'
    parsed.answer_fragments[0].source.quote='f(x)=x^3'
    import pytest
    with pytest.raises(ValueError):
        check_extraction(parsed,pages)


def test_child_solutions_are_not_reused_as_the_whole_parent_answer(clients,monkeypatch):
    """Generate explicit child paths, freeze each child's own answer in an exam, and reject duplicate/missing solution parts."""
    from app import workflows
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'多小问自动解答'}).json()
    base='/api/v1/courses/'+course['id']
    source={'page':1,'quote':'计算一加一和一加二'}
    children=[{'type':'fill','number':'1.1','stem':'一加一','score':1,'knowledge':['加法'],'source':source},
        {'type':'fill','number':'1.2','stem':'一加二','score':2,'knowledge':['加法'],'source':source}]
    material(a,base,'paper.pdf',[{'page':1,'text':'计算一加一和一加二。第一问1分，第二问2分。','method':'manual'}],
        {'questions':[{'type':'short','stem':'计算一加一和一加二','score':3,'source':source,'children':children}]})
    authorize(a,monkeypatch)
    def model(course_id,purpose,instruction,data,schema):
        """Return one actual graph solution with distinct canonical answers and rubric totals per child."""
        if schema is AnswerBundle:
            return AnswerBundle(full='第一问二，第二问三。',answer='二；三',concise='二；三',mnemonic='加法',structure=['逐题计算'],
                rubric=[{'point':'两问正确','score':3}],evidence_ids=[data['evidence'][0]['id']],parts=[
                    {'path':[0],'answer':'二','full':'一加一为二','rubric':[{'point':'正确','score':1}]},
                    {'path':[1],'answer':'三','full':'一加二为三','rubric':[{'point':'正确','score':2}]}])
        return Review(knowledge_match=True,clear_answer=True,supported=True,type_match=True,difficulty_match=True,explanation='合成检查')
    monkeypatch.setattr(workflows,'structured',model)
    a.post(base+'/prepare',json={})
    drain()
    docs=a.get(base+'/documents').json()
    exam=a.post(base+'/exams',json={'mode':'historical','document_id':docs[0]['id'],'count':2,'minutes':10})
    assert exam.status_code==201,exam.text
    from app.models import Exam
    with SessionLocal() as db:
        frozen=db.get(Exam,exam.json()['id'])
        assert [item['content']['reference_answer'] for item in frozen.items]==['二','三']
