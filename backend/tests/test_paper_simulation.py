"""Real private API/queue flow with controlled models; no external AI calls."""
from copy import deepcopy
import pytest
from sqlalchemy import select
from test_api import clients,drain
from app.db import SessionLocal
from app.models import Job,Exam,Document,Question
from app.paper_simulation import structure,validate_root


def root(value,children=None):
    """Return an evidence-bound arithmetic template root for value and optional actual child list; all scoring remains explicit."""
    return {'type':'calculation' if children else 'fill','stem':f'计算 {value}+1' if not children else '按以下小问分别计算',
        'score':sum(c['score'] for c in children) if children else 5,'difficulty':'easy','knowledge':[] if children else ['加法'],
        'source':{'page':1,'quote':'计算依据'},'options':{},'children':children or []}


def test_owned_collection_and_full_paper_queue_resume_start_submit(clients,monkeypatch):
    """Upload real file, exercise collection isolation/idempotence, generate exact roots/children, resume cached review, hide answers, start once and grade privately."""
    from test_course_material_feedback import material
    from test_automatic_preparation import authorize
    from app import paper_simulation as module
    from app.schemas import ExamQuestion,Review
    from app.jobs import run_once
    a,b=clients;course=a.post('/api/v1/courses',json={'name':'跨题型完整模拟'}).json();base='/api/v1/courses/'+course['id']
    originals=[root(1),root(2),root(3),root(4,[root(5),root(6)])]
    text='计算依据。'+''.join(q['stem'] for q in originals)+''.join(c['stem'] for c in originals[-1]['children'])
    doc=material(a,base,'模板2024.pdf',[{'page':1,'text':text,'method':'manual'}],{'questions':originals},confirmed=True)
    before=a.get(base+'/questions').json();qid=before[0]['id']
    assert b.get(base+'/mistakes').status_code==404
    assert b.put(base+'/mistakes/'+qid,json={'enabled':True}).status_code==404
    assert a.put(base+'/mistakes/'+qid,json={'enabled':True}).json()['enabled']
    assert a.put(base+'/mistakes/'+qid,json={'enabled':True}).status_code==200
    collection=a.get(base+'/mistakes').json();assert len(collection)==1 and len(collection[0]['history'])==1
    assert a.put(base+'/mistakes/'+qid,json={'enabled':False}).json()['enabled'] is False
    assert a.get(base+'/mistakes').json()==[]
    from app.learning import profile
    from app.models import Course
    with SessionLocal() as db:assert all(p['open_wrong']==0 for p in profile(db,db.get(Course,course['id']))['knowledge'])
    assert a.put(base+'/mistakes/'+qid,json={'enabled':True}).status_code==200
    authorize(a,monkeypatch)
    calls={'generate':0,'review':0};failed=[False]

    def model(course_id,purpose,instruction,data,schema,**kwargs):
        """Generate distinct arithmetic roots from template; simulate one review network timeout without spending tokens or losing prior roots."""
        if purpose=='generation-paper-root-v2-figures':
            calls['generate']+=1;draft=deepcopy(data['template']);counter=[calls['generate']*10]
            def fill(node):
                """Give node a new solvable problem and fresh conserved scoring, recursively retaining every template child."""
                for child in node['children']:fill(child)
                if node['children']:
                    node['stem']='请分别完成两项新计算';node['reference_answer']='；'.join(c['reference_answer'] for c in node['children'])
                else:
                    counter[0]+=1;node['stem']=f"计算 {counter[0]}+2";node['reference_answer']=str(counter[0]+2)
                node['rubric']=[{'point':'计算得 '+node['reference_answer'],'score':node['score'],'evidence':'计算依据'}]
            fill(draft)
            return ExamQuestion.model_validate(draft)
        assert purpose=='review-paper-v2-figures';calls['review']+=1
        if calls['generate']==2 and not failed[0]:failed[0]=True;raise ValueError('测试：模型服务响应超时')
        return Review(knowledge_match=True,clear_answer=True,supported=True,type_match=True,difficulty_match=True,novelty_match=True,explanation='受控样例审核')

    monkeypatch.setattr(module,'structured',model)
    templates=a.get(base+'/paper-simulations/templates').json();assert templates[0]['ready']
    command={'document_id':doc['id'],'expected_revision':doc['revision'],'minutes':60,'acknowledge_extracted_structure':True}
    assert b.post(base+'/paper-simulations',json=command).status_code==404
    assert a.post(base+'/paper-simulations',json={**command,'acknowledge_extracted_structure':False}).status_code==409
    job=a.post(base+'/paper-simulations',json=command);assert job.status_code==202,job.text
    job_id=job.json()['job_id'];assert a.post(base+'/paper-simulations',json=command).json()['job_id']==job_id
    for _ in range(10):
        run_once()
        with SessionLocal() as db:
            if db.get(Job,job_id).state=='failed':break
    with SessionLocal() as db:
        failed_job=db.get(Job,job_id);assert failed_job.state=='failed'
        assert len(failed_job.result['paper_roots'])==1 and failed_job.result['paper_draft']
    public=next(j for j in a.get(base+'/jobs').json() if j['id']==job_id)
    assert 'paper_roots' not in public['result'] and 'paper_draft' not in public['result']
    retry=a.post(base+'/jobs/'+job_id+'/retry',json={});assert retry.status_code==202,retry.text
    drain()
    with SessionLocal() as db:
        done=db.get(Job,retry.json()['job_id']);assert done.state=='succeeded',done.error
        exam_id=done.result['exam_id'];exam=db.get(Exam,exam_id)
        assert exam.state=='prepared'
        assert [structure(item['content']) for item in exam.items]==[structure(q) for q in originals]
        generated_id=exam.items[0]['question_id']
    assert calls=={'generate':4,'review':5}
    assert a.get(base+'/questions').json()==before
    assert a.put(base+'/mistakes/'+generated_id,json={'enabled':True}).status_code==409
    safe=next(e for e in a.get(base+'/exams').json() if e['id']==exam_id)
    def no_answers(node):
        """Assert recursive safe DTO contains no reference fields or rubric, including nested children."""
        assert 'reference_answer' not in node and 'rubric' not in node
        for child in node.get('children',[]):no_answers(child)
    for item in safe['items']:no_answers(item['content'])
    assert b.post(base+'/paper-simulations/'+exam_id+'/start',json={}).status_code==404
    started=a.post(base+'/paper-simulations/'+exam_id+'/start',json={}).json()
    resumed=a.post(base+'/paper-simulations/'+exam_id+'/start',json={}).json();assert resumed['deadline']==started['deadline']
    assert a.put(base+f'/exams/{exam_id}/responses',json={'responses':{'foreign-item':'x'},'expected_version':0}).status_code==422
    assert a.post(base+f'/exams/{exam_id}/submit',json={}).status_code==202
    drain()
    finished=next(e for e in a.get(base+'/exams').json() if e['id']==exam_id)
    assert finished['state']=='graded' and finished['grading']['max_score']==25
    assert any(m['question_id']==generated_id for m in a.get(base+'/mistakes').json())
    assert b.get(base+'/exams').status_code==404
    pending=a.post(base+'/paper-simulations',json=command).json()['job_id']
    with SessionLocal() as db:
        db.get(Document,doc['id']).revision+=1;db.commit()
    drain()
    with SessionLocal() as db:assert db.get(Job,pending).state=='failed'
    assert a.post(base+'/jobs/'+pending+'/retry',json={}).status_code==409


