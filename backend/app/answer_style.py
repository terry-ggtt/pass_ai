"""Private course-local answer exemplars, used as formatting guidance rather than school-wide ground truth."""
import re
from sqlalchemy import select
from .models import Document
from .content import leaves


def profile(db,course):
    """Return bounded course-local answer examples and explainable style hints from live uploads; no cross-user/school inference or model call."""
    examples=[]
    from .answer_quality import invalid
    for doc in db.scalars(select(Document).where(Document.course_id==course.id,Document.state!='deleted')
            .order_by(Document.confirmed.desc(),Document.created_at.desc())):
        if (doc.teacher and course.teacher and doc.teacher!=course.teacher) or (
                doc.syllabus_version and course.syllabus_version and doc.syllabus_version!=course.syllabus_version):
            continue
        before=len(examples)
        for root in doc.extraction.get('questions',[]):
            for question in leaves(root):
                if question.get('reference_answer') and question.get('answer_source') and not invalid(question['reference_answer'],question['stem']):
                    examples.append({'document_id':doc.id,'revision':doc.revision,'filename':doc.filename,
                        'source':question['answer_source'],'text':question['reference_answer'][:1800],
                        'confirmed':doc.confirmed,'kind':'reference_answer'})
        for fragment in doc.extraction.get('answer_fragments',[]):
            examples.append({'document_id':doc.id,'revision':doc.revision,'filename':doc.filename,
                'source':fragment['source'],'text':fragment['text'][:1800],'confirmed':doc.confirmed,'kind':'answer_fragment'})
        if (doc.kind=='reference_answer' or re.search(r'答案|解答',doc.filename)) and not any(e['document_id']==doc.id for e in examples):
            selected=sorted(doc.pages,key=lambda p:bool(re.search(r'解[：:]|答[：:]|评分|证明',p['text'])),reverse=True)[:2]
            for page in selected:
                if page['text'].strip():
                    examples.append({'document_id':doc.id,'revision':doc.revision,'filename':doc.filename,
                        'source':{'page':page['page'],'quote':page['text'][:80]},'text':page['text'][:1800],
                        'confirmed':doc.confirmed,'kind':'unstructured_answer'})
        examples=[e for e in examples if not invalid(e['text'])]
        examples=examples[:before]+examples[before:before+2]
        for example in examples[before:]:
            example['automatic']=doc.extraction.get('verification',{}).get('mode')=='automatic'
        if len(examples)>=6:
            break
    examples=examples[:6]
    text='\n'.join(e['text'] for e in examples)
    hints=[]
    if re.search(r'解[：:]|证明|由.*得|因此|所以',text):
        hints.append('采用解/证明、条件与公式、推导、结论的步骤组织')
    if re.search(r'分|评分|得分',text):
        hints.append('参考样例的分步表达；原文没有明确分配时不得编造官方评分细则')
    if re.search(r'\d[.、）)]|①|②',text):
        hints.append('参考样例的编号和分点表达')
    return {'scope':'current_course','examples':examples,'hints':hints,'source_count':len({e['document_id'] for e in examples}),
        'notice':'仅参考当前课程上传答案的表达与解题策略，不代表学校官方统一标准；内容和计算仍须独立核验。',
        'status':'available' if examples else 'insufficient'}
