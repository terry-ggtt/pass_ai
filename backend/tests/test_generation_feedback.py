"""Durable generation phases, source validation, deduplication and visible result references."""
from sqlalchemy import select
from test_api import clients,drain
from test_course_material_feedback import material
from test_automatic_preparation import authorize
from app.db import SessionLocal
from app.models import Job
from app.schemas import VariantBundle,VariantDraft,Review


def test_variant_dedup_progress_public_result_and_citation_normalization(clients,monkeypatch):
    """Submit a variant once, inspect real persisted model phases, accept only normalized original citations and publish a source-linked generated question."""
    from app import workflows
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'生成反馈验收'}).json()
    base='/api/v1/courses/'+course['id']
    pages=[{'page':1,'text':'导数规则：函数 x^n 的导数为 n x^(n-1)。\n求函数 x^2 在1处的导数。','method':'manual'}]
    material(a,base,'paper.pdf',pages,{'questions':[{'type':'calculation','stem':'求函数 x^2 在1处的导数','score':5,'knowledge':['导数'],
        'source':{'page':1,'quote':'求函数 x^2 在1处的导数'}}]},confirmed=True)
    authorize(a,monkeypatch)
    source=a.get(base+'/questions').json()[0]
    calls=[]
    def model(course_id,purpose,instruction,data,schema):
        """Inspect the leased job phase and return an independently reviewed synthetic derivative variant using original evidence."""
        with SessionLocal() as db:
            job=db.scalar(select(Job).where(Job.course_id==course_id,Job.state=='running'))
            calls.append(job.stage)
        if schema in (VariantBundle,VariantDraft):
            return VariantBundle(question={'type':'calculation','stem':'设运动距离 s(t)=t^3，求第2秒的瞬时速度并说明导数含义。','score':5,
                'difficulty':'medium','knowledge':['导数'],'source':{'page':1,'quote':'函数 x^n 的导数为 n x^(n-1)'},
                'reference_answer':'速度为12，表示位置随时间的瞬时变化率。','answer_source':{'page':1,'quote':'函数x^n的导数为nx^(n-1)'},
                'rubric':[{'point':'计算瞬时速度并解释导数','score':5}]},evidence_ids=[data['evidence'][0]['id']])
        return Review(knowledge_match=True,clear_answer=True,supported=True,type_match=True,difficulty_match=True,explanation='合成验收')
    monkeypatch.setattr(workflows,'structured',model)
    command={'question_id':source['id'],'kind':'variant','type':'calculation','difficulty':'medium'}
    first=a.post(base+'/generate',json=command)
    assert first.status_code==202
    assert a.post(base+'/generate',json=command).json()['job_id']==first.json()['job_id']
    drain()
    job=next(j for j in a.get(base+'/jobs').json() if j['id']==first.json()['job_id'])
    assert job['generation_kind']=='variant' and job['state']=='succeeded'
    assert 'input' not in job and 'lease_token' not in job and 'generation_checkpoint' not in job['result']
    generated=next(q for q in a.get(base+'/questions').json() if q['id']==job['result']['question_id'])
    assert generated['content']['provenance']['original_question_id']==source['id'] and not generated['confirmed']
    assert generated['content']['answer_source']['quote']=='函数 x^n 的导数为 n x^(n-1)'
    assert calls==['generating_content','reviewing_answer']
    assert b.get(base+'/jobs').status_code==404


def test_variant_citation_failure_is_terminal_and_has_no_generated_question(clients,monkeypatch):
    """An unsupported variant remains a visible failed checking task, rather than reporting success or publishing an ungrounded question."""
    from app import workflows
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'引用失败反馈'}).json()
    base='/api/v1/courses/'+course['id']
    material(a,base,'paper.pdf',[{'page':1,'text':'原文导数题。','method':'manual'}],{'questions':[
        {'type':'calculation','stem':'原文导数题','knowledge':['导数'],'source':{'page':1,'quote':'原文导数题'}}]},confirmed=True)
    authorize(a,monkeypatch)
    source=a.get(base+'/questions').json()[0]
    def model(course_id,purpose,instruction,data,schema):
        """Propose a typed but unsupported variant; review must never run after deterministic citation rejection."""
        assert schema in (VariantBundle,VariantDraft)
        return VariantBundle(question={'type':'short','stem':'说明瞬时速度和位置函数导数的关系','score':5,'difficulty':'medium','knowledge':['导数'],
            'source':{'page':1,'quote':'不存在的引用'},'reference_answer':'瞬时速度是位置函数的导数。',
            'answer_source':{'page':1,'quote':'不存在的引用'},'rubric':[{'point':'说明关系','score':5}]},evidence_ids=[data['evidence'][0]['id']])
    monkeypatch.setattr(workflows,'structured',model)
    submitted=a.post(base+'/generate',json={'question_id':source['id'],'kind':'variant','type':'short','difficulty':'medium'})
    drain()
    failed=next(j for j in a.get(base+'/jobs').json() if j['id']==submitted.json()['job_id'])
    assert failed['state']=='failed' and failed['stage']=='checking_content'
    assert '依据不能定位' in failed['error'] and len(a.get(base+'/questions').json())==1
    # A new in-flight generation and retry of this failure must converge to one durable task.
    active=a.post(base+'/generate',json={'question_id':source['id'],'kind':'variant','type':'short','difficulty':'medium'})
    retry=a.post(base+'/jobs/'+failed['id']+'/retry',json={})
    assert retry.status_code==202 and retry.json()['job_id']==active.json()['job_id']