def test_combined_paper_labels_are_separate_and_unknown_assignment_blocks(clients):
    """A/B roots form separate exact templates; unassigned roots cannot silently disappear from either paper."""
    from test_course_material_feedback import material
    from app.paper_simulation import source_questions
    a,_=clients;course=a.post('/api/v1/courses',json={'name':'A与B卷模板'}).json();base='/api/v1/courses/'+course['id']
    first=root(1);second=root(2);first['paper_label']='A';second['paper_label']='B'
    doc=material(a,base,'AB.pdf',[{'page':1,'text':'计算依据。计算 1+1。计算 2+1。','method':'manual'}],{'questions':[first,second]},confirmed=True)
    templates=a.get(base+'/paper-simulations/templates').json()
    assert len(templates)==2 and all(t['ready'] and len(t['structure'])==1 for t in templates)
    with SessionLocal() as db:
        with pytest.raises(ValueError,match='多个卷别'):source_questions(db,course['id'],doc['id'])
        assert len(source_questions(db,course['id'],doc['id'],'A')[1])==1
        row=db.scalar(select(Question).where(Question.document_id==doc['id'],Question.ordinal==1))
        row.content={**row.content,'paper_label':''};db.commit()
    assert not any(t['ready'] for t in a.get(base+'/paper-simulations/templates').json())


@pytest.mark.parametrize('mutation,reason',[
    ('score','结构'),('children','结构'),('type','结构'),('answer','验算'),('repeat','重复'),('source','依据'),('rubric','评分点')])
def test_invalid_paper_root_not_published(mutation,reason):
    """Reject each critical mismatch before a prepared paper can be published, with concrete reasons."""
    original=root(1);draft=deepcopy(original);draft.update(stem='计算 3+2',reference_answer='5',rubric=[{'point':'计算','score':5}])
    if mutation=='score':draft['score']=6
    if mutation=='children':draft['children']=[deepcopy(draft)]
    if mutation=='type':draft['type']='short'
    if mutation=='answer':draft['reference_answer']='6'
    if mutation=='repeat':draft['stem']=original['stem']
    if mutation=='source':draft['source']={'page':99,'quote':'编造'}
    if mutation=='rubric':draft['rubric']=[]
    with pytest.raises(ValueError,match=reason):validate_root({'template':original,'draft':draft,'evidence':[{'page':1,'text':'计算依据'}]})
