"""Course-locked extraction scheduling and current-revision document progress projections."""
from sqlalchemy import select,func
from .models import Document,Job
from .jobs import enqueue
from copy import deepcopy


def resume_result(result):
    """Copy result's current checkpoint for an explicit retry, preserving successes and resetting bounded failure counters; return safe empty state for legacy tasks."""
    if result.get('review_retryable') and result.get('generation_checkpoint'):
        return {'generation_checkpoint':deepcopy(result['generation_checkpoint'])}
    if result.get('extraction',{}).get('version')!=4:
        return {}
    copied=deepcopy(result)
    for unit in copied['extraction']['segments']:
        if unit['output'] is None:
            unit['failures']=0
    return copied


def admit_job(db,user_id):
    """Serialize queue admission for user_id in db transaction; reject excess pending jobs without changing existing uploads."""
    from .models import Course
    from .config import settings
    from fastapi import HTTPException
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext('passai:admit:'+user_id))))
    count=db.scalar(select(func.count()).select_from(Job).join(Course,Course.id==Job.course_id).where(
        Course.owner_id==user_id,Job.state.in_(['queued','running'])))
    if count>=settings.max_pending_jobs_per_user:
        raise HTTPException(429,'待处理资料已达上限，请等待部分任务完成后再上传或提取；已上传资料保留')


def request_extraction(db,doc,force=False):
    """Queue or reuse current-revision parsing/extraction for doc under caller's course lock; preserve confirmed content and return disposition."""
    if doc.confirmed:
        return {'document_id':doc.id,'filename':doc.filename,'status':'skipped_confirmed','job_id':None}
    active=db.scalar(select(Job).where(Job.course_id==doc.course_id,Job.resource_id==doc.id,
        Job.kind.in_(['parse','extract','vision']),Job.state.in_(['queued','running']),
        Job.input['revision'].as_integer()==doc.revision).order_by(Job.created_at.desc()))
    if active:
        if active.kind=='parse':
            active.input={**active.input,'extract_after_parse':True}
        return {'document_id':doc.id,'filename':doc.filename,'status':'already_processing','job_id':active.id}
    completed=db.scalar(select(Job).where(Job.course_id==doc.course_id,Job.resource_id==doc.id,
        Job.kind=='extract',Job.state=='succeeded',Job.input['revision'].as_integer()==doc.revision)
        .order_by(Job.created_at.desc()).limit(1))
    if completed and not force and (doc.kind!='paper' or doc.extraction.get('questions')):
        return {'document_id':doc.id,'filename':doc.filename,'status':'skipped_completed','job_id':completed.id}
    kind='extract' if doc.pages else 'parse'
    from .models import Course
    admit_job(db,db.get(Course,doc.course_id).owner_id)
    previous=db.scalar(select(Job).where(Job.resource_id==doc.id,Job.course_id==doc.course_id,
        Job.kind=='parse',Job.input['revision'].as_integer()==doc.revision).order_by(Job.created_at.desc())) if kind=='parse' else None
    job=enqueue(db,doc.course_id,kind,doc.id,{'revision':doc.revision,'extract_after_parse':True,
        'auto_classify':bool(previous and previous.input.get('auto_classify'))})
    if kind=='extract' and not force:
        previous=db.scalar(select(Job).where(Job.resource_id==doc.id,Job.kind=='extract',Job.id!=job.id,
            Job.input['revision'].as_integer()==doc.revision).order_by(Job.created_at.desc()).limit(1))
        if previous and previous.state in ('failed','retried'):
            job.result=resume_result(previous.result)
    return {'document_id':doc.id,'filename':doc.filename,'status':'queued','job_id':job.id}


def current_progress(db,course_id):
    """Return latest parse/extract/index job DTO per current document revision in owned course_id, excluding obsolete failures and lease inputs."""
    latest=select(Job.id,func.row_number().over(partition_by=Job.resource_id,order_by=(Job.created_at.desc(),Job.id.desc())).label('position')).join(Document,Document.id==Job.resource_id).where(Job.course_id==course_id,
        Document.course_id==course_id,Document.state!='deleted',Job.kind.in_(['parse','extract','index','vision']),
        Job.input['revision'].as_integer()==Document.revision).subquery()
    query=select(Job).join(latest,latest.c.id==Job.id).where(latest.c.position==1)
    return {job.resource_id:{'job_id':job.id,'kind':job.kind,'state':job.state,'error':job.error,'progress':job.result.get('progress')} for job in db.scalars(query)}
