"""Proof instructions and exam furniture cannot become reference solutions or generated answers."""
from copy import deepcopy
import pytest
from app.schemas import Extraction
from app.paper_structure import bind_inline_answers
from app.answer_quality import sanitize,invalid,draft_issue
from app.workflows import model_context,validate_node
from test_api import clients,drain


def test_proof_command_at_page_end_is_not_answer():
    """A proof prompt followed by a footer and a fresh page header is not an adjacent solution."""
    stem='设向量组线性无关，证明：向量组 beta 线性无关。'
    text=stem+'\n[页脚] 第（2）页 共（3）页'
    pages=[{'page':1,'text':text,'layout':{}},{'page':2,'text':'测试大学\n2018~2019学年 试卷\n专业班级：测试\n本题得分 [得分框]\n1. 下一题','layout':{}}]
    parsed=Extraction(questions=[{'type':'proof','stem':stem,'source':{'page':1,'quote':'设向量组线性无关，'}}])
    bind_inline_answers(parsed,pages)
    assert not parsed.questions[0].reference_answer
    # The same contaminated literal text may already have been saved by an older extractor.
    q=parsed.questions[0].model_dump()
    q.update(reference_answer='证明：向量组 beta 线性无关。\n'+pages[1]['text'],answer_source={'page':1,'quote':'证明'})
    original=deepcopy(q)
    fixed=sanitize(q)
    assert fixed['reference_answer']=='' and fixed['reference_answer_issue'] and q==original
    assert fixed['stem']==stem and fixed['source']==q['source']


def test_real_proof_survives_and_footer_is_not_appended():
    """Literal reasoning is retained, while a trailing exam footer is excluded from the source-bound answer."""
    stem='证明向量组 beta 线性无关。'
    pages=[{'page':1,'text':stem+'\n证明：设系数满足齐次等式，由已知线性无关得系数均为零，所以结论成立。\n[页脚] 第2页 共3页','layout':{}}]
    parsed=Extraction(questions=[{'type':'proof','stem':stem,'source':{'page':1,'quote':stem}}])
    bind_inline_answers(parsed,pages)
    assert '系数均为零' in parsed.questions[0].reference_answer
    assert '页脚' not in parsed.questions[0].reference_answer
    assert not invalid(parsed.questions[0].reference_answer,stem)
    assert invalid('证明：',stem)
    continuation=[{'page':1,'text':stem+'\n证明：','layout':{}},
        {'page':2,'text':'由条件推出系数均为零，故线性无关。','layout':{}}]
    other=Extraction(questions=[{'type':'proof','stem':stem,'source':{'page':1,'quote':stem}}])
    bind_inline_answers(other,continuation)
    assert '系数均为零' in other.questions[0].reference_answer


def test_generation_rejects_metadata_and_refreshes_semantic_policy():
    """Even saved drafts cannot publish a repeated task or hidden rubric furniture; model inputs exclude polluted reference answers and use a new cache policy."""
    q={'type':'proof','stem':'证明：向量组 beta 线性无关。','source':{'page':1,'quote':'向量组'},
        'reference_answer':'证明：向量组 beta 线性无关。\n本题得分 [框]','answer_source':{'page':1,'quote':'本题得分'}}
    context=model_context({'kind':'answer','question':q,'evidence':[]})
    assert context['answer_policy']=='answer-tutor-v2' and not context['question'].get('reference_answer')
    bundle={'full':'证明：向量组 beta 线性无关。'}
    with pytest.raises(ValueError,match='重复'):
        validate_node({'kind':'answer','question':q,'draft':bundle,'evidence':[]})
    assert draft_issue({'full':'设线性组合为零，由已知得系数均为零。','rubric':[{'point':'本题得分 [框]'}]},q['stem'])
    assert not draft_issue({'full':'设线性组合为零，由已知得系数均为零。'},q['stem'])
    original={**q,'reference_answer':'证明：设线性组合为零，由已知得系数均为零。'}
    assert sanitize(original)['reference_answer']==original['reference_answer']


def test_bad_proof_generation_fails_then_clean_retry_publishes(clients,monkeypatch):
    """Use actual private jobs with a controlled model: reject page furniture, then publish real reasoning on explicit retry; no external requests occur."""
    from test_course_material_feedback import material
    from test_automatic_preparation import authorize
    from app import workflows
    from app.schemas import AnswerBundle,Review
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'证明答案边界验收'}).json()
    base='/api/v1/courses/'+course['id']
    stem='设向量非零，证明：该向量构成的单向量组线性无关。'
    material(a,base,'proof.pdf',[{'page':1,'text':stem+'\n本题得分 [框]','method':'manual'}],
        {'questions':[{'type':'proof','stem':stem,'source':{'page':1,'quote':stem}}]},confirmed=True)
    authorize(a,monkeypatch)
    calls=[]
    def model(course_id,purpose,instruction,data,schema):
        """Return one deliberately polluted answer, then a valid derivation/review for schema; record semantic policy and make no network calls."""
        assert data['answer_policy']=='answer-tutor-v2'
        if schema is AnswerBundle:
            calls.append('answer')
            text='本题得分 [框]' if len(calls)==1 else '设系数 c 满足 cα=0。因向量 α 非零，至少一个分量非零，故 c=0，单向量组线性无关。'
            return AnswerBundle(full=text,answer='线性无关',concise='非零向量的零线性组合系数只能为零。',mnemonic='非零向量',structure=['设零组合','推得系数为零'],evidence_ids=[data['evidence'][0]['id']])
        return Review(knowledge_match=True,clear_answer=True,supported=True,type_match=True,difficulty_match=True,explanation='推导完整')
    monkeypatch.setattr(workflows,'structured',model)
    q=a.get(base+'/questions').json()[0]
    created=a.post(base+'/generate',json={'question_id':q['id'],'kind':'answer','type':'proof','difficulty':'medium'})
    assert created.status_code==202,created.text
    drain()
    failed=next(j for j in a.get(base+'/jobs').json() if j['id']==created.json()['job_id'])
    assert failed['state']=='failed' and '页眉' in failed['error']
    assert not a.get(base+'/questions').json()[0]['content'].get('answer_bundle')
    retry=a.post(base+'/jobs/'+failed['id']+'/retry',json={})
    assert retry.status_code==202,retry.text
    drain()
    assert '因向量' in a.get(base+'/questions').json()[0]['content']['answer_bundle']['full']
    assert b.get(base+'/questions').status_code==404
