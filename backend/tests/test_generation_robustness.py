"""Service errors, choice formats, detailed derivations and changed key data have separate contracts."""
import pytest
import httpx
from uuid import uuid4
from app.choice_answers import canonical
from app.answer_allocation import normalize
from app.variant_policy import variation_issue,key_data
from test_api import clients


@pytest.mark.parametrize('value',['A','选A','A. -6','A（-6）','$-6$','−6','-6.0','答案是-6'])
def test_choice_labels_and_values_are_normalized(value):
    """Map supported answer value against a unique existing option; signs are never discarded."""
    assert canonical(value,{'A':'$-6$','B':'6','C':'2','D':'-2'})=='A'


def test_choice_conflicts_and_ambiguity_do_not_guess():
    """Never reinterpret contradictory label/value output or choose between duplicate matching options."""
    with pytest.raises(ValueError,match='矛盾'):canonical('B. -6',{'A':'-6','B':'6'})
    with pytest.raises(ValueError,match='唯一'):canonical('6',{'A':'6','B':'6'})
    assert canonical(r'$\frac{-1}{2}$',{'A':'-0.5','B':'0.5'})=='A'


def test_resume_normalizes_ai_rubric_without_another_model_call(monkeypatch):
    """Resume an existing draft via the real graph node; rebalance AI step weights locally, retain derivation, never request new model output."""
    from app.workflows import draft_node
    monkeypatch.setattr('app.workflows.structured',lambda *a,**k:pytest.fail('cached derivation must not call model'))
    draft={'answer':'2','full':'由定义计算，结果为2。','concise':'2','mnemonic':'求导','structure':['求导'],
        'rubric':[{'point':'写公式','score':8},{'point':'代入','score':7}],'evidence_ids':['source']}
    result=draft_node({'kind':'answer','question':{'type':'fill','score':3},'cached_draft':draft})['draft']
    assert sum(point['score'] for point in result['rubric'])==3
    assert result['full']==draft['full']
    assert [point['point'] for point in result['rubric']]==['写公式','代入']


def test_detailed_steps_compose_full_answer_and_map_choice_parts():
    """Build visible full from actual derivation steps without duplicate model prose; normalize both root and leaf choices."""
    draft={'answer':'-6','full':'总体策略：按公式计算','solution_steps':['依据：先展开行列式。','代入：计算得到 $-6$。','对应选项 A。'],
        'structure':['展开','计算'],'rubric':[]}
    q={'type':'choice','options':{'A':'-6','B':'6'},'score':3}
    result=normalize(draft,q,'answer')
    assert result['answer']=='A' and '1. 依据' in result['full'] and '2. 代入' in result['full']
    child={'type':'choice','stem':'计算','options':{'A':'-6','B':'6'},'score':1}
    parts={'full':'总体策略','rubric':[],'parts':[{'path':[0],'answer':'6','full':'计算得到6，选B。','rubric':[]}]}
    result=normalize(parts,{'type':'calculation','stem':'回答','children':[child],'score':1},'answer')
    assert result['parts'][0]['answer']=='B' and '计算得到6' in result['full']


def test_key_values_can_be_preserved_when_target_changes():
    """New mode policy permits fixed data with genuinely changed goals; data fingerprints remain available without being an unconditional rejection gate."""
    original={'type':'fill','stem':'设 $|A|=2$，求伴随矩阵的行列式。'}
    same={'type':'calculation','stem':'设 $|A|=2$ 且 $A+2E$ 不可逆，求伴随矩阵的一个特征值并说明理由。'}
    changed={**same,'stem':'设 $|A|=5$ 且 $A+3E$ 不可逆，求伴随矩阵的一个特征值并说明理由。'}
    assert not variation_issue(original,same)
    assert not variation_issue(original,changed)
    matrix=r'$A=\begin{pmatrix}3&-1\\2&1\end{pmatrix}$'
    a={'type':'calculation','stem':matrix+'求逆矩阵'}
    b={'type':'choice','stem':matrix+'求代数余子式'}
    assert not variation_issue(a,b)
    assert key_data(a)['matrix:0']


def test_upstream_503_is_transient_not_balance(clients,monkeypatch):
    """A mocked HTTP503 records status and offers manual retry without opening the balance circuit or sending network traffic."""
    from app.config import settings
    from app.providers import request_model
    from app.ai_budget import summary
    from app.db import SessionLocal
    from app.models import Course,ModelCall
    from sqlalchemy import select
    from test_automatic_preparation import authorize
    a,b=clients
    authorize(a,monkeypatch)
    monkeypatch.setattr(settings,'api_key',uuid4().hex)
    course=a.post('/api/v1/courses',json={'name':'服务暂时不可用'}).json()
    def unavailable(self,url,**kwargs):
        """Return a synthetic503 response for the controlled request, without any external connection."""
        return httpx.Response(503)
    with monkeypatch.context() as patch:
        patch.setattr(httpx.Client,'post',unavailable)
        with pytest.raises(ValueError,match='HTTP 503'):
            request_model(course['id'],'service-test',{'model':'fixture','messages':[],'max_tokens':100})
    with SessionLocal() as db:
        status=summary(db,db.get(Course,course['id']))
        assert not status['provider_blocked']
        row=db.scalar(select(ModelCall).where(ModelCall.course_id==course['id']))
        assert row.usage['http_status']==503 and row.usage['request_rejected']


