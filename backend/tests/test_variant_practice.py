"""Source-grounded variations permit shared scaffolding and quality retries learn from rejection."""
from copy import deepcopy
import pytest
from app.variant_policy import exact_reprint
from app.workflows import validate_node
from test_core import question
from test_api import clients,drain


def test_variant_review_requires_explicit_method_judgment():
    """Real variant review schema cannot silently approve novelty when a model omits the field."""
    from app.schemas import VariantReview
    from pydantic import ValidationError
    values=dict(knowledge_match=True,clear_answer=True,supported=True,type_match=True,difficulty_match=True,explanation='待评估方法变化')
    with pytest.raises(ValidationError):VariantReview.model_validate(values)
    assert not VariantReview.model_validate({**values,'novelty_match':False}).novelty_match


def test_new_method_passes_but_parameter_only_and_reprint_fail():
    """Shared concepts remain valid, but user-requested method practice rejects only-number changes as well as reprints."""
    original={**question(),'type':'calculation','stem':'求函数 f(x)=x^2 在 x=2 处的导数。'}
    numbers={**original,'stem':'求函数 f(x)=x^3 在 x=2 处的导数。'}
    candidate={**original,'stem':"已知 f(x)=a x^3 且 f'(2)=12，求参数 a 的值。",'reference_answer':'1','rubric':[{'point':'由导数条件反求系数','score':10}]}
    state={'kind':'variant','question':original,'target_type':'calculation','difficulty':'medium',
        'draft':{'question':candidate,'evidence_ids':['e']},'evidence':[{'id':'e','page':1,'text':'导数 切线斜率'}]}
    assert validate_node(state)['report']['deterministic']=='passed'
    assert not exact_reprint(original,candidate)
    with pytest.raises(ValueError,match='仅替换'):
        validate_node({**state,'draft':{'question':numbers,'evidence_ids':['e']}})
    same={**original,'stem':'求函数 f(x)=x^2 在 x=2 处的导数！'}
    with pytest.raises(ValueError,match='完全重复'):
        validate_node({**state,'draft':{'question':same,'evidence_ids':['e']}})
    assert not exact_reprint(original,{**original,'type':'fill'})
    assert not exact_reprint({**original,'stem':'求点 (1,23) 的坐标变换'},{**candidate,'stem':'求点 (12,3) 的坐标变换'})
    assert not exact_reprint({**original,'stem':'求 5! 的值'},{**candidate,'stem':'求 5 的值'})


def test_quality_retry_discards_rejected_draft_and_includes_feedback(clients,monkeypatch):
    """Real API/jobs reject an inadequate hard variant, retain requested target on retry, feed rejection to a fresh draft and publish a reviewed correction without network."""
    from app import workflows
    from app.schemas import VariantDraft,Review
    from app.db import SessionLocal
    from app.models import Job
    from test_course_material_feedback import material
    from test_automatic_preparation import authorize
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'变式重试纠错'}).json()
    base='/api/v1/courses/'+course['id']
    material(a,base,'paper.pdf',[{'page':1,'text':'导数：函数 x^n 的导数为 n x^(n-1)，可连续求导。导数的几何意义是切线斜率。','method':'manual'}],{'questions':[question()]},confirmed=True)
    authorize(a,monkeypatch)
    drafts=[]
    def model(course_id,purpose,instruction,data,schema):
        """Return one simple rejected draft then a corrected two-step draft using explicit feedback; independently simulate quality reports."""
        from app.schemas import IndependentSolution
        if schema is IndependentSolution:
            return IndependentSolution(solvable=True,answers=['独立解答'],reasoning='受控测试仅检查流程，不认证答案')
        assert data['target_type']=='fill' and data['difficulty']=='hard'
        assert data['variant_policy']=='variant-spec-v6'
        if schema is VariantDraft:
            drafts.append(deepcopy(data))
            if len(drafts)==2:assert '未达到目标hard难度' in data['retry_feedback']
            q={**question(),'type':'fill','difficulty':'hard','stem':'求 x^3 的导数____' if len(drafts)==1 else ('已知函数 f(x)=a x^3，且在 x=2 处导数为12，求 a____' if len(drafts)>=4 else '求 x^3+x^2 在 x=2 处的二阶导数____'),
                'reference_answer':'3x^2' if len(drafts)==1 else ('1' if len(drafts)>=4 else '14'),'answer_source':{'page':1,'quote':'可连续求导'}}
            return VariantDraft(question=q,evidence_ids=[data['evidence'][0]['id']])
        assert '不以原题题型/难度为标准' in instruction
        return Review(knowledge_match=True,clear_answer=True,supported=True,type_match=True,difficulty_match=len(drafts)>1,
            explanation='题目仅一步求导，未达到目标hard难度' if len(drafts)==1 else '目标与答案通过')
    monkeypatch.setattr(workflows,'structured',model)
    q=a.get(base+'/questions').json()[0]
    start=a.post(base+'/generate',json={'question_id':q['id'],'kind':'variant','type':'fill','difficulty':'hard'})
    assert start.status_code==202,start.text
    drain()
    with SessionLocal() as db:
        old=db.get(Job,start.json()['job_id'])
        assert old.state=='failed' and old.result.get('generation_checkpoint')
    retried=a.post(base+'/jobs/'+start.json()['job_id']+'/retry',json={})
    assert retried.status_code==202,retried.text
    with SessionLocal() as db:
        new=db.get(Job,retried.json()['job_id'])
        assert not new.result.get('generation_checkpoint') and new.input['type']=='fill' and new.input['difficulty']=='hard'
        assert new.input['retry_feedback']
    drain()
    assert len(drafts)==2
    job=next(j for j in a.get(base+'/jobs').json() if j['id']==retried.json()['job_id'])
    assert job['state']=='succeeded',job
    assert job['target_type']=='fill' and job['target_difficulty']=='hard'
    generated=next(row for row in a.get(base+'/questions').json() if row['origin']=='generated')
    assert generated['content']['reference_answer']=='14'
    assert b.post(base+'/jobs/'+retried.json()['job_id']+'/retry',json={}).status_code==404
    third=a.post(base+'/generate',json={'question_id':q['id'],'kind':'variant','type':'fill','difficulty':'hard'})
    assert third.status_code==202
    drain()
    failed=next(j for j in a.get(base+'/jobs').json() if j['id']==third.json()['job_id'])
    assert failed['state']=='failed' and '重复' in failed['error']
    fourth=a.post(base+'/generate',json={'question_id':q['id'],'kind':'variant','type':'fill','difficulty':'hard'})
    assert fourth.status_code==202
    drain()
    assert len(drafts)==4 and drafts[2]['generation_attempt']!=drafts[3]['generation_attempt']
    assert drafts[2]['previous_variants'] and drafts[3]['previous_variants']
    variants=[row for row in a.get(base+'/questions').json() if row['origin']=='generated']
    assert len(variants)==2 and {v['content']['reference_answer'] for v in variants}=={'14','1'}

