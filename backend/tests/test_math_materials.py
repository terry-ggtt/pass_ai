"""Realistic paper identity, adjacent source answers, generation recovery and dependency isolation regressions."""
import pytest
from sqlalchemy import select
from test_api import clients,drain
from test_course_material_feedback import material
from test_automatic_preparation import authorize
from app.schemas import Extraction,ExamQuestion,Review,AnswerBundle
from app.paper_structure import restore_identity,bind_inline_answers,extract_numbered_answers
from app.workflows import check_extraction,review_node
from app.db import SessionLocal
from app.models import Course,Document,Question,Job


def test_inline_cross_page_math_solution_keeps_literal_sources():
    """Bind an original solution across two pages, stop at the next question and validate every mathematical source span."""
    pages=[{'page':1,'text':'一、填空题\n1. 求 $u=xy^z$ 的全微分。\n解：$u_x=y^z$，\n','layout':{}},
        {'page':2,'text':'续页\n$u_y=xzy^{z-1}$，故 $du=dx+dy$。\n2. 下一道题。\n解：其他答案。','layout':{'header':'续页'}}]
    parsed=Extraction(questions=[{'number':'1','type':'fill','stem':'求全微分','source':{'page':1,'quote':'求 $u=xy^z$ 的全微分。'}}])
    bind_inline_answers(parsed,pages)
    answer=parsed.questions[0]
    assert 'du=dx+dy' in answer.reference_answer
    assert '下一道题' not in answer.reference_answer
    assert {span.page for span in answer.answer_sources}=={1,2}
    check_extraction(parsed,pages)


def test_compact_answer_runs_are_scoped_to_paper_and_full_number():
    """Recover literal short answers and DCDD without mixing A/B variants or repeated numbers across sections."""
    questions=[]
    for variant in ('A卷','B卷'):
        for section,nums in [('一',range(1,9)),('二',range(1,2))]:
            for number in nums:
                questions.append({'paper_label':variant,'number':f'{section}.{number}','type':'choice' if section=='一' and number>=5 else 'fill',
                    'stem':f'{variant}{section}{number}','options':{'A':'甲','B':'乙','C':'丙','D':'丁'} if section=='一' and number>=5 else {},
                    'source':{'page':1 if variant=='A卷' else 4,'quote':'试题'}})
    parsed=Extraction(questions=questions)
    pages=[{'page':3,'text':'一、1. $-1/2$；2. 0；3. $F_1$；4. $2\\pi$；DCDD\n二、1. 解：A卷独立答案。',
        'layout':{'variant':'A'}}, {'page':6,'text':'一、1. $5/2$；2. 1；3. $F_2$；4. $4\\pi$；ABBC\n二、1. 解：B卷独立答案。','layout':{'variant':'B'}}]
    extract_numbered_answers(parsed,pages)
    found={(f.paper_label,f.question_number):f.answer for f in parsed.answer_fragments}
    assert [found[('A卷',f'一.{i}')] for i in range(5,9)]==list('DCDD')
    assert [found[('B卷',f'一.{i}')] for i in range(5,9)]==list('ABBC')
    assert found['A卷','二.1']=='解：A卷独立答案'
    assert found['B卷','一.1']=='$5/2$'
    assert len(found)==18
    assert next(q for q in parsed.questions if q.paper_label=='A卷' and q.number=='一.5').reference_answer=='D'


def test_original_answer_review_ignores_difficulty_only(monkeypatch):
    """Accept correct original solutions despite difficulty labels, but retain variant difficulty and all mathematical rejection gates."""
    from app import workflows
    result=Review(knowledge_match=True,clear_answer=True,supported=True,type_match=True,difficulty_match=False,explanation='仅难度标签不同')
    monkeypatch.setattr(workflows,'structured',lambda *args,**kwargs:result)
    question=ExamQuestion(type='fill',stem='计算',source={'page':1,'quote':'计算'}).model_dump()
    state={'course_id':'test','kind':'answer','question':question,'report':{},'evidence':[]}
    assert review_node(state)['report']['review']['supported']
    with pytest.raises(ValueError):
        review_node({**state,'kind':'variant'})
    result.supported=False
    with pytest.raises(ValueError):
        review_node(state)


