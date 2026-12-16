"""Representative supported/unsupported mathematics and real owner lifecycle; no model call is required."""
from copy import deepcopy
import pytest
from pydantic import ValidationError
from app.math_checks import verify,equivalent,expression
from app.variant_policy import variation_issue,question_hash
from app.schemas import GenerationSpec
from test_api import clients


CASES=[
 ('choice','计算 $2+3$','A',{'A':'5','B':'6'},'verified'),
 ('choice','计算 $2+3$','B',{'A':'5','B':'6'},'failed'),
 ('choice','计算 $1/2$','A',{'A':'0.5','B':r'$\frac{1}{2}$'},'failed'),
 ('choice','解方程 $x^2=4$','A',{'A':'2','B':'-2'},'failed'),
 ('choice','哪个概念属于需求层次理论？','A',{'A':'尊重','B':'卫生因素'},'review_required'),
 ('fill','计算 $1/2+1/4$',r'$\frac{3}{4}$',{},'verified'),
 ('fill',r'求函数 $f(x)=x^{3}+2x$ 的导数',r'$3x^{2}+2$',{},'verified'),
 ('fill','求函数 f(x)=x^3 的导数','2*x',{},'failed'),
 ('fill','解方程 $x^2=-1$','0',{},'failed'),
 ('fill','求 sin(x) 的导数','cos(x)',{},'review_required'),
 ('true_false','判断：2+3=5','true',{},'verified'),
 ('true_false','判断：2+3=6','false',{},'verified'),
 ('true_false','判断：1/2=0.5','错误',{},'failed'),
 ('true_false','判断：x/x=1','true',{},'review_required'),
 ('true_false','判断：激励因素必然导致满意','true',{},'review_required'),
 ('calculation','计算 $2*(3+4)$','14',{},'verified'),
 ('calculation',r'求矩阵 $A=\begin{pmatrix}1&2\\3&4\end{pmatrix}$ 的行列式','-2',{},'verified'),
 ('calculation','解方程 $2*x+1=7$','3',{},'verified'),
 ('calculation','解方程 $x^2=1$','1',{},'failed'),
 ('calculation','计算 $2+3$','4',{},'failed'),
]
for kind,stems in {
 'short':['简述导数的定义','比较充分条件与必要条件','说明双因素理论','解释需求弹性适用条件','概括题中案例的问题及理论依据'],
 'essay':['论述激励理论的应用边界','分析案例中的需求变化','论述财政政策的传导机制','结合资料比较两种组织结构','评价给定案例的决策依据'],
 'proof':['证明向量组线性无关','证明矩阵相似的必要条件','证明函数连续','证明任意实数x满足x/x=1','已知条件不足，证明三角形全等'],
}.items():
    CASES.extend((kind,stem,'参考论证需结合资料逐项核对',{},'review_required') for stem in stems)


@pytest.mark.parametrize('kind,stem,answer,options,status',CASES)
def test_representative_answers(kind,stem,answer,options,status):
    """Check five distinct cases per supported question kind; semantic/proof cases never acquire a fabricated independent verification badge."""
    result=verify({'type':kind,'stem':stem,'reference_answer':answer,'options':options})
    assert result['status']==status,result
    if status=='verified':assert result['steps'] and result['method']!='unsupported'


def test_safe_equivalence_and_mode_dependent_novelty():
    """Exact equivalence is bounded, unsafe calls cannot execute, and useful basic parameter changes differ from wording-only/structural reprints."""
    assert equivalent('2*x+x','3*x') is True
    assert equivalent('1/2','0.5') is True
    assert equivalent('1/x','x^-1') is None
    for value in ["__import__('os').system('echo bad')",'x.__class__','2**100000','1/0']:
        with pytest.raises((ValueError,SyntaxError)):expression(value)
    original={'type':'calculation','stem':'计算 2+3'};changed={**original,'stem':'计算 3+4'}
    assert not variation_issue(original,changed,mode='consolidation')
    assert '仅替换' in variation_issue(original,changed,mode='structure')
    assert '仅替换' in variation_issue(original,changed,mode='integrated_structure')
    assert '仅换措辞' in variation_issue(original,{**original,'stem':'请计算 2+3'},mode='consolidation')
    assert question_hash(original)==question_hash({**original,'stem':'计算 2 + 3。'})
    assert '完全重复' in variation_issue(original,changed,[changed],mode='consolidation')
    choice={**original,'type':'choice','options':{'A':'5','B':'6'}}
    assert not variation_issue(choice,{**choice,'options':{'A':'5','B':'7'}},mode='consolidation')
    with pytest.raises(ValidationError):GenerationSpec.model_validate({'required_changes':[]})


