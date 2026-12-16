"""Owner-scoped sprint orchestration; models generate content, Python controls ranking/budgets."""
from pydantic import BaseModel, Field, ConfigDict
from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from .sharing_api import DB, USER
from .auth import course_owned
from .models import Document, KnowledgePoint, Question, SprintReport, Job,Exam,now
from .learning import profile
from .sprint import SprintInput, calculate, fingerprint, backtest, today
from .jobs import enqueue, wake

router=APIRouter(prefix='/api/v1/courses/{course_id}/sprint',tags=['exam-sprint'])


def inputs(db,course):
    """Read db rows for owned course, returning private source/knowledge/question snapshots, learning profile and comparison metadata."""
    docs=[]
    for doc in db.scalars(select(Document).where(Document.course_id==course.id,Document.state!='deleted')):
        item={c.name:getattr(doc,c.name) for c in doc.__table__.columns if c.name not in ('storage_key','file_blob_id','created_at')}
        item['trust']=float(doc.trust)
        item['total_score']=float(doc.total_score) if doc.total_score is not None else None
        docs.append(item)
    points=[{'id':p.id,'name':p.name,'aliases':p.aliases} for p in db.scalars(select(KnowledgePoint).where(KnowledgePoint.course_id==course.id))]
    bank=[{'id':q.id,'document_id':q.document_id,'origin':q.origin,'confirmed':q.confirmed,'content':q.content} for q in db.scalars(select(Question).where(Question.course_id==course.id))]
    personal=profile(db,course)
    target={key:getattr(course,key) for key in ('teacher','syllabus_version','exam_type','school','semester')}
    return docs,points,bank,personal,target


def latest(db,course):
    """Return latest SprintReport in db for owned course or None; never mix it with formal Analysis rows."""
    return db.scalar(select(SprintReport).where(SprintReport.course_id==course.id).order_by(SprintReport.created_at.desc(),SprintReport.id))


def dto(row,stale=False):
    """Serialize owned report row and stale flag without private runtime identifiers or duplicated raw documents."""
    return {'id':row.id,'created_at':row.created_at,'input_version':row.input_version,'stale':stale,'payload':row.payload}


@router.get('')
def read(course_id:str,db:DB,user:USER):
    """Return user-owned course_id's latest sprint and live source/profile/date staleness; no report returns None."""
    course=course_owned(db,course_id,user)
    row=latest(db,course)
    if not row:
        return None
    # Staleness needs revision metadata, not complete pages, extraction trees or a second question bank.
    docs=[dict(item) for item in db.execute(select(Document.id,Document.revision,Document.confirmed,Document.sha256,Document.state).where(Document.course_id==course.id,Document.state!='deleted')).mappings()]
    target={key:getattr(course,key) for key in ('teacher','syllabus_version','exam_type','school','semester')}
    from .sprint import VERSION
    return dto(row,row.payload.get('algorithm_version')!=VERSION or row.input_version!=course.version or row.input_fingerprint!=fingerprint(docs,profile(db,course),target) or row.payload['date']!=today().isoformat())


@router.post('')
def create(course_id:str,command:SprintInput,db:DB,user:USER):
    """Compute/save private sprint for course_id/config command under its owner lock; preserve completed prior stages and use no LLM."""
    course=course_owned(db,course_id,user,True)
    docs,points,bank,personal,target=inputs(db,course)
    previous=latest(db,course)
    completed=[t['id'] for t in previous.payload.get('tasks',[]) if t['state']=='done'] if previous else []
    payload=calculate(docs,points,bank,personal,target,command,completed=completed)
    mark=fingerprint(docs,personal,target)
    if previous and previous.input_fingerprint==mark and previous.input_version==course.version and previous.payload==payload:
        return dto(previous)
    row=SprintReport(course_id=course.id,input_version=course.version,input_fingerprint=mark,payload=payload)
    db.add(row)
    db.commit()
    return dto(row)


