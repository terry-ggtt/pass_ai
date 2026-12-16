"""Business invariants: provenance, conservation, deduplication and cross-version statistics."""
from copy import deepcopy
from pathlib import Path
import pytest
from app.analysis import calculate
from app.schemas import Weights, ExamQuestion, Extraction
from app.workflows import check_extraction,validate_node
from app.parsing import parse, validate_file


def question():
    """Return a valid self-authored fixture question with exact source/answer evidence."""
    return {'year':2024,'type':'short','stem':'说明导数定义','score':10,'knowledge':['导数'],
        'source':{'page':1,'quote':'导数'},'reference_answer':'切线斜率','answer_source':{'page':1,'quote':'切线斜率'},
        'rubric':[{'point':'定义','score':10,'evidence':'导数'}],'children':[],'options':{},'difficulty':'medium'}


def test_priority_deduplicates_and_allocates():
    """Verify duplicate paper IDs do not inflate samples and two knowledge labels share scores equally."""
    q=question()
    q['knowledge']=['导数','极限']
    doc={'id':'d','sha256':'hash','paper_key':'2024-A','kind':'paper','complete':True,'year':2024,
         'teacher':'t','syllabus_version':'v','trust':1,'total_score':10,'revision':1,'filename':'a.pdf',
         'extraction':{'questions':[q]},'pages':[]}
    duplicate={**doc,'id':'duplicate','sha256':'different-scan'}
    result=calculate({'teacher':'t','syllabus_version':'v','exam_date':'2025-01-01'},[doc,duplicate],
        [{'id':'k1','name':'导数'},{'id':'k2','name':'极限'}],Weights())
    assert result['sample_count']==1
    for row in result['rows']:
        assert row['components']['F']==1
        assert row['components']['S']==.5
        assert row['components']['T'] is None
        assert row['limited']
    doc['syllabus_version']='old'
    assert calculate({'syllabus_version':'v'},[doc],[],Weights())['sample_count']==0


def test_missing_scores_not_zero_and_tree_conservation():
    """Reject broken subquestion totals and fabricated quotes; missing scores do not become zero facts."""
    q=question()
    q['children']=[{**question(),'score':5,'rubric':[]}]
    with pytest.raises(ValueError):
        ExamQuestion.model_validate(q)
    with pytest.raises(ValueError):
        check_extraction(Extraction(questions=[ExamQuestion.model_validate(question())]),[{'page':1,'text':'没有任何引用内容'}])
    with pytest.raises(ValueError):
        Weights(F=1)
    with pytest.raises(ValueError,match='单题'):
        validate_node({'kind':'variant','draft':{'question':{**question(),'children':[question()]},'evidence_ids':['e']},
            'evidence':[{'id':'e','page':1,'text':'导数'}],'question':question(),'target_type':'short','difficulty':'medium'})


def test_all_priority_components_have_explainable_contributions():
    """Verify all five formulas, contribution sum and an explicit teacher exclusion on known three-year data."""
    docs=[]
    for year in (2023,2024,2025):
        focus={**question(),'score':2,'rubric':[{'point':'定义','score':2}],'knowledge':['导数']}
        other={**question(),'score':8,'rubric':[{'point':'其他','score':8}],'knowledge':[]}
        docs.append({'id':str(year),'sha256':str(year),'paper_key':str(year),'kind':'paper','complete':True,
            'year':year,'teacher':'t','syllabus_version':'v','trust':1,'total_score':10,'revision':1,
            'filename':str(year)+'.pdf','extraction':{'questions':[focus,other]},'pages':[]})
    signal={'knowledge':'导数','level':'key','source':{'page':1,'quote':'导数'}}
    teacher={'id':'teacher','sha256':'teacher','kind':'teacher_focus','complete':True,'year':None,
        'teacher':'t','syllabus_version':'v','trust':1,'revision':1,'filename':'teacher.pdf',
        'extraction':{'signals':[signal]},'pages':[{'page':1,'text':'导数重点'}]}
    slides={**teacher,'id':'slides','kind':'slides','filename':'slides.pptx',
        'pages':[{'page':i+1,'text':'课程内容 '+str(i)} for i in range(10)]}
    result=calculate({'teacher':'t','syllabus_version':'v','exam_date':'2026-12-01'},[*docs,teacher,slides],[{'id':'k','name':'导数'}],Weights())
    row=result['rows'][0]
    assert row['components']==pytest.approx({'F':1,'S':.2,'T':1/3,'E':.7,'P':1})
    assert row['score']==pytest.approx(63.33333333)
    assert sum(row['contributions'].values())==pytest.approx(row['score'])
    excluded=deepcopy(teacher)
    excluded['extraction']['signals'][0]['level']='excluded'
    row=calculate({'teacher':'t','syllabus_version':'v','exam_date':'2026-12-01'},[*docs,excluded,slides],[{'id':'k','name':'导数'}],Weights())['rows'][0]
    assert row['excluded'] and row['priority']=='明确不考'


@pytest.mark.parametrize('filename',['calculus-2023.pdf','derivatives.pptx','teacher-focus.docx','ocr-notes.png','scanned-notes.pdf'])
def test_actual_file_parsers(filename):
    """Parse each actual fixture format including local OCR; require source page numbers and relevant text."""
    path=Path('samples/calculus')/filename
    pages,warnings=parse(path)
    assert pages[0]['page']==1
    assert '导数' in ''.join(p['text'] for p in pages)
    if filename.endswith('.docx'):
        assert warnings


def test_signature_rejection():
    """Reject executable/text content disguised as PDF or Office container."""
    with pytest.raises(ValueError):
        validate_file('test.pdf',b'MZ executable')
    with pytest.raises(ValueError):
        validate_file('test.docx',b'not a zip')


def test_objective_answer_normalization():
    """Choice label punctuation and boolean aliases match without accepting arbitrary prose prefixes."""
    from app.jobs import normalize_objective
    q={'type':'choice','options':{'A':'x','B':'2x'}}
    assert normalize_objective(q,'B. 2x')==normalize_objective(q,'b')
    assert normalize_objective(q,'Because')!='B'
    assert normalize_objective({'type':'true_false'},'正确')=='true'


@pytest.mark.parametrize('filename',['mit-calculus-2005-exam.pdf','mit-calculus-2006-exam.pdf','mit-calculus-2010-exam.pdf'])
def test_real_mit_course_documents(filename):
    """Parse genuine downloaded university exam PDFs without substituting the parser or treating them as Chinese fixtures."""
    pages,warnings=parse(Path('samples/mit-ocw')/filename)
    assert len(pages)>=1
    assert any('derivative' in p['text'].lower() for p in pages)
