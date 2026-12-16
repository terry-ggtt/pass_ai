"""Publication, canonical knowledge mappings and immutable source revisions."""
from sqlalchemy import select, delete
from .models import Document, Revision, Question, QuestionKnowledge, KnowledgePoint, uid
from .schemas import ExamQuestion, Extraction
from .workflows import check_extraction


def leaves(question: dict) -> list[dict]:
    """Return leaf questions with inherited year and parent stem context; never double-count parent scores."""
    if not question.get('children'):
        return [question]
    result=[]
    for child in question['children']:
        merged={**child,'figures':[*[f for f in question.get('figures',[]) if not f.get('option')],*child.get('figures',[])],'materials':[*question.get('materials',[]),*child.get('materials',[])],'year':child.get('year') or question.get('year'), 'stem':question['stem']+'\n'+child['stem']}
        result.extend(leaves(merged))
    return result


def knowledge_names(question: dict) -> list[str]:
    """Return unique nonempty canonical labels across leaves of a question tree."""
    return sorted({name.strip() for leaf in leaves(question) for name in leaf.get('knowledge',[]) if name.strip()})


def knowledge_get(db, course_id: str, name: str) -> KnowledgePoint:
    """Resolve exact canonical/alias name within course or create one; caller owns the course lock."""
    for point in db.scalars(select(KnowledgePoint).where(KnowledgePoint.course_id==course_id)):
        if name==point.name or name in point.aliases:
            return point
    point=KnowledgePoint(course_id=course_id,name=name)
    db.add(point)
    db.flush()
    return point


def remap(db, question: Question):
    """Replace question mappings from validated content within the same course; returns nothing."""
    names=knowledge_names(question.content)
    points={knowledge_get(db,question.course_id,name).id for name in names}
    db.execute(delete(QuestionKnowledge).where(QuestionKnowledge.question_id==question.id))
    for point_id in points:
        db.add(QuestionKnowledge(question_id=question.id,knowledge_id=point_id,allocation=1/len(points)))


def publish(db, document: Document, extraction: dict, confirmed: bool):
    """Upsert extracted question candidates by ordinal; preserve historical exam snapshots; validates all quotes."""
    from .figures import bind_source_figures
    from copy import deepcopy
    extraction=deepcopy(extraction)
    for question in extraction.get('questions',[]):bind_source_figures(question,document)
    parsed=Extraction.model_validate(extraction)
    document.extraction={**extraction,'questions':[q.model_dump() for q in parsed.questions]}
    check_extraction(parsed,document.pages)
    existing={q.ordinal:q for q in db.scalars(select(Question).where(Question.document_id==document.id))}
    for index,question in enumerate(parsed.questions):
        row=existing.pop(index,None)
        if not row:
            row=Question(id=uid(),course_id=document.course_id,document_id=document.id,ordinal=index)
            db.add(row)
        linked=row.content.get('linked_reference') if row.content and row.content.get('stem')==question.stem else None
        row.content={**question.model_dump(),**({'linked_reference':linked} if linked else {})}
        if parsed.verification:
            row.content['_verification']=parsed.verification
        row.confirmed=confirmed
        db.flush()
        remap(db,row)
    for row in existing.values():
        # Retain referenced question IDs for historical wrong-question/exam records.
        row.confirmed=False
    for signal in parsed.signals:
        knowledge_get(db,document.course_id,signal.knowledge)
    for fragment in parsed.answer_fragments:
        for name in fragment.knowledge:
            knowledge_get(db,document.course_id,name)


def snapshot(db, document: Document):
    """Store immutable current document revision; caller commits with the correction/publication transaction."""
    db.add(Revision(course_id=document.course_id,document_id=document.id,number=document.revision,snapshot={
        'kind':document.kind,'year':document.year,'pages':document.pages,'extraction':document.extraction,
        'trust':float(document.trust),'complete':document.complete,'paper_key':document.paper_key,
        'total_score':float(document.total_score) if document.total_score is not None else None,
        'teacher':document.teacher,'syllabus_version':document.syllabus_version,'confirmed':document.confirmed}))


def rename_knowledge(question: dict, old_names: set[str], target: str) -> dict:
    """Return a copied question tree with old_names replaced by target, deduplicating labels."""
    result={**question,'knowledge':list(dict.fromkeys(target if n in old_names else n for n in question.get('knowledge',[])))}
    result['children']=[rename_knowledge(child,old_names,target) for child in question.get('children',[])]
    return result
