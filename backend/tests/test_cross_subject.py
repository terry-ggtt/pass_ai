"""Cross-subject contracts with synthetic reading/group fixtures; no external model calls."""
from copy import deepcopy
import pytest
from app.schemas import ExamQuestion,ExtractionDraft,IndependentSolution,VariantReview
from app.workflows import finalize_extraction,validate_node,review_node
from app.assessment import validate_variant
from app.variant_policy import question_hash,variation_issue
from app.math_checks import verify
from app.answer_allocation import normalize
from app.extraction_tasks import merge_outputs
from app.paper_structure import section_headings
from test_api import clients


def question(stem='计算 2+3',answer='5'):
    """Build a complete synthetic single question from stem and answer for deterministic tests."""
    return ExamQuestion(type='fill',stem=stem,knowledge=['理解'],score=2,
        source={'page':1,'quote':'原文'},answer_source={'page':1,'quote':'原文'},
        reference_answer=answer,rubric=[{'point':'推理与结论','score':2}]).model_dump()


def group():
    """Return a two-leaf reading fixture with one shared passage and valid score totals."""
    q=question('阅读以下材料并回答问题','1. 5；2. 7')
    q.update(type='short',score=4,rubric=[{'point':'综合评分','score':4}],children=[question(),question('计算 3+4','7')],
        materials=[{'kind':'text','text':'原文','sources':[{'page':1,'quote':'原文'}],'complete':True}])
    return q


def test_old_question_defaults_and_group_roundtrip():
    """Preserve legacy singles and shared materials through the public schema."""
    assert ExamQuestion.model_validate(question()).materials==[]
    assert ExamQuestion.model_validate(group()).model_dump()['materials'][0]['text']=='原文'
    validate_variant(group(),{'organization':'group','leaf_count':2})


@pytest.mark.parametrize('change',['answer','score','materials','count'])
def test_incomplete_group_rejected(change):
    """Reject missing answers, invalid totals, incomplete material and lost leaves selected by change."""
    q=group();spec={'organization':'group','leaf_count':2}
    if change=='answer':q['children'][0]['reference_answer']=''
    if change=='score':q['children'][0]['score']=3
    if change=='materials':q['materials'][0]['complete']=False
    if change=='count':spec['leaf_count']=3
    with pytest.raises(ValueError):validate_variant(q,spec)


def test_material_sources_and_incomplete_preserved_for_repair():
    """Unlocatable cross-page material remains an unresolved candidate instead of a trusted question."""
    q=group();q['materials'][0]['sources'][0]['page']=2
    output=finalize_extraction(ExtractionDraft(questions=[q]),[{'page':1,'text':'原文'}])
    assert not output['questions'] and output['unresolved'][0]['candidate']['materials']


def test_group_hash_includes_children_and_material():
    """Do not collapse distinct child tasks or changed shared passages under the same parent stem."""
    old=group();new=deepcopy(old);new['children'][0]['stem']='计算 2+4'
    assert question_hash(old)!=question_hash(new)
    assert not variation_issue(old,new,mode='structure')
    assert variation_issue(old,deepcopy(old))
    new=deepcopy(old);new['materials'][0]['text']='另一篇材料'
    assert question_hash(old)!=question_hash(new)


def test_group_verification_never_certifies_shared_context():
    """Expose local child failures while keeping group-level semantic verification pending."""
    q=group();assert verify(q)['status']=='review_required'
    q['children'][0]['reference_answer']='9'
    assert verify(q)['status']=='failed'


def test_child_rubrics_are_not_synthesized():
    """Missing model-provided child scoring points cannot be replaced by generic fallback text."""
    q=group();q['children'][0]['rubric']=[]
    with pytest.raises(ValueError,match='评分点'):normalize({'question':q},q,'variant')


def test_overlap_conflict_keeps_both_candidates():
    """Conflicting duplicate identities move out of statistics without losing either partial tree."""
    a=group();a['number']='1';b=deepcopy(a);b['children'][1]['stem']='计算 4+5'
    result=merge_outputs([{'questions':[a]},{'questions':[b]}],[{'page':1,'text':'原文'}])
    assert not result['questions'] and len(result['unresolved'])==2


