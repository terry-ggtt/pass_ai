"""Private template selection, durable full-paper generation and explicit timer start."""
from datetime import timedelta
from fastapi import APIRouter,HTTPException
from pydantic import BaseModel,Field
from sqlalchemy import select
from .sharing_api import DB,USER
from .auth import course_owned,scoped
from .models import Document,Question,Job,Exam,now
from .jobs import enqueue,wake
from .paper_simulation import source_questions,structure,signature
from .study import exam_view

router=APIRouter(prefix='/api/v1/courses/{course_id}/paper-simulations',tags=['paper-simulations'])


class PaperRequest(BaseModel):
    """User-selected exact source revision and duration; incomplete-paper metadata requires explicit template acknowledgement."""
    document_id:str
    paper_label:str=Field(default='',max_length=160)
    expected_revision:int
    minutes:int=Field(default=90,ge=1,le=180)
    acknowledge_extracted_structure:bool=False


@router.get('/templates')
def templates(course_id:str,db:DB,user:USER):
    """Describe every owned live paper's actual recognized structure, qualification and explicit completeness limitations; no models."""
    course_owned(db,course_id,user);result=[]
    for doc in db.scalars(select(Document).where(Document.course_id==course_id,Document.kind=='paper',Document.state!='deleted')):
        labels=set(db.scalars(select(Question.content['paper_label'].as_string()).where(Question.course_id==course_id,Question.document_id==doc.id,Question.origin=='historical',Question.confirmed.is_(True))))-{None}
        for label in sorted(labels or {''}):
            try:
                _,questions=source_questions(db,course_id,doc.id,label)
                item={'ready':True,'structure':[structure(q.content) for q in questions],'total_score':sum(q.content['score'] for q in questions),'reason':''}
            except ValueError as exc:item={'ready':False,'structure':[],'reason':str(exc),'total_score':None}
            result.append({'id':doc.id,'key':doc.id+('::'+label if label else ''),'paper_label':label,'filename':doc.filename,'revision':doc.revision,'complete':doc.complete,**item})
    return result


@router.post('',status_code=202)
def create(course_id:str,command:PaperRequest,db:DB,user:USER):
    """Queue one template-bound generated paper under course lock/admission checks; repeated active requests converge without more model calls."""
    course=course_owned(db,course_id,user,True)
    try:doc,questions=source_questions(db,course_id,command.document_id,command.paper_label)
    except ValueError as exc:raise HTTPException(409,str(exc)) from exc
    if doc.revision!=command.expected_revision:raise HTTPException(409,'模板修订已变化，请重新读取')
    if not doc.complete and not command.acknowledge_extracted_structure:raise HTTPException(409,'原卷完整性未确认，请先核对并确认当前识别结构')
    old=db.scalar(select(Job).where(Job.course_id==course_id,Job.resource_id==doc.id,Job.kind=='paper_generate',Job.input['paper_label'].as_string()==command.paper_label,Job.state.in_(['queued','running'])))
    if old:return {'job_id':old.id}
    from .document_tasks import admit_job
    from .ai_budget import check_admission
    from .config import settings
    from .models import User
    if not settings.ai_consent or not settings.api_key or not db.get(User,user).preferences.get('ai_consent'):
        raise HTTPException(409,'请先开启外部 AI 资料处理授权并配置可用模型')
    admit_job(db,user)
    try:check_admission(db,course)
    except ValueError as exc:raise HTTPException(429,str(exc)) from exc
    job=enqueue(db,course_id,'paper_generate',doc.id,{'revision':doc.revision,'paper_label':command.paper_label,'source_signature':signature(questions),'minutes':command.minutes})
    db.commit();wake()
    return {'job_id':job.id,'root_count':len(questions)}


@router.post('/{exam_id}/start')
def start(course_id:str,exam_id:str,db:DB,user:USER):
    """Start generated prepared exam timer once; resuming never resets deadline and source revisions must still match."""
    course_owned(db,course_id,user,True);exam=scoped(db,Exam,exam_id,course_id)
    if exam.mode!='generated_template':raise HTTPException(409,'请选择同结构模拟卷')
    if exam.state=='prepared':
        doc=db.get(Document,exam.selection_meta['source_document_id'])
        if not doc or doc.state=='deleted' or doc.revision!=exam.selection_meta['source_revision']:raise HTTPException(409,'模板已更新或删除，请重新生成模拟卷')
        try:_,roots=source_questions(db,course_id,doc.id,exam.selection_meta.get('paper_label',''))
        except ValueError as exc:raise HTTPException(409,str(exc)) from exc
        if signature(roots)!=exam.selection_meta.get('source_signature'):raise HTTPException(409,'模板题目已变更，请重新生成')
        exam.state='in_progress';exam.deadline=now()+timedelta(minutes=exam.selection_meta['minutes']);db.commit()
    return exam_view(exam)
