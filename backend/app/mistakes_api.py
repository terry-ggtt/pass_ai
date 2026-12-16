"""Explicit private mistake collection with reversible membership and retained attempt history."""
from fastapi import APIRouter,HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from .sharing_api import DB,USER
from .auth import course_owned,scoped
from .models import Question,WrongQuestion,Document,now
from .mistake_collection import included

router=APIRouter(prefix='/api/v1/courses/{course_id}/mistakes',tags=['mistakes'])


class Membership(BaseModel):
    """Explicit collection membership; never inferred from an exam score."""
    enabled:bool


def visible(db,question):
    """Return whether owned question still has live source access; revoke deleted/stale/shared-unreadable originals."""
    if not question or question.content.get('_source_stale') or question.content.get('lifecycle',{}).get('discarded'):return False
    if question.content.get('_exam_id'):
        from .models import Exam
        exam=db.get(Exam,question.content['_exam_id'])
        if not exam or exam.state in ('prepared','in_progress'):return False
    paper_doc=question.content.get('provenance',{}).get('source_document_id')
    if paper_doc:
        doc=db.get(Document,paper_doc)
        if not doc or doc.course_id!=question.course_id or doc.state=='deleted':return False
    if question.document_id:
        doc=db.get(Document,question.document_id)
        if not doc or doc.course_id!=question.course_id or doc.state=='deleted':return False
    if question.content.get('_shared_grants'):
        from .shared_kb import shared_evidence
        from .models import Course
        try:shared_evidence(db,db.get(Course,question.course_id).owner_id,question.content['_shared_grants'])
        except HTTPException:return False
    return True


@router.get('')
def read(course_id:str,db:DB,user:USER):
    """List current owned collection with source questions and retained history, filtering revoked source access."""
    course_owned(db,course_id,user);result=[]
    for row in db.scalars(select(WrongQuestion).where(WrongQuestion.course_id==course_id)):
        question=db.get(Question,row.question_id)
        if included(row) and visible(db,question):
            result.append({'id':row.id,'question_id':row.question_id,'history':row.history,'mastered':row.mastered,
                'question':{'id':question.id,'document_id':question.document_id,'origin':question.origin,'confirmed':question.confirmed,'content':question.content}})
    return result


@router.put('/{question_id}')
def toggle(course_id:str,question_id:str,command:Membership,db:DB,user:USER):
    """Idempotently set membership for an owned accessible source under course lock; do not delete past scores."""
    course_owned(db,course_id,user,True);question=scoped(db,Question,question_id,course_id)
    if not visible(db,question):raise HTTPException(409,'该题来源已失效，请重新选择可用题目')
    row=db.scalar(select(WrongQuestion).where(WrongQuestion.course_id==course_id,WrongQuestion.question_id==question_id))
    if not row:row=WrongQuestion(course_id=course_id,question_id=question_id,history=[],mastered=False);db.add(row)
    if included(row)!=command.enabled:
        row.history=[*row.history,{'kind':'collection','enabled':command.enabled,'at':now().isoformat()}]
        if command.enabled:row.mastered=False
    db.commit()
    return {'question_id':question_id,'enabled':included(row)}
