"""Figure integrity, private crops, multimodal wiring and preservation without paid model calls."""
from copy import deepcopy
from io import BytesIO
from types import SimpleNamespace
import base64
import pytest
import pymupdf
from PIL import Image
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.schemas import QuestionFigure,FigureSpec,ExamQuestion,ExtractionDraft
from app.figures import svg,source_crop,page_regions,validate_figures,bind_source_figures,without_previews,model_images


def question():
    """Return a minimal complete self-authored figure question with exact source citation."""
    return {'type':'calculation','stem':'如图，求三角形面积','source':{'page':1,'quote':'如图'},'score':5,
            'knowledge':['面积'],'reference_answer':'6','rubric':[{'point':'面积','score':5}],
            'figures':[QuestionFigure(origin='generated',spec={'kind':'geometry','points':[
                {'label':'A','x':0,'y':0},{'label':'B','x':3,'y':0},{'label':'C','x':0,'y':4}],
                'edges':[[0,1],[1,2],[2,0]]}).model_dump()]}


@pytest.mark.parametrize('spec',[
    {'kind':'geometry','points':[{'label':'A','x':0,'y':0},{'label':'B','x':1,'y':1}],'edges':[[0,9]]},
    {'kind':'polynomial','coefficients':[float('nan')]},
    {'kind':'polynomial','coefficients':[1],'x_range':[1,1]},
    {'kind':'bar','values':[8],'labels':['A']},
    {'kind':'bar','values':[1,2],'labels':['A']},
])
def test_invalid_specs(spec):
    """Reject invalid coordinates, indices, chart labels and nonfinite values in spec."""
    with pytest.raises(ValueError):FigureSpec.model_validate(spec)


def test_render_safe_and_reproducible():
    """Render a real curve/bar/geometry and ensure caller label markup is escaped, never executed."""
    spec=question()['figures'][0]['spec'];spec['points'][0]['label']='<script/>'
    rendered=svg(spec)
    assert '<script/>' not in rendered and '&lt;script/&gt;' in rendered
    assert rendered==svg(spec)
    for s in ({'kind':'polynomial','coefficients':[0,0,1]}, {'kind':'bar','values':[1,3],'labels':['A','B']}):
        f=QuestionFigure(origin='generated',spec=s,preview='https://evil.example/image')
        output=f.model_dump()
        assert output['preview'].startswith('data:image/svg+xml;base64,')
        with pymupdf.open(stream=svg(f.spec).encode(),filetype='svg') as drawing:
            assert drawing[0].get_pixmap().width==600
    assert 'preview' not in QuestionFigure.model_json_schema()['properties']


def test_missing_and_reused_figures_rejected():
    """Fail closed for missing required figures, invalid option binding and original-source reuse in new questions."""
    q=question();validate_figures(q,generated=True)
    empty={**q,'stem':'计算面积','figures':[]}
    with pytest.raises(ValueError,match='遗漏'):validate_figures(empty,generated=True,template=q)
    with pytest.raises(ValueError,match='必要配图'):validate_figures({**q,'figures':[]})
    with pytest.raises(ValueError,match='选项'):validate_figures({**q,'figures':[{**q['figures'][0],'option':'C'}]})
    with pytest.raises(ValueError,match='复用'):validate_figures({**q,'figures':[QuestionFigure(document_id='d').model_dump()]},generated=True)
    root={**q,'stem':'完成下面小问','figures':[],'children':[q,{**q,'figures':[]}]}
    with pytest.raises(ValueError,match='必要配图'):validate_figures(root,generated=True)
    original={**q,'type':'choice','options':{'A':'图A','B':'图B'},'figures':[{**q['figures'][0],'option':'A'},{**q['figures'][0],'option':'B'}]}
    with pytest.raises(ValueError,match='图片选项'):validate_figures({**original,'figures':original['figures'][:1]},generated=True,template=original)


