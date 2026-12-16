"""Routing checks do not use external models; integration exercises real task persistence."""
from copy import deepcopy
from app.page_routing import assess_page,build_plan,choose_transcript,text_fingerprint
from test_api import clients,drain


def page(number=1,**updates):
    """Return clean synthetic page number with optional updates for deterministic routing checks."""
    return {'page':number,'text':'这是课程资料，介绍线性代数的基本概念以及学习要求。','method':'pdf_text','layout':{},**updates}


def test_footer_anchor_does_not_reject_recovered_exam():
    """Corrupted source's footer variant must not veto readable recovered formulas and questions."""
    from app.page_routing import evaluate_transcript
    source=page(text='λ\n\uf8eb\uf8ec\uf8ed\n'*30+'[该项由出卷人填写]',quality_features={'rotation':90})
    candidate='设矩阵 $A$ 的特征值为 $\\lambda$，证明其平方矩阵的特征值为 $\\lambda^2$。\n[该页由出卷人填写]'
    assert evaluate_transcript(source,candidate)['accepted']
    selected=choose_transcript({**source,'routing':{'candidate_text':candidate}},candidate,1,'fixture','sha','time')
    assert 'candidate_text' not in selected['routing']


def test_corrupt_anchors_are_soft_but_reliable_body_anchors_are_enforced():
    """Anchor loss warns on damaged sources, rejects unrelated output only with multiple reliable body anchors; whitespace is normalized."""
    from app.page_routing import evaluate_transcript
    source=page(text='根据矩阵相似变换的定义计算。\n根据线性方程组解的结构证明。')
    candidate='这是一段完全无关的课程说明，用来验证正文锚点。'
    assert not evaluate_transcript(source,candidate)['accepted']
    risky={**source,'quality_features':{'rotation':90}}
    verdict=evaluate_transcript(risky,candidate)
    assert verdict['accepted'] and verdict['warnings']==['source_anchors_missing']
    assert evaluate_transcript(source,'根据 矩阵 相似变换 的定义计算。根据线性方程组解的结构证明。')['accepted']


def test_quality_routes_clean_bad_and_answer_sheet():
    """Clean text skips vision; hidden-font and rotated pages upgrade; empty answer sheets skip."""
    assert assess_page(page())['decision']=='text'
    assert 'private_font_symbols' in assess_page(page(text='矩阵\uf8eb\uf8ec\uf8ed'))['reasons']
    assert assess_page(page(quality_features={'rotation':90}))['decision']=='vision'
    assert assess_page(page(text='',layout={'role':'answer_sheet'}))['decision']=='text'
    assert assess_page(page(text='',quality_features={'blank':True}))['decision']=='text'


def test_budget_selects_late_bad_page_and_shadow_retains_legacy_order():
    """Limited active budget favors high risk late pages; shadow records advice but selects legacy first pages."""
    pages=[page(1),page(2,text=''),page(3,text='错误\ufffd'*10)]
    plan=build_plan(pages,1,1,True)
    assert plan['targets']==[3]
    assert plan['pages'][1]['status']=='deferred_budget'
    assert build_plan(pages,1,1,True,'shadow')['targets']==[1]
    denied=build_plan(pages,1,1,False)
    assert not denied['targets'] and denied['pages'][2]['status']=='blocked_capability_or_consent'


def test_rejected_candidate_never_replaces_source_and_can_be_inspected():
    """Unreadable transcript preserves original authoritative text, records rejection and bounds candidate text."""
    source=page()
    selected=choose_transcript(source,'[无法辨认]',1,'fixture','sha','time')
    assert selected['text']==source['text'] and 'routing' not in source
    assert selected['routing']['status']=='rejected'
    assert selected['routing']['candidate_text']=='[无法辨认]'
    assert not build_plan([selected],1,1,True,force=True)['targets']


def test_accepted_candidate_keeps_original_and_changes_checkpoint_identity():
    """Good transcript retains prior evidence and changes input identity only when authoritative text changes."""
    source=page(text='乱码')
    selected=choose_transcript(source,'一加一等于多少？A. 一 B. 二。',1,'fixture','sha','time')
    assert selected['method']=='ai_vision' and selected['original_text']=='乱码'
    assert text_fingerprint([source])!=text_fingerprint([selected])
    copied=deepcopy(selected);copied['routing']['status']='queued'
    assert text_fingerprint([copied])==text_fingerprint([selected])


def test_extraction_does_not_send_candidates_or_diagnostics(monkeypatch):
    """Rejected candidates and internal routing metadata never reach extraction model payloads; monkeypatch captures requests."""
    from app import workflows
    from app.schemas import ExtractionDraft
    def capture(course_id,purpose,instruction,data,schema):
        """Inspect data for model request parameters; return empty extraction without external effects."""
        assert set(data['pages'][0])=={'page','text','method','layout'}
        return ExtractionDraft()
    monkeypatch.setattr(workflows,'structured',capture)
    workflows.extract('fixture',{'pages':[page(routing={'candidate_text':'不可发送'},quality_features={},vision={})]})