class Completion(BaseModel):
    """One existing task's state; extra client-supplied report data is rejected."""
    model_config=ConfigDict(extra='forbid')
    task_id:str=Field(max_length=40)
    done:bool


@router.put('/{report_id}/tasks')
def complete(course_id:str,report_id:str,command:Completion,db:DB,user:USER):
    """Set command task completion in owned report_id/course_id; invalid IDs return 404 with no mutations."""
    course=course_owned(db,course_id,user,True)
    row=db.get(SprintReport,report_id)
    if not row or row.course_id!=course.id or not any(t['id']==command.task_id for t in row.payload['tasks']):
        raise HTTPException(404,'冲刺任务不存在')
    row.payload={**row.payload,'tasks':[{**t,'state':('done' if command.done else 'todo')} if t['id']==command.task_id else t for t in row.payload['tasks']]}
    db.commit()
    return dto(row)


class BacktestInput(BaseModel):
    """Strictly earlier training cutoff and later validation year, with bounded ranked cutoff."""
    model_config=ConfigDict(extra='forbid')
    cutoff:int=Field(ge=1950,le=2100)
    holdout_year:int=Field(ge=1951,le=2100)
    k:int=Field(default=10,ge=1,le=50)


@router.post('/backtest')
def replay(course_id:str,command:BacktestInput,db:DB,user:USER):
    """Replay course_id's own dated historical sources using command split; future data/profile never reaches ranking."""
    course=course_owned(db,course_id,user)
    docs,points,bank,personal,target=inputs(db,course)
    try:
        return backtest(docs,points,bank,target,SprintInput(),command.cutoff,command.holdout_year,command.k)
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc


@router.get('/backtest-options')
def replay_options(course_id:str,db:DB,user:USER):
    """Return owned course's zero-model eligible dates and exclusion reasons before running a historical split."""
    from .history_sources import prepare
    course=course_owned(db,course_id,user)
    docs,points,bank,personal,target=inputs(db,course)
    dated,audit=prepare(docs,target)
    return {'years':sorted({d['year'] for d in dated}),'sources':audit}


class TrainInput(BaseModel):
    """Bounded generation batch; request_key allows repeat clicks/retries to observe the same five jobs."""
    model_config=ConfigDict(extra='forbid')
    question_id:str=Field(max_length=36)
    request_key:str=Field(min_length=8,max_length=80,pattern=r'^[A-Za-z0-9_-]+$')
    count:int=Field(default=1,ge=1,le=5)


class SprintExamInput(BaseModel):
    """Private core self-check; S-only requires actual S-level historical evidence."""
    focus:str=Field(default='selected',pattern='^(selected|s_level)$')
    count:int=Field(default=10,ge=1,le=30)
    minutes:int=Field(default=20,ge=1,le=180)