def test_source_crop_rotation_and_region(tmp_path):
    """Crop actual PDF vector graphics at native normalized coordinates even when the page has rotation; tmp_path holds the fixture."""
    pdf=pymupdf.open();page=pdf.new_page(width=400,height=200)
    page.draw_rect((20,20,100,100),color=(1,0,0),fill=(1,0,0))
    assert page_regions(page)
    page.set_rotation(90);path=tmp_path/'rotated.pdf';pdf.save(path);pdf.close()
    data=source_crop(path,1,(.05,.1,.25,.5))
    with Image.open(BytesIO(data)) as im:
        r,g,b=im.getpixel((im.width//2,im.height//2));assert r>200 and g<50 and b<50
    with pytest.raises(ValueError):source_crop(path,2,(0,0,1,1))
    with pytest.raises(ValueError):source_crop(path,1,(.9,0,.2,1))
    png=tmp_path/'source.png';Image.new('RGB',(200,100),'blue').save(png)
    with Image.open(BytesIO(source_crop(png,1,(0,0,.5,1)))) as im:assert im.size==(100,100)


def test_line_borders_backgrounds_do_not_merge_circuit_images():
    """Detect separate-line two-column frames and ignore near-white text backgrounds and logos when clustering actual diagram images."""
    from app.paper_structure import page_layout
    pdf=pymupdf.open();page=pdf.new_page(width=600,height=400)
    for x in (40,310,580):page.draw_line((x,40),(x,380))
    page.insert_text((70,25),'Course B')
    page.insert_text((70,65),'Left column first')
    page.insert_text((330,65),'Right column second')
    page.draw_rect((320,80,570,370),color=None,fill=(.988,.988,.988))
    image=BytesIO();Image.new('RGB',(80,60),'black').save(image,format='PNG')
    for rect in ((70,100,150,160),(330,100,410,160),(330,250,410,310)):
        page.insert_image(rect,stream=image.getvalue())
    page.insert_image((20,10,100,30),stream=image.getvalue())
    layout=page_layout(page)
    assert layout['columns']==2
    assert 'Left column first' in page.get_text(clip=pymupdf.Rect(layout['regions'][0]))
    assert 'Right column second' not in page.get_text(clip=pymupdf.Rect(layout['regions'][0]))
    regions=page_regions(page)
    assert len(regions)==3 and all((r[2]-r[0])*(r[3]-r[1])<.2 for r in regions)
    pdf.close()


def test_preservation_hash_and_safe_exam():
    """Keep shared/parent/option figures through leaves, template projections and safe exams, while hiding answers."""
    from app.content import leaves
    from app.study import safe_question
    from app.paper_simulation import source_only,signature
    from app.variant_policy import question_hash
    q=question();q['materials']=[{'kind':'figure','text':'共享图','figures':q['figures'],'complete':True}]
    q['children']=[{**question(),'figures':[]}]
    assert leaves(q)[0]['figures'] and leaves(q)[0]['materials']
    safe=safe_question(q);assert safe['figures'] and safe['materials'] and 'reference_answer' not in safe
    template=source_only(q);assert template['figures'] and template['materials']
    assert 'preview' not in str(template)
    other=deepcopy(q);other['figures'][0]['spec']['points'][1]['x']=2
    assert question_hash(q)!=question_hash(other)
    assert signature([SimpleNamespace(id='q',content=q)])!=signature([SimpleNamespace(id='q',content=other)])


def test_auto_source_binding_and_missing_repair():
    """Only native region candidates enter extraction; missing images remain unresolved, and source identity is server-bound."""
    from app.workflows import finalize_extraction
    q=question();q['figures']=[]
    pages=[{'page':1,'text':'如图，求三角形面积','figure_regions':[[.1,.1,.4,.5]]}]
    output=finalize_extraction(ExtractionDraft(questions=[q]),pages)
    assert output['questions'][0]['figures'][0]['bbox']==(.1,.1,.4,.5) or list(output['questions'][0]['figures'][0]['bbox'])==[.1,.1,.4,.5]
    figure=output['questions'][0]['figures'][0];figure['document_id']='foreign'
    bind_source_figures(output['questions'][0],SimpleNamespace(id='owned',revision=3))
    assert figure['document_id']=='owned' and figure['revision']==3
    broken=finalize_extraction(ExtractionDraft(questions=[q]),[{'page':1,'text':pages[0]['text']}])
    assert not broken['questions'] and broken['unresolved']


@pytest.fixture
def private_store(tmp_path,monkeypatch):
    """Provide isolated SQLite sessions and private originals using tmp_path/monkeypatch; close resources on exit."""
    from app.db import Base
    from app.models import User,Course,Document
    from app import db as db_module
    from app.config import settings
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine);factory=sessionmaker(engine,expire_on_commit=False)
    monkeypatch.setattr(db_module,'SessionLocal',factory);monkeypatch.setattr(settings,'storage',tmp_path)
    Image.new('RGB',(100,100),'white').save(tmp_path/'original.png')
    with factory() as db:
        db.add(User(id='u',email='isolated@example.com',password_hash='unused',preferences={'ai_consent':True,'image_ai_consent':True}))
        db.add(Course(id='c',owner_id='u',name='图题测试'));db.flush()
        db.add(Document(id='d',course_id='c',filename='original.png',storage_key='original.png',sha256='hash',kind='paper',revision=2))
        db.commit()
    yield factory
    engine.dispose()


def test_private_endpoint_version_and_bounds(private_store):
    """Exercise actual HTTP crop authorization, revisions and input validation against private_store without production access."""
    from app.figure_api import router
    from app.db import get_db
    from app.auth import current_user
    app=FastAPI();app.include_router(router)
    def session():
        """Yield an isolated request database session; rollback uncommitted changes on close."""
        with private_store() as db:yield db
    app.dependency_overrides[get_db]=session
    app.dependency_overrides[current_user]=lambda:'u'
    client=TestClient(app)
    response=client.get('/api/v1/figures/source/d/2/1?bbox=0,0,0.5,1')
    assert response.status_code==200 and response.headers['content-type']=='image/jpeg'
    assert 'no-store' in response.headers['cache-control']
    assert client.get('/api/v1/figures/source/d/1/1').status_code==409
    assert client.get('/api/v1/figures/source/d/2/1?bbox=nan,0,1,1').status_code==422
    assert client.get('/api/v1/figures/source/d/2/1?bbox=0,1').status_code==422
    app.dependency_overrides[current_user]=lambda:'other'
    assert client.get('/api/v1/figures/source/d/2/1').status_code==404


def test_model_gets_actual_images_and_consent(private_store,monkeypatch):
    """Resolve source and generated images through private_store; reject lost consent, foreign IDs and stale revisions."""
    from app import vision_recovery,workflows
    monkeypatch.setattr(vision_recovery,'allowed',lambda db,course:True)
    q=question();q['figures']=[QuestionFigure(document_id='d',revision=2).model_dump()]
    images=model_images('c',q)
    assert base64.b64decode(images[0].split(',')[1]).startswith(b'\xff\xd8')
    assert model_images('c',question())[0].startswith('data:image/jpeg;base64,')
    q['figures'][0]['revision']=1
    with pytest.raises(ValueError,match='失效'):model_images('c',q)
    monkeypatch.setattr(vision_recovery,'allowed',lambda db,course:False)
    with pytest.raises(ValueError,match='授权'):model_images('c',question())


def test_generation_and_review_pass_rendered_images(monkeypatch):
    """Verify actual draft/review functions send images to the provider, not only textual descriptions; monkeypatch prevents paid work."""
    from app import workflows
    from app.schemas import AnswerBundle,Review
    calls=[]
    monkeypatch.setattr(workflows,'model_images',lambda course,q:['data:image/jpeg;base64,fixture'])
    def provider(course,purpose,instruction,data,schema,**kwargs):
        """Capture provider inputs course/purpose/instruction/data/schema/kwargs and return a valid fixture without networking."""
        calls.append((purpose,kwargs))
        if schema is Review:return Review(knowledge_match=True,clear_answer=True,supported=True,type_match=True,difficulty_match=True,explanation='通过')
        return AnswerBundle(answer='6',full='面积为6',concise='6',mnemonic='底乘高除二',structure=['求面积'],rubric=[{'point':'面积','score':5}],evidence_ids=['e'])
    monkeypatch.setattr(workflows,'structured',provider)
    state={'course_id':'c','kind':'answer','question':question(),'target_type':'calculation','difficulty':'medium','evidence':[{'id':'e','page':1,'text':'如图'}]}
    state.update(workflows.draft_node(state));state['report']={}
    workflows.review_node(state)
    assert len(calls)==2 and all(c[1]['images'] for c in calls)


def test_complete_variant_graph_with_changed_drawing(monkeypatch):
    """Exercise generation, deterministic checks and rendered-image review with a changed geometry spec; monkeypatch supplies the model only."""
    from app import workflows
    from app.schemas import VariantDraft,VariantReview
    source=question();source['stem']='如图，求三角形周长';source['reference_answer']='12'
    result=question();result['figures'][0]['spec']['points'][1]['x']=4
    result['reference_answer']='8';result['answer_source']={'page':1,'quote':'如图'}
    calls=[]
    monkeypatch.setattr(workflows,'model_images',lambda course,q:['data:image/jpeg;base64,fixture'])
    def provider(course,purpose,instruction,data,schema,**kwargs):
        """Return schema-validated new geometry for generation or independent review; capture purpose/images without calling a provider."""
        calls.append((purpose,kwargs))
        if schema is VariantDraft:return VariantDraft(question=result,evidence_ids=['e'])
        return VariantReview(knowledge_match=True,clear_answer=True,supported=True,type_match=True,difficulty_match=True,novelty_match=True,structure_change='target',explanation='更改目标并重算')
    monkeypatch.setattr(workflows,'structured',provider)
    state={'course_id':'c','kind':'variant','question':source,'target_type':'calculation','difficulty':'medium',
           'generation_spec':{'variation_mode':'consolidation'},'evidence':[{'id':'e','page':1,'text':'如图'}]}
    output=workflows.generation_graph.invoke(state)
    assert output['draft']['question']['figures'][0]['preview'].startswith('data:image/svg+xml;base64,')
    assert output['draft']['question']['figures'][0]['spec']['points'][1]['x']==4
    assert len(calls)==2 and all(c[1]['images'] for c in calls)


def test_source_publication_and_shared_rebind(private_store):
    """Publish source crops in private_store, overriding foreign document/grant identities and preserving computed previews in both document and question."""
    from app.models import Document,Question
    from app.content import publish
    from sqlalchemy import select
    with private_store() as db:
        doc=db.get(Document,'d');doc.pages=[{'page':1,'text':'如图，求三角形面积'}]
        q=question();q['reference_answer']='';q['rubric']=[];q['figures']=[QuestionFigure(document_id='foreign',grant_id='foreign').model_dump()]
        publish(db,doc,{'questions':[q]},True);db.commit()
        stored=db.scalar(select(Question))
        for content in (stored.content,doc.extraction['questions'][0]):
            figure=content['figures'][0]
            assert figure['document_id']=='d' and not figure['grant_id']
            assert '/d/2/1?' in figure['preview']


def test_unrecoverable_visual_candidate_remains_editable():
    """Keep a missing original diagram visible after bounded automatic recovery instead of silently dropping it."""
    from app.recovery_policy import finalize
    q=question();q['figures']=[]
    output=finalize({'questions':[],'unresolved':[{'page':1,'stem':q['stem'],'reason':'题图缺失','candidate':q}]},[{'page':1,'text':q['stem']}])
    assert len(output['unresolved'])==1 and output['repair_summary']['remaining']==1
    group={**q,'stem':'选择题','children':[q]}
    grouped=finalize({'questions':[],'unresolved':[{'page':1,'stem':'选择题','reason':'子题图缺失','candidate':group}]},[{'page':1,'text':'选择题'}])
    assert len(grouped['unresolved'])==1 and grouped['repair_summary']['discarded']==0
    assert '带图题' in grouped['warnings'][-1]


def test_shared_image_live_grant_is_checked(private_store,monkeypatch):
    """Allow only matching live shared grants using private_store; revoked or mismatched grants cannot expose source images."""
    from app import campus_policy
    from app.figure_api import source_image
    from fastapi import HTTPException
    with private_store() as db:
        from app.models import Document
        doc=db.get(Document,'d')
        monkeypatch.setattr(campus_policy,'readable',lambda session,user,grant:(None,doc,None))
        assert source_image('d',2,1,db,'member',grant_id='active').status_code==200
        monkeypatch.setattr(campus_policy,'readable',lambda session,user,grant:(None,SimpleNamespace(id='other'),None))
        with pytest.raises(HTTPException):source_image('d',2,1,db,'member',grant_id='wrong')