def test_durable_page_failure_continues_and_retry_only_failed_page(clients,monkeypatch):
    """Real DB tasks keep later successes after one page fails; authorized retry replays only failed page, never paid providers."""
    from sqlalchemy import select
    from app.db import SessionLocal
    from app.models import Document,Job
    from app.config import settings
    from app import vision_recovery,extraction_tasks
    from app.schemas import Extraction
    from test_course_material_feedback import material
    from test_automatic_preparation import authorize
    a,_=clients
    course=a.post('/api/v1/courses',json={'name':'按页路由恢复'}).json()
    base='/api/v1/courses/'+course['id']
    doc=material(a,base,'routing.pdf',[page(1,text='乱码'),page(2,text='乱码')],{})
    authorize(a,monkeypatch,image=True)
    monkeypatch.setattr(settings,'llm_base','https://api.deepseek.com')
    monkeypatch.setattr(settings,'llm_model','deepseek-flash')
    seen=[];failing=[True]
    def read(course_id,path,page_number):
        """Return fixture transcription for course/path/page; fail first page once without external calls."""
        seen.append(page_number)
        if page_number==1 and failing[0]:raise ValueError('fixture timeout')
        return vision_recovery.Transcript(page=page_number,text='课程资料包含线性代数基础概念以及学习要求。')
    def extract(course_id,document):
        """Return empty valid fixture for course/document; routing test does not invoke a model."""
        return Extraction().model_dump()
    monkeypatch.setattr(vision_recovery,'read_page',read)
    monkeypatch.setattr(extraction_tasks,'extract',extract)
    with SessionLocal() as db:
        from app.models import Course
        d=db.get(Document,doc['id']);c=db.get(Course,course['id'])
        task=vision_recovery.queue(db,c,d,initial=True);ident=task.id
        db.commit()
    drain()
    with SessionLocal() as db:
        task=db.get(Job,ident);d=db.get(Document,doc['id'])
        assert task.state=='failed' and task.result['failed_pages']==[1]
        assert d.pages[0]['text']=='乱码' and d.pages[1]['method']=='ai_vision'
    failing[0]=False
    response=a.post(base+'/jobs/'+ident+'/retry',json={})
    assert response.status_code==202,response.text
    drain()
    assert seen==[1,2,1]
    with SessionLocal() as db:
        assert db.get(Job,response.json()['job_id']).state=='succeeded'
        assert all(p['method']=='ai_vision' for p in db.get(Document,doc['id']).pages)


def test_clean_native_pdf_skips_vision_and_denied_risk_is_visible(clients,monkeypatch):
    """Persist skipped clean pages and blocked risky pages without creating vision tasks or changing revision."""
    from app.db import SessionLocal
    from app.models import Document,Course
    from app import vision_recovery
    from test_course_material_feedback import material
    a,_=clients
    c=a.post('/api/v1/courses',json={'name':'低成本路由'}).json();base='/api/v1/courses/'+c['id']
    d=material(a,base,'clean.pdf',[page()],{})
    monkeypatch.setattr(vision_recovery,'allowed',lambda db,course:True)
    with SessionLocal() as db:
        doc=db.get(Document,d['id']);course=db.get(Course,c['id'])
        assert vision_recovery.queue(db,course,doc,initial=True) is None
        assert doc.pages[0]['routing']['status']=='skipped'
        doc.pages=[page(text='乱码')]
        monkeypatch.setattr(vision_recovery,'allowed',lambda db,course:False)
        assert vision_recovery.queue(db,course,doc,initial=True) is None
        assert doc.pages[0]['routing']['status']=='blocked_capability_or_consent'
        assert doc.revision==d['revision']
        db.rollback()


def test_blank_page_does_not_trigger_ocr(tmp_path,monkeypatch):
    """Synthetic PDF in tmp_path retains blank page without OCR; monkeypatch forbids invoking recognition."""
    import pymupdf
    from app import parsing
    pdf=pymupdf.open();pdf.new_page();pdf.new_page().insert_text((60,60),'A normal course page with enough reliable native text.')
    path=tmp_path/'blank-and-text.pdf';pdf.save(path);pdf.close()
    def unexpected(data):
        """Reject image data if OCR is unexpectedly called; no result should be returned."""
        raise AssertionError('blank page must not invoke OCR')
    monkeypatch.setattr(parsing,'ocr_text',unexpected)
    pages,_=parsing.parse(path)
    assert pages[0]['quality_features']['blank'] and not build_plan(pages,1,6,True)['targets']


def test_same_revision_text_change_blocks_inflight_extraction(clients,monkeypatch):
    """Change selected text in DB during a model fixture; old extraction must fail without publishing its result."""
    from app.db import SessionLocal
    from app.models import Document,Job
    from app.jobs import enqueue
    from app import extraction_tasks
    from app.schemas import Extraction
    from test_course_material_feedback import material
    a,_=clients
    c=a.post('/api/v1/courses',json={'name':'文本版本保护'}).json();base='/api/v1/courses/'+c['id']
    d=material(a,base,'fingerprint.pdf',[page()],{})
    def changed(course_id,document):
        """Mutate fixture source for course/document without revision bump, then return obsolete extraction."""
        with SessionLocal() as db:
            row=db.get(Document,d['id']);row.pages=[page(text='已经选择新的转写正文，旧任务不得覆盖。')];db.commit()
        return Extraction().model_dump()
    monkeypatch.setattr(extraction_tasks,'extract',changed)
    with SessionLocal() as db:
        task=enqueue(db,c['id'],'extract',d['id'],{'revision':d['revision']});ident=task.id;db.commit()
    drain()
    with SessionLocal() as db:
        task=db.get(Job,ident)
        assert task.state=='failed' and '页文本已变化' in task.error