@router.post('/exam',status_code=201)
def exam(course_id:str,command:SprintExamInput,db:DB,user:USER):
    """Freeze selected/S-level question items for owned course_id using command's timer; approximate historical type mix with explicit shortages, never return solutions before submission."""
    from collections import Counter
    from .schemas import ExamCreate
    from .study import create_exam,exam_view
    course=course_owned(db,course_id,user,True)
    report=latest(db,course)
    from datetime import timezone
    existing=list(db.scalars(select(Exam).where(Exam.course_id==course.id,Exam.state=='in_progress').order_by(Exam.created_at.desc())))
    for prior in existing:
        meta=prior.selection_meta or {}
        if meta.get('sprint_report_id') and meta.get('focus','s_level' if 'S 级' in prior.title else 'selected')==command.focus and prior.deadline.replace(tzinfo=timezone.utc)>now():
            return {**exam_view(prior),'selection_meta':meta,'resumed':True}
    if not report or report.input_version!=course.version:
        raise HTTPException(409,'请先更新本课程速通方案')
    rows=[r for r in report.payload['rows'] if not r['excluded'] and not r['conflict'] and (r['band']=='S' if command.focus=='s_level' else r['name'] in report.payload['selected_knowledge'])]
    if not rows:
        raise HTTPException(409,'当前没有符合条件的核心考点；资料不足时不会虚构 S 级考点')
    created=create_exam(db,course,ExamCreate(mode='knowledge',knowledge_ids=[r['knowledge_id'] for r in rows][:30],count=30,minutes=command.minutes))
    types=report.payload['config']['types']
    from .shared_analysis import question_key
    unique={}
    for item in created.items:
        if not types or item['content']['type'] in types:
            unique.setdefault(question_key(item['content']),item)
    pool=list(unique.values())
    evidence={ (e['document_id'],e['source']['page'],e['stem']):e['type'] for r in rows for e in r['evidence'] if e['fact']=='confirmed_history'}
    frequencies=Counter(evidence.values()) or Counter(item['content']['type'] for item in pool)
    selected=[]
    while pool and len(selected)<command.count:
        actual=Counter(item['content']['type'] for item in selected)
        # Largest historical proportion deficit first; missing types fall back to available candidates.
        best=max(range(len(pool)),key=lambda i:(frequencies[pool[i]['content']['type']]/max(1,sum(frequencies.values()))*(len(selected)+1)-actual[pool[i]['content']['type']],-i))
        selected.append(pool.pop(best))
    if not selected:
        raise HTTPException(409,'当前核心题还缺少分值、答案或评分点，暂时无法计分自测')
    created.items=selected
    created.title=course.name+(' · S 级考点自测' if command.focus=='s_level' else ' · 核心考点限时自测')
    created.selection_meta={'strategy':'sprint-type-deficit-v1','sprint_report_id':report.id,'focus':command.focus,'historical_types':dict(frequencies),
        'requested_count':command.count,'available_unique':len(unique),
        'actual_types':dict(Counter(item['content']['type'] for item in selected)),
        'notice':'从当前可计分候选池按历史题型比例近似选择；资料缺失时使用实际可用题型，不是完整原卷复现。'}
    db.commit()
    return {**exam_view(created),'selection_meta':created.selection_meta}


@router.post('/train',status_code=202)
def train(course_id:str,command:TrainInput,db:DB,user:USER):
    """Queue/reuse command's staged variants for an owned confirmed original; count/key changes are rejected for an existing batch."""
    course=course_owned(db,course_id,user,True)
    question=db.get(Question,command.question_id)
    if not question or question.course_id!=course.id or not question.confirmed or question.origin!='historical' or question.content.get('_source_stale'):
        raise HTTPException(404,'可练习原题不存在')
    existing=list(db.scalars(select(Job).where(Job.course_id==course.id,Job.kind=='generate',Job.state!='retried',Job.input['sprint_batch'].as_string()==command.request_key).order_by(Job.created_at,Job.id)))
    if existing:
        if len(existing)!=command.count or any(j.resource_id!=question.id for j in existing):
            raise HTTPException(409,'这组练习已提交，请使用新的一组练习')
        return {'job_ids':[j.id for j in existing],'reused':True}
    jobs=[]
    from .ai_budget import check_admission
    try:check_admission(db,course)
    except ValueError as exc:raise HTTPException(429,str(exc)) from exc
    original_type=question.content['type']
    for i in range(command.count):
        from .document_tasks import admit_job
        admit_job(db,user)
        kind=original_type if i<2 else 'choice' if i==2 else 'short' if i==3 else 'calculation' if original_type in ('fill','calculation','proof') else 'essay'
        mode='same_type' if i<2 else 'cross_type' if i<4 else 'application'
        job=enqueue(db,course.id,'generate',question.id,{'kind':'variant','type':kind,'difficulty':question.content.get('difficulty','medium'),
            'sprint_batch':command.request_key,'training_mode':mode,'batch_slot':i+1})
        jobs.append(job.id)
    db.commit()
    wake()
    return {'job_ids':jobs,'reused':False}
