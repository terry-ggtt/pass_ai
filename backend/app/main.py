"""FastAPI boundary: authenticate first, scope resources, then call ordinary business services."""
from datetime import date, timedelta, timezone
from hashlib import sha256
from pathlib import Path
import secrets
from typing import Annotated,Literal
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Form, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from redis import Redis
from argon2.exceptions import VerifyMismatchError, InvalidHashError
from .config import settings
from .db import get_db
from .models import User, AuthSession, Course, Document, Revision, KnowledgePoint, Question, QuestionKnowledge, Analysis, Job, Exam, WrongQuestion, StudyPlan, uid, now
from .schemas import Credentials, CourseInput, Kind, DocumentEdit, GenerationRequest, ExamCreate, ResponseSave, Weights, ExamQuestion, Evidence, Rubric
from .auth import hasher, DUMMY_HASH, digest, session_create, current_user, course_owned, scoped
from .jobs import enqueue, wake
from .parsing import validate_file
from .content import publish, snapshot, remap, rename_knowledge
from .analysis import calculate
from .study import create_exam, exam_view, build_plan
from . import retrieval
from .assets import store_blob,file_path
from .campus_api import router as campus_router
from .sharing_api import router as sharing_router,ShareInput,set_sharing,invalidate_revision,authorize_sharing

app=FastAPI(title='PassAI',version='1.0.0',docs_url='/api/docs',openapi_url='/api/openapi.json')
from .community_api import router as community_router
app.include_router(community_router)
from .material_reference import router as reference_router
app.include_router(reference_router)
app.include_router(campus_router)
app.include_router(sharing_router)
from .knowledge_api import router as knowledge_router
from .learning_api import router as learning_router
app.include_router(knowledge_router)
app.include_router(learning_router)
from .sprint_api import router as sprint_router
app.include_router(sprint_router)
from .variant_api import router as variant_router
app.include_router(variant_router)
from .mistakes_api import router as mistakes_router
from .paper_api import router as paper_router
app.include_router(mistakes_router)
app.include_router(paper_router)
from .study_units_api import router as study_units_router
app.include_router(study_units_router)
from .speed_courses import router as speed_courses_router
app.include_router(speed_courses_router)
from .ai_usage_api import router as ai_usage_router
app.include_router(ai_usage_router)
from .course_options import router as options_router
app.include_router(options_router)
from .account_api import router as account_router
app.include_router(account_router)
from .runtime import router as runtime_router,RequestLimits
app.include_router(runtime_router)
app.add_middleware(RequestLimits)
from .demo_api import router as demo_router
app.include_router(demo_router)
from .figure_api import router as figure_router
app.include_router(figure_router)
DB=Annotated[Session,Depends(get_db)]
USER=Annotated[str,Depends(current_user)]
settings.storage.mkdir(parents=True,exist_ok=True)


def view(row, exclude: tuple = ()) -> dict:
    """Serialize mapped row columns except explicitly private exclude names; return JSON-compatible values."""
    return {col.name:getattr(row,col.name) for col in row.__table__.columns if col.name not in (*exclude,'file_blob_id','indexed_revision')}


@app.exception_handler(Exception)
async def safe_exception(request: Request, exc: Exception):
    """Return a generic 500 without leaking SQL, paths or credentials for unhandled request failures."""
    return JSONResponse(status_code=500,content={'detail':'服务暂时不可用，请稍后重试'})


@app.get('/api/v1/health')
def health():
    """Return process liveness and configured model/consent flags, never secret values."""
    return {'status':'ok','version':app.version,'ai_configured':bool(settings.api_key),'ai_consent':settings.ai_consent}


def auth_limit(request: Request, email: str):
    """Rate-limit account attempts by client/email using Redis; reject unavailable coordination safely."""
    key='passai:auth:'+digest((request.client.host if request.client else '')+email.lower())
    try:
        redis=Redis.from_url(settings.redis_url,socket_timeout=2)
        count=redis.incr(key)
        if count==1:
            redis.expire(key,300)
        if count>20:
            raise HTTPException(429,'操作过于频繁，请五分钟后重试')
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(503,'登录服务暂时不可用') from exc