def test_generation_dependency_and_review_retry_preserve_valid_draft(clients,monkeypatch):
    """An unrelated upload cannot invalidate this solution; a review timeout reuses its validated draft, while original type/difficulty override UI defaults."""
    from app import workflows
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'原题解答恢复'}).json()
    base='/api/v1/courses/'+course['id']
    material(a,base,'paper.pdf',[{'page':1,'text':'计算一加一。','method':'manual'}],{'questions':[
        {'type':'fill','difficulty':'easy','stem':'计算一加一','source':{'page':1,'quote':'计算一加一'}}]},confirmed=True)
    authorize(a,monkeypatch)
    q=a.get(base+'/questions').json()[0]
    calls=[]
    def model(course_id,purpose,instruction,data,schema):
        """Return a valid literal fixture draft, interrupt first review, and mutate only unrelated course version before resumed review."""
        calls.append(purpose)
        assert data['question']['type']=='fill' and data['question']['difficulty']=='easy'
        assert data['difficulty']=='easy'
        if schema is AnswerBundle:
            return AnswerBundle(full='一加一等于二。',answer='二',concise='二',mnemonic='相加',structure=['计算'],evidence_ids=[data['evidence'][0]['id']])
        if calls.count('review-v2')==1:
            raise ValueError('模型服务响应超时，已完成片段保留，请稍后重试')
        with SessionLocal() as db:
            db.get(Course,course_id).version+=1
            db.commit()
        return Review(knowledge_match=True,clear_answer=True,supported=True,type_match=True,difficulty_match=False,explanation='正确')
    monkeypatch.setattr(workflows,'structured',model)
    response=a.post(base+'/generate',json={'question_id':q['id'],'kind':'answer','type':'short','difficulty':'medium'})
    assert response.status_code==202
    drain()
    with SessionLocal() as db:
        job=db.get(Job,response.json()['job_id'])
        assert job.state=='failed' and job.result['review_retryable']
    retried=a.post(base+'/jobs/'+response.json()['job_id']+'/retry',json={})
    assert retried.status_code==202
    drain()
    assert calls.count('generation-v3')==1 and calls.count('review-v2')==2
    assert a.get(base+'/questions').json()[0]['content']['answer_bundle']['answer']=='二'


def test_extraction_never_sends_superseded_pdf_text(monkeypatch):
    """Only authoritative current text reaches extraction, so old garbled original_text cannot become fabricated page evidence."""
    from app import workflows
    from app.schemas import ExtractionDraft
    def model(course_id,purpose,instruction,data,schema):
        """Inspect a bounded model request and return an empty well-formed fixture draft."""
        assert 'original_text' not in data['pages'][0]
        assert data['pages'][0]['text']=='正确图像正文'
        return ExtractionDraft()
    monkeypatch.setattr(workflows,'structured',model)
    workflows.extract('test',{'kind':'paper','pages':[{'page':1,'text':'正确图像正文','original_text':'旧乱码'}]})


def test_bad_answer_quote_does_not_discard_valid_question():
    """Restore an adjacent original answer after isolating a fabricated answer citation, while retaining the valid printed question identity."""
    from app.schemas import ExtractionDraft
    from app.workflows import finalize_extraction
    pages=[{'page':1,'text':'## 一、填空题\n2. 求 $z$ 的二阶偏导。\n解：$z_{xy}=1$。','layout':{}}]
    draft=ExtractionDraft(questions=[{'type':'fill','number':'2','stem':'求二阶偏导','source':{'page':1,'quote':'求 $z$ 的二阶偏导。'},
        'reference_answer':'虚构答案','answer_source':{'page':1,'quote':'不存在的答案引用'}}])
    result=finalize_extraction(draft,pages)
    assert len(result['questions'])==1 and not result['unresolved']
    assert result['questions'][0]['number']=='一.2'
    restored=bind_inline_answers(Extraction.model_validate(result),pages)
    assert 'z_{xy}=1' in restored.questions[0].reference_answer
    check_extraction(restored,pages)


def test_landscape_page_is_not_automatically_two_columns():
    """Detect adjacent column frames, leaving ordinary wide lecture pages intact rather than cutting their formulas in half."""
    import pymupdf
    from app.paper_structure import page_layout
    with pymupdf.open() as pdf:
        page=pdf.new_page(width=842,height=595)
        page.insert_text((50,100),'A single wide lecture page')
        assert page_layout(page)['columns']==1
        page.draw_rect(pymupdf.Rect(40,65,435,560))
        page.draw_rect(pymupdf.Rect(435,65,810,560))
        assert page_layout(page)['columns']==2


def test_original_reprocessing_is_owned_revision_fenced_and_preserves_manual_approval(clients):
    """A fresh original read invalidates old jobs and published candidates, while another user and manual confirmations remain protected."""
    from app.jobs import enqueue
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'原件重新识别'}).json()
    base='/api/v1/courses/'+course['id']
    doc=material(a,base,'paper.pdf',[{'page':1,'text':'原题正文','method':'manual'}],{'questions':[
        {'type':'fill','stem':'原题正文','source':{'page':1,'quote':'原题正文'}}]})
    with SessionLocal() as db:
        old=enqueue(db,course['id'],'extract',doc['id'],{'revision':doc['revision']})
        old_id=old.id
        question=db.scalar(select(Question).where(Question.document_id==doc['id']))
        answer_job=enqueue(db,course['id'],'generate',question.id,{'kind':'answer'})
        answer_job_id=answer_job.id
        db.commit()
    endpoint=base+'/documents/'+doc['id']+'/reprocess'
    assert b.post(endpoint,json={}).status_code==404
    response=a.post(endpoint,json={})
    assert response.status_code==202 and response.json()['revision']==doc['revision']+1
    assert a.get(base+'/questions').json()==[]
    with SessionLocal() as db:
        assert db.get(Job,old_id).state=='cancelled'
        assert db.get(Job,answer_job_id).state=='cancelled'
        assert not db.get(Document,doc['id']).pages
        assert not list(db.scalars(select(Question).where(Question.document_id==doc['id'],Question.confirmed.is_(True))))
    protected=material(a,base,'approved.pdf',[{'page':1,'text':'人工确认','method':'manual'}],{},confirmed=True,source='calculus-2024.pdf')
    assert a.post(base+'/documents/'+protected['id']+'/reprocess',json={}).status_code==409