def test_owned_spec_draft_edit_confirm_discard_and_metrics(clients):
    """Exercise real owned IDs/spec, metadata anti-forgery, bad-answer confirmation rejection, human-only review labels, soft discard and metric authorization."""
    from app.db import SessionLocal
    from app.models import Question,Job
    from app.generation_specs import build,neighbors
    from test_course_material_feedback import material
    from test_core import question
    a,b=clients;course=a.post('/api/v1/courses',json={'name':'质量状态验收'}).json();base='/api/v1/courses/'+course['id']
    text='导数：函数 x^n 的导数为 n x^(n-1)。导数的几何意义为切线斜率。'
    doc=material(a,base,'quality.pdf',[{'page':1,'text':text,'method':'manual'}],{'questions':[question()]},confirmed=True)
    other_doc=material(a,base,'unrelated.pdf',[{'page':1,'text':'另一份不相关正文','method':'manual'}],{'questions':[]},confirmed=True)
    source=a.get(base+'/questions').json()[0]
    with SessionLocal() as db:
        root=db.get(Question,source['id']);spec=build(db,course['id'],root,{'type':'fill','difficulty':'easy','variation_mode':'consolidation'})
        combined=build(db,course['id'],root,{'type':root.content['type'],'difficulty':'medium','variation_mode':'integrated_structure'})
        assert combined['variation_mode']=='integrated_structure' and combined['difficulty']=='medium'
        assert len(combined['required_changes'])==2
        assert '设问目标' in combined['required_changes'][0] and '多步骤推理' in combined['required_changes'][1]
        assert spec['knowledge_point_ids'] and spec['source_document_ids']==[doc['id']] and spec['required_changes']
        with pytest.raises(ValidationError):GenerationSpec.model_validate({**spec,'required_changes':[]})
        spec['source_document_ids'].append(other_doc['id'])
        content={**question(),'type':'fill','stem':'计算 2+3','reference_answer':'4','source':{'page':1,'quote':'导数'},'answer_source':{'page':1,'quote':'导数'}}
        generated=Question(course_id=course['id'],origin='generated',ordinal=0,confirmed=False,content={**content,'generation_spec':spec,'validation':{'status':'review_required'}})
        db.add(generated);db.flush();ident=generated.id
        job=Job(course_id=course['id'],kind='generate',resource_id=root.id,state='succeeded',input={'kind':'variant','type':'fill','variation_mode':'consolidation'},result={'variant_draft':{'validation':{'status':'verified'}},'report':{'review':{'difficulty_match':True}}})
        db.add(job);db.commit()
        assert neighbors(db,course['id'],root)[0]['id']==ident
    forged={**content,'validation':{'status':'verified'},'lifecycle':{'state':'verified'}}
    assert a.put(base+'/questions/'+ident,json={'content':forged,'confirm':True}).status_code==422
    draft=a.put(base+'/questions/'+ident,json={'content':forged,'confirm':False}).json()
    assert draft['content']['lifecycle']['state']=='review_required' and draft['content']['validation']['status']=='failed'
    correct={**content,'reference_answer':'5'}
    saved=a.put(base+'/questions/'+ident,json={'content':correct,'confirm':True})
    assert saved.status_code==200,saved.text
    assert saved.json()['content']['validation']['status']=='verified'
    unsupported={**correct,'stem':'说明导数的含义','type':'short','reference_answer':'需要人工核对的解释'}
    saved=a.put(base+'/questions/'+ident,json={'content':unsupported,'confirm':True}).json()
    assert saved['confirmed'] and saved['content']['lifecycle']['state']=='review_required'
    assert b.post(base+'/questions/'+ident+'/discard',json={}).status_code==404
    assert b.get(base+'/generation-metrics').status_code==404
    assert a.post(base+'/questions/'+ident+'/discard',json={}).status_code==200
    assert not any(row['id']==ident for row in a.get(base+'/questions').json())
    metrics=a.get(base+'/generation-metrics').json()['groups']
    assert any(item.get('success_rate')==1 for item in metrics)
    assert any(item.get('human_rejection_rate')==1 for item in metrics)
    with SessionLocal() as db:
        failed=Job(course_id=course['id'],kind='generate',resource_id=source['id'],state='failed',error='变式题依据不能定位到资料',input={'kind':'variant','type':'fill','difficulty':'easy'})
        db.add(failed);db.commit();failed_id=failed.id
    assert a.post(base+'/jobs/'+failed_id+'/retry',json={}).status_code==409
    queued=a.post(base+'/generate',json={'question_id':source['id'],'kind':'variant','type':'essay','difficulty':'hard','variation_mode':'integrated_structure'})
    assert queued.status_code==202,queued.text
    with SessionLocal() as db:
        current=db.get(Job,queued.json()['job_id'])
        assert current.input['type']==source['content']['type']
        assert current.input['difficulty']=='medium'
        assert current.input['generation_spec']['variation_mode']=='integrated_structure'
        assert len(current.input['generation_spec']['required_changes'])==2
        current.state='cancelled';db.commit()