@app.post('/api/v1/auth/register',status_code=201)
def register(command: Credentials, request: Request, db: DB):
    """Create account from validated credentials; rate-limit and hash password; return only public user data."""
    auth_limit(request,str(command.email))
    user=User(email=str(command.email).lower(),password_hash=hasher.hash(command.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,'无法注册，请检查账户信息或直接登录')
    return view(user,('password_hash',))


@app.post('/api/v1/auth/login')
def login(command: Credentials, request: Request, response: Response, db: DB):
    """Verify credentials and issue secure cookie session plus CSRF token; never return a password hash."""
    auth_limit(request,str(command.email))
    user=db.scalar(select(User).where(User.email==str(command.email).lower()).with_for_update())
    try:
        verified=hasher.verify(user.password_hash if user else DUMMY_HASH,command.password)
        if not user or not verified:
            raise HTTPException(401,'账号或密码错误')
    except (VerifyMismatchError,InvalidHashError):
        raise HTTPException(401,'账号或密码错误')
    token,csrf=session_create(db,user.id)
    response.set_cookie('passai_session',token,httponly=True,secure=settings.cookie_secure,samesite='strict',max_age=604800,path='/')
    response.set_cookie('passai_csrf',csrf,httponly=False,secure=settings.cookie_secure,samesite='strict',max_age=604800,path='/')
    return {'user':view(user,('password_hash',)),'csrf':csrf}


@app.get('/api/v1/auth/me')
def me(db: DB,user: USER):
    """Return the authenticated user's public identity; user comes from cookie validation."""
    return view(db.get(User,user),('password_hash',))


@app.post('/api/v1/auth/logout',status_code=204)
def logout(request: Request,response: Response,db: DB,user: USER):
    """Revoke this authenticated session and clear both browser cookies; returns no body."""
    db.execute(delete(AuthSession).where(AuthSession.token_hash==digest(request.cookies.get('passai_session',''))))
    db.commit()
    response.delete_cookie('passai_session')
    response.delete_cookie('passai_csrf')


@app.get('/api/v1/courses')
def courses(db: DB,user: USER):
    """Return only active courses owned by user, newest first."""
    return [view(c) for c in db.scalars(select(Course).where(Course.owner_id==user,Course.deleted.is_(False)).order_by(Course.created_at.desc()))]


@app.post('/api/v1/courses',status_code=201)
def course_create(command: CourseInput,db: DB,user: USER):
    """Create private course/project from command metadata and authenticated user; return persisted course."""
    values=command.model_dump(exclude={'exam_date'})
    from .course_options import current_semester
    values['semester']=values['semester'] or current_semester()
    course=Course(owner_id=user,**values,exam_date=command.exam_date.isoformat() if command.exam_date else '')
    db.add(course)
    db.commit()
    return view(course)


@app.get('/api/v1/courses/{course_id}')
def course_read(course_id: str,db: DB,user: USER):
    """Return owned course metadata or 404 for unknown/foreign/deleted course_id."""
    return view(course_owned(db,course_id,user))


@app.put('/api/v1/courses/{course_id}')
def course_update(course_id: str,command: CourseInput,db: DB,user: USER):
    """Replace owned course metadata under lock, increment source version and return updated record."""
    course=course_owned(db,course_id,user,True)
    for key,value in command.model_dump(exclude={'exam_date'}).items():
        setattr(course,key,value)
    course.exam_date=command.exam_date.isoformat() if command.exam_date else ''
    course.version+=1
    db.commit()
    return view(course)


@app.delete('/api/v1/courses/{course_id}',status_code=202)
def course_delete(course_id: str,db: DB,user: USER):
    """Immediately revoke course access and enqueue idempotent file/vector cleanup; return cleanup job ID."""
    course=course_owned(db,course_id,user,True,validate_references=False)
    course.deleted=True
    course.version+=1
    for pending in db.scalars(select(Job).where(Job.course_id==course_id,Job.state.in_(['queued','running']))):
        pending.state='cancelled'
        pending.lease_token=None
        pending.lease_until=None
        pending.result={}
    job=enqueue(db,course_id,'cleanup',course_id)
    db.commit()
    wake()
    return {'job_id':job.id,'state':'deleting'}


@app.get('/api/v1/courses/{course_id}/documents')
def documents(course_id: str,db: DB,user: USER):
    """List source metadata and current editable previews for authorized course_id."""
    course_owned(db,course_id,user)
    from .document_tasks import current_progress
    progress=current_progress(db,course_id)
    completed={(j.resource_id,j.input.get('revision')) for j in db.scalars(select(Job).where(
        Job.course_id==course_id,Job.kind=='extract',Job.state=='succeeded'))}
    return [{**view(d,('storage_key',)),'processing':progress.get(d.id),'extracted':(d.id,d.revision) in completed and (d.kind!='paper' or bool(d.extraction.get('questions')))} for d in db.scalars(select(Document).where(Document.course_id==course_id,Document.state!='deleted').order_by(Document.created_at))]


@app.post('/api/v1/courses/{course_id}/documents',status_code=202)
async def upload(course_id: str,db: DB,user: USER,file: UploadFile=File(...),kind: Literal['auto','paper','slides','teacher_focus','reference_answer','textbook','other']=Form('auto'),year: int | None=Form(None),
                 visibility:Literal['private','university_course']=Form('private'),shared_course_id:str | None=Form(None),
                 description:str=Form('',max_length=2000),upload_source:str=Form('',max_length=300),license_note:str=Form('',max_length=500),authorized:bool=Form(False),
                 provenance_kind:Literal['teacher','student_notes','ai_inference','unknown']=Form('unknown')):
    """Validate and privately store bounded file; atomically persist document/job; return parse job and document IDs."""
    course=course_owned(db,course_id,user,True)
    if year is not None and not 1950<=year<=2100:
        raise HTTPException(422,'年份超出范围')
    from .document_tasks import admit_job
    admit_job(db,user)
    data=await file.read(settings.max_upload_bytes+1)
    if not data or len(data)>settings.max_upload_bytes:
        raise HTTPException(413,'文件为空或超过 30MB')
    try:
        ext=validate_file(file.filename or '',data)
    except Exception as exc:
        raise HTTPException(415,'文件类型或内容无效：'+str(exc)[:150]) from exc
    command=ShareInput(visibility=visibility,shared_course_id=shared_course_id,description=description,
        upload_source=upload_source,license_note=license_note,authorized=authorized,provenance_kind=provenance_kind)
    if visibility=='university_course':
        authorize_sharing(db,course,user,command)
    blob=store_blob(db,data,ext)
    doc=Document(course_id=course_id,filename=Path(file.filename or 'file').name[:255],storage_key=uid()+ext,
        file_blob_id=blob.id,sha256=blob.sha256,description=description,kind='other' if kind=='auto' else kind,year=year,teacher=course.teacher,syllabus_version=course.syllabus_version,
        extraction={'date_override':year} if year is not None else {})
    db.add(doc)
    db.flush()
    grant=set_sharing(db,course,doc,user,command) if visibility=='university_course' else None
    job=enqueue(db,course_id,'parse',doc.id,{'revision':doc.revision,'auto_classify':kind=='auto'})
    course.version+=1
    db.commit()
    wake()
    return {'document_id':doc.id,'job_id':job.id,'state':doc.state,'grant_id':grant.id if grant else None}


@app.get('/api/v1/courses/{course_id}/documents/{document_id}/download')
def download(course_id: str,document_id: str,db: DB,user: USER):
    """Authorize course and document before streaming its UUID-named private source file."""
    course_owned(db,course_id,user)
    doc=scoped(db,Document,document_id,course_id)
    if doc.state=='deleted':
        raise HTTPException(404,'资源不存在')
    return FileResponse(file_path(db,doc),filename=doc.filename,headers={'Cache-Control':'no-store, private'})


@app.put('/api/v1/courses/{course_id}/documents/{document_id}')
def document_edit(course_id: str,document_id: str,command: DocumentEdit,db: DB,user: USER):
    """CAS-correct source and extraction, snapshot revision, publish confirmed facts and queue indexing."""
    course=course_owned(db,course_id,user,True)
    doc=scoped(db,Document,document_id,course_id)
    if doc.revision!=command.expected_revision or doc.state=='deleted':
        raise HTTPException(409,'资料版本已变更，请刷新')
    pages=[p.model_dump() for p in command.pages]
    if len({p['page'] for p in pages})!=len(pages) or not pages:
        raise HTTPException(422,'页码必须唯一且资料不能为空')
    if not db.scalar(select(Revision).where(Revision.document_id==doc.id,Revision.number==doc.revision)):
        snapshot(db,doc)
    doc.revision+=1
    invalidate_revision(db,doc.id,doc.revision)
    if command.kind!=doc.kind:
        doc.warnings=[w for w in doc.warnings if not w.startswith('自动分类：')]
    date_override=command.year if command.year!=doc.year else doc.extraction.get('date_override')
    for key in ('kind','year','teacher','syllabus_version','trust','complete','total_score','paper_key'):
        setattr(doc,key,getattr(command,key))
    doc.pages=pages
    from .recovery_policy import finalize
    clean=finalize(command.extraction.model_dump(),pages)
    doc.extraction={**clean,'date_override':date_override,'verification':{
        'mode':'manual','revision':doc.revision,'human_confirmed':True} if command.confirm else {}}
    doc.confirmed=command.confirm
    try:
        publish(db,doc,doc.extraction,command.confirm)
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc
    snapshot(db,doc)
    doc.state='indexing' if command.confirm else 'review_required'
    course.version+=1
    job=enqueue(db,course_id,'index',doc.id,{'revision':doc.revision}) if command.confirm else None
    from .study_automation import schedule
    schedule(db,course)
    db.commit()
    wake()
    return {'document':view(doc,('storage_key',)),'job_id':job.id if job else None}


@app.get('/api/v1/courses/{course_id}/jobs')
def jobs_list(course_id: str,db: DB,user: USER):
    """Return latest 100 scoped task states/results; lease tokens and private inputs remain server-side."""
    course_owned(db,course_id,user)
    names={d.id:d.filename for d in db.scalars(select(Document).where(Document.course_id==course_id))}
    from .text_preview import task_label
    names.update({q.id:task_label(q.content.get('stem','练习题')) for q in db.scalars(select(Question).where(Question.course_id==course_id))})
    names.update({e.id:e.title for e in db.scalars(select(Exam).where(Exam.course_id==course_id))})
    return [{**view(job,('lease_token','input','result')),'result':{k:v for k,v in job.result.items() if k not in ('extraction','generation_checkpoint','failed_drafts','paper_roots','paper_draft')},'resource_name':names.get(job.resource_id,'课程资料'),
        'generation_kind':job.input.get('kind') if job.kind=='generate' else None,
        'target_type':job.input.get('type') if job.kind=='generate' else None,
        'target_difficulty':job.input.get('difficulty') if job.kind=='generate' else None,
        'variation_mode':job.input.get('variation_mode') if job.kind=='generate' else None,
        'batch_id':job.input.get('sprint_batch'),'batch_slot':job.input.get('batch_slot'),
        'source_revision':job.input.get('revision')} for job in db.scalars(select(Job).where(Job.course_id==course_id).order_by(Job.created_at.desc()).limit(100))]


@app.post('/api/v1/courses/{course_id}/documents/extract-all',status_code=202)
def extract_all(course_id:str,db:DB,user:USER):
    """Queue every nondeleted unconfirmed upload in owned course_id atomically; reuse active work and preserve confirmed revisions."""
    course_owned(db,course_id,user,True)
    from .document_tasks import request_extraction
    rows=[request_extraction(db,doc) for doc in db.scalars(select(Document).where(Document.course_id==course_id,Document.state!='deleted').order_by(Document.created_at))]
    db.commit()
    wake()
    return {'documents':rows,'queued':sum(r['status']=='queued' for r in rows),
        'processing':sum(r['status']=='already_processing' for r in rows),'skipped_confirmed':sum(r['status']=='skipped_confirmed' for r in rows),
        'skipped_completed':sum(r['status']=='skipped_completed' for r in rows)}


@app.post('/api/v1/courses/{course_id}/jobs/{job_id}/retry',status_code=202)
def job_retry(course_id: str,job_id: str,db: DB,user: USER):
    """Requeue one failed task after checking current source revision, preventing concurrent retry duplicates."""
    course_owned(db,course_id,user,True)
    old=scoped(db,Job,job_id,course_id)
    if old.state!='failed':
        raise HTTPException(409,'仅失败任务可重试')
    if old.kind in ('speed_outline','speed_lesson','speed_chat'):
        from .speed_courses import create as create_speed,Command as SpeedCommand
        result=create_speed(course_id,SpeedCommand.model_validate(old.input),db,user)
        old.state='retried';db.commit()
        return result
    from .document_tasks import admit_job,resume_result
    admit_job(db,user)
    if old.kind=='generate':
        from .ai_budget import check_admission
        try:check_admission(db,db.get(Course,course_id))
        except ValueError as exc:raise HTTPException(429,str(exc)) from exc
        query=select(Job).where(Job.course_id==course_id,Job.resource_id==old.resource_id,Job.kind=='generate',
            Job.input['kind'].as_string()==old.input.get('kind'),Job.state.in_(['queued','running']))
        if old.input.get('sprint_batch'):
            query=query.where(Job.input['sprint_batch'].as_string()==old.input['sprint_batch'],Job.input['batch_slot'].as_integer()==old.input['batch_slot'])
        active=db.scalar(query)
        if active:
            old.state='retried'
            db.commit()
            return {'job_id':active.id}
    if old.kind=='generate' and any(reason in old.error for reason in ('依据不能定位','来源未就绪','没有已确认且索引')):
        raise HTTPException(409,'该任务的引用来源未通过核对，请检查资料后从原题提交新请求；反复重试旧任务不会修复来源')
    if old.kind=='paper_generate':
        from .paper_simulation import source_questions,signature
        try:doc,roots=source_questions(db,course_id,old.resource_id,old.input.get('paper_label',''))
        except ValueError as exc:raise HTTPException(409,str(exc)) from exc
        if doc.revision!=old.input['revision'] or signature(roots)!=old.input['source_signature']:raise HTTPException(409,'模板已变更，请提交新请求')
        active=db.scalar(select(Job).where(Job.course_id==course_id,Job.kind=='paper_generate',Job.resource_id==old.resource_id,Job.input['paper_label'].as_string()==old.input.get('paper_label',''),Job.state.in_(['queued','running'])))
        if active:return {'job_id':active.id}
    if old.kind in ('parse','extract','index','vision'):
        doc=scoped(db,Document,old.resource_id,course_id)
        if doc.revision!=old.input['revision'] or doc.state=='deleted':
            raise HTTPException(409,'资料已变更，请重新提交当前修订')
    old.state='retried'
    job=enqueue(db,course_id,old.kind,old.resource_id,{**old.input,'retry_of':old.id})
    if old.kind=='vision':
        from .vision_recovery import allowed
        doc=scoped(db,Document,old.resource_id,course_id)
        if not allowed(db,db.get(Course,course_id)):
            raise HTTPException(409,'图像处理授权或模型能力不满足，无法重试')
        pending=[n for n in old.input.get('pages',[]) if next((p.get('routing',{}).get('status') for p in doc.pages if p['page']==n),None) not in ('accepted','rejected')]
        if not pending:raise HTTPException(409,'没有需要重试的图像页面')
        active=db.scalar(select(Job).where(Job.course_id==course_id,Job.resource_id==doc.id,Job.kind=='extract',Job.state.in_(['queued','running'])))
        if active:raise HTTPException(409,'请等待当前文本提取完成后重试图像页面')
        job.input={**job.input,'pages':pending,'next':0}
    if old.kind=='generate':
        job.input={**job.input,'automatic':False}
    if old.kind=='paper_generate':job.result={k:v for k,v in old.result.items() if k in ('paper_roots','progress') or (k=='paper_draft' and not old.error.startswith(('模拟题','模拟卷不同')))}
    if old.kind in ('extract','generate'):
        job.result=resume_result(old.result)
    if old.kind=='generate':
        from .variant_policy import quality_failure
        if quality_failure(old.error):
            job.result={}
            job.input={**job.input,'retry_feedback':old.error[:500]}
    if old.kind=='generate' and old.input.get('kind')=='answer':
        question=scoped(db,Question,old.resource_id,course_id)
        if not question.confirmed:
            raise HTTPException(409,'题目已变更，请等待重新整理后再生成')
        question.content={**question.content,'auto_solution':{'state':'queued','job_id':job.id}}
    db.commit()
    wake()
    return {'job_id':job.id}


@app.post('/api/v1/courses/{course_id}/documents/{document_id}/extract',status_code=202)
def document_extract(course_id: str,document_id: str,db: DB,user: USER,force:bool=False):
    """Request structured extraction of the current unconfirmed parsed document; return a durable job."""
    course=course_owned(db,course_id,user,True)
    doc=scoped(db,Document,document_id,course_id)
    automatic=doc.extraction.get('verification',{}).get('mode')=='automatic'
    if doc.state=='deleted' or (doc.confirmed and not (automatic and force)):
        raise HTTPException(409,'已确认资料需保存为草稿后再提取')
    if doc.confirmed and automatic and force:
        doc.confirmed=False
        doc.extraction={**doc.extraction,'verification':{}}
        for question in db.scalars(select(Question).where(Question.document_id==doc.id)):
            question.confirmed=False
        course.version+=1
    from .document_tasks import request_extraction
    result=request_extraction(db,doc,force=force)
    db.commit()
    wake()
    return result


@app.post('/api/v1/courses/{course_id}/documents/{document_id}/reprocess',status_code=202)
def document_reprocess(course_id:str,document_id:str,db:DB,user:USER):
    """Explicitly re-read an owned original under a fresh revision; preserve manual approvals, cancel old jobs and revoke stale shared approvals atomically."""
    course=course_owned(db,course_id,user,True)
    doc=scoped(db,Document,document_id,course_id)
    if doc.state=='deleted' or (doc.confirmed and doc.extraction.get('verification',{}).get('mode')!='automatic'):
        raise HTTPException(409,'人工确认资料需先保存为草稿，避免覆盖你的修正')
    from .document_tasks import admit_job
    admit_job(db,user)
    if not db.scalar(select(Revision.id).where(Revision.document_id==doc.id,Revision.number==doc.revision)):
        snapshot(db,doc)
    question_ids=list(db.scalars(select(Question.id).where(Question.document_id==doc.id)))
    for old in db.scalars(select(Job).where(Job.course_id==course_id,Job.resource_id.in_([doc.id,*question_ids]),Job.state.in_(['queued','running']))):
        old.state='cancelled'
        old.lease_token=uid()
    doc.revision+=1
    invalidate_revision(db,doc.id,doc.revision)
    doc.pages=[]
    doc.extraction={}
    doc.confirmed=False
    doc.state='queued'
    for question in db.scalars(select(Question).where(Question.document_id==doc.id)):
        question.confirmed=False
        question.content={**question.content,'_source_stale':True}
    course.version+=1
    job=enqueue(db,course_id,'parse',doc.id,{'revision':doc.revision,'extract_after_parse':True})
    db.commit()
    wake()
    return {'job_id':job.id,'revision':doc.revision}


class SearchCommand(BaseModel):
    """Bounded private text query."""
    query: str = Field(min_length=1,max_length=2000)
    mode: Literal['dense','bm25','hybrid','hybrid_rerank'] | None = None
    explain: bool = False


@app.post('/api/v1/courses/{course_id}/search')
def search_api(course_id: str,command: SearchCommand,db: DB,user: USER):
    """Return course-scoped source citations for command query after relational authorization."""
    course=course_owned(db,course_id,user)
    try:
        trace = {}
        hits = retrieval.search(db,course,command.query,mode=command.mode,trace=trace)
        if command.explain:
            return {'hits':hits,'trace':trace,'sufficient':bool(hits),'message':trace.get('reason','')}
        return hits
    except ValueError as exc:
        raise HTTPException(503,str(exc)) from exc


@app.get('/api/v1/courses/{course_id}/questions')
def questions_api(course_id: str,db: DB,user: USER):
    """List candidate/historical/generated question trees with provenance in an owned course."""
    course_owned(db,course_id,user)
    live_sources=select(Document.id).where(Document.course_id==course_id,Document.state!='deleted')
    from .study_automation import source_live
    values=[]
    for q in db.scalars(select(Question).where(Question.course_id==course_id,
        (Question.document_id.is_(None)) | Question.document_id.in_(live_sources)).order_by(Question.created_at)):
        if q.content.get('_exam_id') or q.content.get('_source_stale') or q.content.get('lifecycle',{}).get('discarded'):
            continue
        data=view(q)
        content=dict(q.content)
        content['answer_matches']=[m for m in content.get('answer_matches',[]) if source_live(db,course_id,m['reference'])]
        if content.get('linked_reference') and not source_live(db,course_id,content['linked_reference']):
            content.pop('linked_reference',None)
        data['content']=content
        values.append(data)
    return values


@app.post('/api/v1/courses/{course_id}/prepare',status_code=202)
def prepare_course(course_id:str,db:DB,user:USER,retry_failed:bool=False):
    """Start/reuse automatic source extraction, answer matching and solutions for owned course_id; retry_failed is an explicit bounded retry request."""
    course=course_owned(db,course_id,user,True)
    from .study_automation import enabled,schedule
    from .document_tasks import request_extraction
    if not enabled(db,course):
        raise HTTPException(409,'请开启 AI 资料处理授权，平台也需配置可用模型')
    for doc in db.scalars(select(Document).where(Document.course_id==course_id,Document.state!='deleted',Document.confirmed.is_(False))):
        previous=db.scalar(select(Job).where(Job.course_id==course_id,Job.resource_id==doc.id,Job.kind.in_(['parse','extract','vision']),
            Job.input['revision'].as_integer()==doc.revision).order_by(Job.created_at.desc()).limit(1))
        if previous and previous.state=='failed' and not retry_failed:
            continue
        if any(doc.extraction.get(key) for key in ('questions','answer_fragments','signals','unresolved')):
            continue
        try:
            request_extraction(db,doc,force=bool(doc.pages and doc.extraction.get('extractor_version')!='extract-v6'))
        except HTTPException as exc:
            if exc.status_code==429:
                break
            raise
    job=schedule(db,course,retry_failed)
    db.commit()
    wake()
    return {'job_id':job.id,'state':'queued'}


@app.get('/api/v1/courses/{course_id}/preparation')
def preparation_read(course_id:str,db:DB,user:USER):
    """Read owned course_id's automatic preparation progress without external processing."""
    course=course_owned(db,course_id,user)
    from .study_automation import summary
    return summary(db,course)


class QuestionEdit(BaseModel):
    """Validated manual correction of generated question content and confirmation."""
    content: ExamQuestion
    confirm: bool = False


@app.put('/api/v1/courses/{course_id}/questions/{question_id}')
def question_edit(course_id: str,question_id: str,command: QuestionEdit,db: DB,user: USER):
    """Correct/confirm a generated question; historical facts must be edited through their document revision."""
    course=course_owned(db,course_id,user,True)
    row=scoped(db,Question,question_id,course_id)
    if row.origin=='historical':
        raise HTTPException(409,'请在资料修正中编辑历史试题，以保留来源修订')
    if row.content.get('_source_stale'):
        raise HTTPException(409,'原题已修正，此旧变式已停用；请基于正确原题重新生成')
    provenance=row.content.get('provenance')
    content=command.content.model_dump()
    metadata={}
    if row.origin=='generated':
        from .variant_api import edited_quality
        metadata=edited_quality(db,row,content,command.confirm)
    row.content={**content,'provenance':provenance,**metadata}
    row.confirmed=command.confirm
    remap(db,row)
    course.version+=1
    db.commit()
    return view(row)


@app.get('/api/v1/courses/{course_id}/knowledge')
def knowledge_list(course_id: str,db: DB,user: USER):
    """Return scoped canonical labels, aliases and manually established relationships."""
    course_owned(db,course_id,user)
    return [view(k) for k in db.scalars(select(KnowledgePoint).where(KnowledgePoint.course_id==course_id))]


class KnowledgeCommand(BaseModel):
    """Knowledge creation/relation command; related IDs must belong to this course."""
    name: str = Field(min_length=1,max_length=120)
    related_ids: list[str] = Field(default_factory=list,max_length=30)


class ReferenceCommand(BaseModel):
    """Manual binding of an exact answer passage in a separately uploaded reference document."""
    document_id: str
    source: Evidence
    answer: str = Field(min_length=1,max_length=15000)
    rubric: list[Rubric] = Field(default_factory=list,max_length=30)


@app.post('/api/v1/courses/{course_id}/questions/{question_id}/reference')
def link_reference(course_id: str,question_id: str,command: ReferenceCommand,db: DB,user: USER):
    """Bind scoped confirmed answer document to question after exact quote/score checks; persist provenance atomically."""
    course=course_owned(db,course_id,user,True)
    question=scoped(db,Question,question_id,course_id)
    document=scoped(db,Document,command.document_id,course_id)
    if not document.confirmed or document.state=='deleted':
        raise HTTPException(409,'请先确认参考答案资料')
    page=next((p for p in document.pages if p['page']==command.source.page),None)
    if not page or command.source.quote not in page['text'] or command.answer not in page['text']:
        raise HTTPException(422,'答案与引用须来自指定页的原文')
    score=question.content.get('score')
    if command.rubric and (score is None or abs(sum(r.score for r in command.rubric)-score)>.01):
        raise HTTPException(422,'评分点合计必须等于试题分值')
    question.content={**question.content,'linked_reference':{**command.model_dump(),'revision':document.revision,'origin':'human_confirmed_reference'}}
    course.version+=1
    db.commit()
    return view(question)


@app.post('/api/v1/courses/{course_id}/knowledge',status_code=201)
def knowledge_create(course_id: str,command: KnowledgeCommand,db: DB,user: USER):
    """Create or return exact canonical label under course lock and validate related point ownership."""
    course=course_owned(db,course_id,user,True)
    from .content import knowledge_get
    if not command.name.strip():
        raise HTTPException(422,'知识点名称不能为空')
    for related in command.related_ids:
        scoped(db,KnowledgePoint,related,course_id)
    point=knowledge_get(db,course_id,command.name.strip())
    point.related_ids=command.related_ids
    course.version+=1
    db.commit()
    return view(point)


class MergeCommand(BaseModel):
    """Explicit source label to merge into target, preserving its aliases."""
    source_id: str


@app.post('/api/v1/courses/{course_id}/knowledge/{target_id}/merge')
def knowledge_merge(course_id: str,target_id: str,command: MergeCommand,db: DB,user: USER):
    """Merge scoped points transactionally and rewrite question labels/mappings, preserving source evidence labels."""
    course=course_owned(db,course_id,user,True)
    target=scoped(db,KnowledgePoint,target_id,course_id)
    source=scoped(db,KnowledgePoint,command.source_id,course_id)
    if target.id==source.id:
        raise HTTPException(422,'不能合并自身')
    old_names={source.name,*source.aliases}
    target.aliases=list(dict.fromkeys([*target.aliases,*old_names]))
    for row in db.scalars(select(Question).where(Question.course_id==course_id)):
        row.content=rename_knowledge(row.content,old_names,target.name)
    db.execute(delete(QuestionKnowledge).where(QuestionKnowledge.knowledge_id==source.id))
    db.delete(source)
    db.flush()
    for row in db.scalars(select(Question).where(Question.course_id==course_id)):
        remap(db,row)
    for point in db.scalars(select(KnowledgePoint).where(KnowledgePoint.course_id==course_id)):
        point.related_ids=list(dict.fromkeys(target.id if x==source.id else x for x in point.related_ids if x!=point.id))
    course.version+=1
    db.commit()
    return view(target)


@app.post('/api/v1/courses/{course_id}/knowledge/suggestions')
def knowledge_suggestions(course_id: str,db: DB,user: USER):
    """Return semantic duplicate candidates using real embeddings; user must explicitly merge them."""
    course_owned(db,course_id,user)
    points=list(db.scalars(select(KnowledgePoint).where(KnowledgePoint.course_id==course_id)))[:80]
    if len(points)<2:
        return []
    from .providers import embeddings
    import math
    vectors=[]
    for start in range(0,len(points),10):
        vectors.extend(embeddings(course_id,[p.name for p in points[start:start+10]]))
    result=[]
    for i in range(len(points)):
        for j in range(i+1,len(points)):
            a,b=vectors[i],vectors[j]
            similarity=sum(x*y for x,y in zip(a,b))/max(1e-12,math.sqrt(sum(x*x for x in a)*sum(y*y for y in b)))
            if similarity>=.85:
                result.append({'source':points[i].id,'target':points[j].id,'names':[points[i].name,points[j].name],'similarity':similarity,'requires_confirmation':True})
    return result


def analysis_payload(db,course,weights):
    """Compute confirmed history plus separate material trial for owned course and weights without changing persistence."""
    docs=[view(d,('storage_key',)) for d in db.scalars(select(Document).where(Document.course_id==course.id,Document.state!='deleted'))]
    for doc in docs:
        doc['trust']=float(doc['trust'])
        if doc['total_score'] is not None:
            doc['total_score']=float(doc['total_score'])
    points=[view(k) for k in db.scalars(select(KnowledgePoint).where(KnowledgePoint.course_id==course.id))]
    target={k:getattr(course,k) for k in ('name','teacher','syllabus_version','exam_date')}
    payload=calculate(target,[d for d in docs if d['confirmed']],points,weights)
    from .analysis_preview import preview
    estimate=preview(target,docs,points,weights)
    for item in payload['rows']:
        item['estimate']=estimate['rows'].get(item['knowledge_id'])
    payload['available_source_count']=estimate['source_count']
    payload['warning']+=f' 另按 {estimate["source_count"]} 份现有资料提供试算，未确认或不完整资料不计为正式历史考频。'
    return payload


def store_analysis(db,course,weights):
    """Stage deterministic current course/weights snapshot in db; caller owns the course lock and commit."""
    payload=analysis_payload(db,course,weights)
    row=Analysis(course_id=course.id,input_version=course.version,payload=payload)
    db.add(row)
    db.flush()
    return row


@app.post('/api/v1/courses/{course_id}/analysis')
def analysis_create(course_id: str,weights: Weights,db: DB,user: USER):
    """Compute deterministic current-version scores for owned course_id using weights; commit its evidence snapshot."""
    course=course_owned(db,course_id,user,True)
    row=store_analysis(db,course,weights)
    db.commit()
    return view(row)


@app.get('/api/v1/courses/{course_id}/answer-style')
def answer_style_read(course_id:str,db:DB,user:USER):
    """Return owned course_id's bounded answer-style samples; no external processing or shared-school inference."""
    course=course_owned(db,course_id,user)
    from .answer_style import profile
    return profile(db,course)


@app.post('/api/v1/courses/{course_id}/documents/{document_id}/repair',status_code=202)
def repair_document(course_id:str,document_id:str,db:DB,user:USER):
    """Queue one bounded automatic-repair pass for owned current document_id; reuse active extraction and keep confirmation manual."""
    course_owned(db,course_id,user,True)
    doc=scoped(db,Document,document_id,course_id)
    if doc.extraction.get('repair_summary',{}).get('policy')=='automatic-once-v1':
        return {'job_id':None,'status':'automatic_processing_finished'}
    if doc.confirmed or doc.state=='deleted' or not doc.extraction.get('unresolved'):
        raise HTTPException(409,'没有可自动补全的未确认候选')
    active=db.scalar(select(Job).where(Job.resource_id==doc.id,Job.course_id==course_id,
        Job.kind=='extract',Job.state.in_(['queued','running']),Job.input['revision'].as_integer()==doc.revision))
    if active:
        return {'job_id':active.id,'status':'already_processing'}
    previous=db.scalar(select(Job).where(Job.resource_id==doc.id,Job.course_id==course_id,Job.kind=='extract',
        Job.input['revision'].as_integer()==doc.revision,Job.input['repair_only'].as_boolean().is_(True)).order_by(Job.created_at.desc()))
    if previous:
        return {'job_id':previous.id,'status':'already_processed'}
    from .document_tasks import admit_job
    admit_job(db,user)
    job=enqueue(db,course_id,'extract',doc.id,{'revision':doc.revision,'repair_only':True})
    db.commit()
    wake()
    return {'job_id':job.id,'status':'queued'}


@app.get('/api/v1/courses/{course_id}/analysis')
def analysis_read(course_id: str,db: DB,user: USER):
    """Return newest evidence snapshot and stale flag relative to course version, or null if absent."""
    course=course_owned(db,course_id,user)
    row=db.scalar(select(Analysis).where(Analysis.course_id==course_id).order_by(Analysis.created_at.desc()))
    if not row:
        return None
    stale=row.input_version!=course.version
    payload=analysis_payload(db,course,Weights(**row.payload['weights'])) if stale or 'available_source_count' not in row.payload else row.payload
    return {**view(row),'payload':payload,'stale':stale}


@app.post('/api/v1/courses/{course_id}/generate',status_code=202)
def generate_api(course_id: str,command: GenerationRequest,db: DB,user: USER):
    """Queue answer/variant graph for an owned confirmed question; return durable job ID."""
    course_owned(db,course_id,user,True)
    question=scoped(db,Question,command.question_id,course_id)
    if not question.confirmed:
        raise HTTPException(409,'请先确认试题')
    existing=db.scalar(select(Job).where(Job.course_id==course_id,Job.resource_id==question.id,Job.kind=='generate',
        Job.input['kind'].as_string()==command.kind,Job.state.in_(['queued','running'])))
    if existing:
        return {'job_id':existing.id}
    payload=command.model_dump()
    if command.kind=='variant':
        # Older clients specify the target directly. The UI sends an explicit variation_mode.
        if 'variation_mode' not in command.model_fields_set and {'type','difficulty'} & command.model_fields_set:
            payload['variation_mode']='structure'
        if payload['variation_mode']=='integrated_structure':
            payload.update(type=question.content['type'],difficulty='medium')
        from .generation_specs import build
        try:payload['generation_spec']=build(db,course_id,question,payload)
        except ValueError as exc:raise HTTPException(409,str(exc)) from exc
    from .ai_budget import check_admission
    from .quality import local_answer
    from .study_automation import grounding
    course=db.get(Course,course_id)
    if command.kind=='answer':
        payload.update(type=question.content['type'],difficulty=question.content.get('difficulty','medium'))
    if command.kind!='answer' or not local_answer({**payload,'question':question.content,'evidence':grounding(db,course,question)}):
        try:check_admission(db,course)
        except ValueError as exc:raise HTTPException(429,str(exc)) from exc
    job=enqueue(db,course_id,'generate',question.id,payload)
    if command.kind=='answer':
        question.content={**question.content,'auto_solution':{'state':'queued','job_id':job.id}}
    db.commit()
    wake()
    return {'job_id':job.id}


@app.get('/api/v1/courses/{course_id}/exams')
def exams_list(course_id: str,db: DB,user: USER):
    """Return safe exam views for the private course; unsubmitted answers remain hidden."""
    course_owned(db,course_id,user)
    return [exam_view(e) for e in db.scalars(select(Exam).where(Exam.course_id==course_id).order_by(Exam.created_at.desc()))]


@app.post('/api/v1/courses/{course_id}/exams',status_code=201)
def exam_create_api(course_id: str,command: ExamCreate,db: DB,user: USER):
    """Select and freeze a private timed exam from command strategy; return answer-safe DTO."""
    course=course_owned(db,course_id,user,True)
    exam=create_exam(db,course,command)
    db.commit()
    return exam_view(exam)


@app.put('/api/v1/courses/{course_id}/exams/{exam_id}/responses')
def exam_save(course_id: str,exam_id: str,command: ResponseSave,db: DB,user: USER):
    """CAS-save bounded responses before deadline; reject foreign item IDs and post-submit changes."""
    course_owned(db,course_id,user,True)
    exam=scoped(db,Exam,exam_id,course_id)
    if exam.state!='in_progress' or exam.deadline.replace(tzinfo=timezone.utc)<=now():
        raise HTTPException(409,'考试已结束，请交卷')
    if exam.save_version!=command.expected_version:
        raise HTTPException(409,'答卷已更新，请刷新')
    if not set(command.responses).issubset({i['id'] for i in exam.items}) or any(len(v)>20000 for v in command.responses.values()):
        raise HTTPException(422,'答卷题目或长度无效')
    exam.responses={**exam.responses,**command.responses}
    exam.save_version+=1
    db.commit()
    return exam_view(exam)


@app.post('/api/v1/courses/{course_id}/exams/{exam_id}/submit',status_code=202)
def exam_submit(course_id: str,exam_id: str,db: DB,user: USER):
    """Atomically freeze existing autosaved answers and enqueue grading once; repeated submit returns original job."""
    course_owned(db,course_id,user,True)
    exam=scoped(db,Exam,exam_id,course_id)
    old=db.scalar(select(Job).where(Job.course_id==course_id,Job.resource_id==exam_id,Job.kind=='grade').order_by(Job.created_at.desc()))
    if exam.state!='in_progress':
        return {'job_id':old.id if old else None,'state':exam.state}
    exam.state='submitted'
    exam.submitted_at=now()
    job=enqueue(db,course_id,'grade',exam.id)
    db.commit()
    wake()
    return {'job_id':job.id,'state':exam.state}


@app.get('/api/v1/courses/{course_id}/wrong-questions')
def wrong_list(course_id: str,db: DB,user: USER):
    """Return wrong-question history grouped by canonical question knowledge labels."""
    course_owned(db,course_id,user)
    rows=[]
    for wrong in db.scalars(select(WrongQuestion).where(WrongQuestion.course_id==course_id)):
        question=db.get(Question,wrong.question_id)
        rows.append({**view(wrong),'question':question.content if question else None})
    return rows


@app.put('/api/v1/courses/{course_id}/wrong-questions/{wrong_id}')
def wrong_update(course_id: str,wrong_id: str,db: DB,user: USER,mastered: bool = True):
    """Set manual mastery state for one owned wrong-question record without deleting its history."""
    course_owned(db,course_id,user,True)
    row=scoped(db,WrongQuestion,wrong_id,course_id)
    row.mastered=mastered
    db.commit()
    return view(row)


class PlanCreate(BaseModel):
    """Exam date entered at planning time; optional fields preserve existing API callers using saved dates/query minutes."""
    exam_date:date | None=None
    minutes:int=Field(default=60,ge=10,le=480)


@app.post('/api/v1/courses/{course_id}/study-plan')
def plan_create(course_id: str,db: DB,user: USER,minutes: int = 60,command:PlanCreate | None=None):
    """Build/rebuild a private daily plan using course exam date, priority snapshot and completion history."""
    if not 10<=minutes<=480:
        raise HTTPException(422,'每日复习时间需为 10～480 分钟')
    course=course_owned(db,course_id,user,True)
    if command and command.exam_date:
        from zoneinfo import ZoneInfo
        if command.exam_date<now().astimezone(ZoneInfo('Asia/Shanghai')).date():
            raise HTTPException(422,'考试日期不能早于今天')
        exam_date=command.exam_date.isoformat()
        if exam_date!=course.exam_date:
            previous=db.scalar(select(Analysis).where(Analysis.course_id==course.id).order_by(Analysis.created_at.desc()))
            current=previous and previous.input_version==course.version
            course.exam_date=exam_date
            course.version+=1
            if current:
                store_analysis(db,course,Weights(**previous.payload['weights']))
    if command and 'minutes' in command.model_fields_set:
        minutes=command.minutes
    plan=build_plan(db,course,minutes)
    db.commit()
    return view(plan)


@app.get('/api/v1/courses/{course_id}/study-plan')
def plan_read(course_id: str,db: DB,user: USER):
    """Return newest private study plan or null when no plan exists."""
    course_owned(db,course_id,user)
    row=db.scalar(select(StudyPlan).where(StudyPlan.course_id==course_id).order_by(StudyPlan.created_at.desc()))
    return view(row) if row else None


class PlanUpdate(BaseModel):
    """One study task completion update."""
    item_id: str
    state: str = Field(pattern='^(todo|done|deferred)$')


@app.put('/api/v1/courses/{course_id}/study-plan/{plan_id}')
def plan_update(course_id: str,plan_id: str,command: PlanUpdate,db: DB,user: USER):
    """Change a scoped plan task status, preserving all other task data and historical plans."""
    course_owned(db,course_id,user,True)
    row=scoped(db,StudyPlan,plan_id,course_id)
    if not any(x['id']==command.item_id for x in row.items):
        raise HTTPException(404,'任务不存在')
    row.items=[{**x,'state':command.state} if x['id']==command.item_id else x for x in row.items]
    db.commit()
    return view(row)


@app.get('/api/v1/frontend-version')
def frontend_build():
    """Return a public build identifier with no-store headers, letting open clients offer an explicit safe refresh after deployment."""
    from .frontend_delivery import frontend_version
    return JSONResponse(frontend_version(),headers={'Cache-Control':'no-store'})


if Path('frontend/dist').exists():
    from .frontend_delivery import FrontendFiles
    app.mount('/',FrontendFiles(directory='frontend/dist',html=True),name='frontend')