def test_rotated_native_pdf_is_upright_for_vision(tmp_path):
    """Dominant rotated PDF glyphs rotate the page image, while a normal page stays unchanged; no model is called."""
    import pymupdf,base64
    from PIL import Image
    from io import BytesIO
    from app.vision_recovery import reading_rotation,image_for_page
    path=tmp_path/'sideways.pdf'
    with pymupdf.open() as pdf:
        page=pdf.new_page(width=500,height=800)
        page.insert_text((50,700),'A long examination heading and matrix question',rotate=90)
        assert reading_rotation(page)==90
        pdf.save(path)
    uri=image_for_page(path,1)
    image=Image.open(BytesIO(base64.b64decode(uri.split(',',1)[1])))
    assert image.width>image.height
    with pymupdf.open() as pdf:
        page=pdf.new_page()
        page.insert_text((30,80),'Normal examination heading with enough horizontal text')
        assert reading_rotation(page)==0


def test_verified_matrix_repair_preserves_other_answers_and_quarantines_variants(clients):
    """Apply a synthetic manifest through the actual DB revision fence; preserve sibling answers and original bytes, retain but disable derived variants."""
    from scripts.repair_verified_matrix import repair
    from test_course_material_feedback import material
    from test_api import drain
    from app.db import SessionLocal
    from app.models import Question,Document,Revision,Job
    from app.assets import file_path
    from sqlalchemy import select
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'原件矩阵修正验收'}).json();base='/api/v1/courses/'+course['id']
    old=r'\begin{pmatrix}3&-1&2\\-2&1&-1\\1&0&1\end{pmatrix}'
    new=r'\begin{pmatrix}3&-1&2\\1&0&-1\\-2&1&4\end{pmatrix}'
    stem='求矩阵 $A='+old+'$ 的伴随矩阵元素'
    doc=material(a,base,'matrix.pdf',[{'page':1,'text':stem+'\n另一题：计算2+2','method':'manual'}],
        {'questions':[{'type':'choice','stem':stem,'options':{'A':'-6','B':'6'},'source':{'page':1,'quote':old}},
            {'type':'fill','stem':'另一题：计算2+2','source':{'page':1,'quote':'计算2+2'}}]},confirmed=True)
    rows=a.get(base+'/questions').json();target=next(q for q in rows if q['content']['type']=='choice');other=next(q for q in rows if q['id']!=target['id'])
    with SessionLocal() as db:
        source=db.get(Document,doc['id']);raw=file_path(db,source).read_bytes()
        sibling=db.get(Question,other['id']);sibling.content={**sibling.content,'answer_bundle':{'full':'保留已有有效解答'}}
        prior=Question(course_id=course['id'],origin='generated',ordinal=0,confirmed=True,content={'stem':'旧变式','provenance':{'original_question_id':target['id']}})
        job=Job(course_id=course['id'],resource_id=target['id'],kind='generate',state='failed',error='旧矩阵无匹配选项')
        db.add_all([prior,job]);db.commit();prior_id=prior.id;job_id=job.id
        manifest={'course_id':course['id'],'question_id':target['id'],'source_sha256':source.sha256,'expected_revision':source.revision,'old_matrix':old,'new_matrix':new}
        audit=repair(db,manifest,True)
        assert audit['quarantined_variants']==1 and audit['model_calls_added']==0
        db.expire_all()
        assert new in db.get(Question,target['id']).content['stem']
        assert db.get(Question,other['id']).content['answer_bundle']['full']=='保留已有有效解答'
        assert not db.get(Question,prior_id).confirmed and db.get(Question,prior_id).content['_source_stale']
        assert db.get(Job,job_id).state=='cancelled' and db.get(Job,job_id).error=='旧矩阵无匹配选项'
        assert a.put(base+'/questions/'+prior_id,json={'content':{'type':'fill','stem':'旧变式','source':{'page':1,'quote':'旧变式'}},'confirm':True}).status_code==409
        assert file_path(db,db.get(Document,doc['id'])).read_bytes()==raw
        assert db.scalar(select(Revision.id).where(Revision.document_id==doc['id'],Revision.number==manifest['expected_revision']))
        with pytest.raises(ValueError,match='修订'):repair(db,manifest,True)
        db.rollback()
        from scripts.repair_verified_matrix import retire_only
        fresh=Job(course_id=course['id'],resource_id=target['id'],kind='generate',state='failed',error='修正后新任务')
        db.add(fresh);db.commit();fresh_id=fresh.id
        assert retire_only(db,manifest,True)['retired_jobs']==0
        assert db.get(Job,fresh_id).state=='failed'
    drain()