def test_real_worker_blocks_wrong_answer_and_publishes_verified_correction(clients,monkeypatch):
    """Run API/PG queue/graph with a controlled generator; bad math remains an auditable draft, correct fresh attempt publishes with local proof steps and mode metrics."""
    from app import workflows
    from app.schemas import VariantDraft,VariantReview
    from test_core import question
    from test_course_material_feedback import material
    from test_automatic_preparation import authorize
    from test_api import drain
    a,b=clients;course=a.post('/api/v1/courses',json={'name':'独立验算工作流验收'}).json();base='/api/v1/courses/'+course['id']
    material(a,base,'math.pdf',[{'page':1,'text':'导数：x^n 的导数为 n*x^(n-1)，几何意义为切线斜率。','method':'manual'}],{'questions':[question()]},confirmed=True)
    authorize(a,monkeypatch);bad=True
    def model(course_id,purpose,instruction,data,schema):
        """Produce a wrong then corrected derivative from current spec; a second model is never used as an independent mathematical certificate."""
        assert data['generation_spec']['required_changes'] and data['generation_spec']['variation_mode']=='consolidation'
        if schema is VariantDraft:
            return VariantDraft(question={**question(),'type':'calculation','difficulty':'easy','stem':'求函数 f(x)=x^3 的导数',
                'reference_answer':'2*x' if bad else '3*x^2','rubric':[{'point':'对本题幂函数求导','score':10}],'answer_source':{'page':1,'quote':'导数'}},evidence_ids=[data['evidence'][0]['id']])
        return VariantReview(knowledge_match=True,clear_answer=True,supported=True,type_match=True,difficulty_match=True,novelty_match=True,
            structure_change='parameters',difficulty_basis=['单考点幂函数求导'],explanation='目标一致；数学正确性仍由本地程序负责')
    monkeypatch.setattr(workflows,'structured',model)
    source=a.get(base+'/questions').json()[0]
    command={'question_id':source['id'],'type':'calculation','difficulty':'easy','variation_mode':'consolidation'}
    first=a.post(base+'/generate',json=command);assert first.status_code==202,first.text
    drain();job=next(j for j in a.get(base+'/jobs').json() if j['id']==first.json()['job_id'])
    assert job['state']=='failed' and '独立验算失败' in job['error']
    assert job['result']['variant_draft']['state']=='draft' and job['result']['variant_draft']['validation']['status']=='failed'
    assert not any(row['origin']=='generated' for row in a.get(base+'/questions').json())
    bad=False
    second=a.post(base+'/generate',json=command);assert second.status_code==202
    drain();published=next(row for row in a.get(base+'/questions').json() if row['origin']=='generated')
    assert published['content']['lifecycle']['state']=='verified' and published['content']['validation']['method']=='polynomial_derivative'
    assert not published['confirmed'] and published['content']['validation']['steps']
    counts=a.get(base+'/generation-metrics').json()['groups'][0]
    assert counts['attempts']==2 and counts['success_rate']==counts['answer_verification_failure_rate']==.5