def test_english_and_chinese_sections():
    """Recognize distinct section identities without interpreting ordinary passage text as numbering."""
    assert [s[1] for s in section_headings('Part A\n1. Read\nSection II\n2. Answer\n三、计算')]==['Part A','Section II','三']


def test_generation_checks_child_provenance():
    """Reject a generated leaf whose supporting quote is not in authorized evidence."""
    q=group();q['children'][0]['source']['quote']='虚构'
    state={'course_id':'unit','kind':'variant','question':question('原题'), 'target_type':'short','difficulty':'medium',
        'draft':{'question':q,'evidence_ids':['e']},'evidence':[{'id':'e','page':1,'text':'原文'}],
        'generation_spec':{'organization':'group','leaf_count':2,'variation_mode':'consolidation'}}
    with pytest.raises(ValueError,match='依据不能定位'):validate_node(state)


def test_blind_solver_does_not_receive_generated_answers(monkeypatch):
    """Mock both calls; assert solver cannot see draft answers/rubrics and reviewer sees independent results."""
    calls=[]
    def model(course,purpose,instruction,payload,schema):
        """Return controlled outputs for course/purpose/instruction/payload/schema; capture calls without networking."""
        calls.append((purpose,payload))
        if schema is IndependentSolution:
            assert 'reference_answer' not in payload['question']
            assert 'reference_answer' not in payload['question']['children'][0]
            return IndependentSolution(solvable=True,answers=['5','7'],reasoning='逐题计算')
        assert 'independent_solution' in payload
        return VariantReview(knowledge_match=True,clear_answer=True,supported=True,type_match=True,
            difficulty_match=True,novelty_match=True,explanation='核对完成',structure_change='context')
    monkeypatch.setattr('app.workflows.structured',model)
    state={'course_id':'unit','kind':'variant','question':group(),'draft':{'question':group(),'evidence_ids':['e']},
        'evidence':[],'report':{},'generation_spec':{'version':'cross-subject-v1','variation_mode':'consolidation'}}
    report=review_node(state)['report']
    assert len(calls)==2 and report['review']['independent_solution']['answers']==['5','7']


def test_group_worker_publish_and_edit_boundary(clients,monkeypatch):
    """Run the real owned queue with mocked models; publish a group and reject a wrong edited child on confirmation."""
    from app.schemas import VariantDraft
    from test_course_material_feedback import material
    from test_automatic_preparation import authorize
    from test_api import drain
    a,_=clients
    course=a.post('/api/v1/courses',json={'name':'跨学科题组回归'}).json()
    base='/api/v1/courses/'+course['id']
    material(a,base,'reading.pdf',[{'page':1,'text':'原文','method':'manual'}],{'questions':[group()]},confirmed=True)
    authorize(a,monkeypatch)
    def model(course_id,purpose,instruction,data,schema):
        """Return schema-specific fixture for the given call; inputs are inspected without external access."""
        if schema is VariantDraft:
            q=group();q['stem']='阅读材料后分别完成两个计算任务'
            assert data['generation_spec']['organization']=='group'
            return VariantDraft(question=q,evidence_ids=[data['evidence'][0]['id']])
        if schema is IndependentSolution:
            return IndependentSolution(solvable=True,answers=['5','7'],reasoning='分别计算')
        return VariantReview(knowledge_match=True,clear_answer=True,supported=True,type_match=True,
            difficulty_match=True,novelty_match=True,explanation='受控回归',structure_change='context')
    monkeypatch.setattr('app.workflows.structured',model)
    source=a.get(base+'/questions').json()[0]
    started=a.post(base+'/generate',json={'question_id':source['id'],'type':'short','difficulty':'medium'})
    assert started.status_code==202,started.text
    drain()
    rows=a.get(base+'/questions').json()
    generated=next((q for q in rows if q['origin']=='generated'),None)
    assert generated,a.get(base+'/jobs').json()
    assert len(generated['content']['children'])==2
    assert generated['content']['validation']['status']=='review_required'
    bad=deepcopy(generated['content']);bad['children'][0]['reference_answer']='9'
    assert a.put(base+'/questions/'+generated['id'],json={'content':bad,'confirm':True}).status_code==422
    good=a.put(base+'/questions/'+generated['id'],json={'content':generated['content'],'confirm':True})
    assert good.status_code==200,good.text
    assert good.json()['content']['validation']['status']=='review_required'
