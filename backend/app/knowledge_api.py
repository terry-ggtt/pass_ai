"""Live-authorized shared course knowledge, reviewable normalization and own contribution totals."""
from typing import Literal
from fastapi import APIRouter,HTTPException
from pydantic import BaseModel,Field,ConfigDict
from sqlalchemy import select,func
from .sharing_api import DB,USER
from .models import Course,SharedCourse,SharedCorrection,SharedAlias,MaterialGrant,Document,MaterialUse,now
from .campus_policy import member,readable,readable_grants,require_operator
from .shared_kb import normalized_sources,schedule_projection,search_shared,aliases,canonical_name
from .shared_analysis import deduplicate,unique_questions,analyze_sources
from .schemas import Weights

router=APIRouter(prefix='/api/v1',tags=['knowledge-base'])


class AnalysisInput(BaseModel):
    """Explicit authorized cohort selection and target context; defaults never infer course equality from names."""
    compare_ids:list[str]=Field(default_factory=list,max_length=10)
    exam_date:str=Field(default='',pattern=r'^(|\d{4}-\d{2}-\d{2})$')
    teacher:str=Field(default='',max_length=120)
    syllabus_version:str=Field(default='',max_length=80)
    weights:Weights=Field(default_factory=Weights)


class SearchInput(BaseModel):
    """Bounded semantic query in one authorized course namespace."""
    query:str=Field(min_length=1,max_length=500)


class CorrectionInput(BaseModel):
    """Version-bound paper duplicate or course-local knowledge alias proposed for independent review."""
    model_config=ConfigDict(extra='forbid')
    kind:Literal['knowledge_alias','paper_duplicate']
    alias:str=Field(default='',max_length=120)
    canonical:str=Field(default='',max_length=120)
    sources:list[dict]=Field(default_factory=list,max_length=2)


class Decision(BaseModel):
    """Independent correction review; rejection requires a human-readable reason."""
    decision:Literal['approved','rejected']
    reason:str=Field(default='',max_length=300)


def duplicate_links(db,ids):
    """Return accepted duplicate proposals in authorized ids; dedup also checks their source revisions."""
    return [r.payload for r in db.scalars(select(SharedCorrection).where(SharedCorrection.shared_course_id.in_(ids),
        SharedCorrection.kind=='paper_duplicate',SharedCorrection.status=='approved'))]


@router.get('/shared-courses/{course_id}/knowledge-base')
def knowledge_base(course_id:str,db:DB,user:USER):
    """Return de-duplicated bank and source manifest for current member user; revoked snapshots never appear."""
    sources=normalized_sources(db,user,[course_id])
    papers=deduplicate(sources,duplicate_links(db,[course_id]))
    approved=db.execute(readable_grants(db,user).where(SharedCourse.id==course_id)).all()
    names=sorted({n for s in sources for q in s['extraction'].get('questions',[]) for n in q.get('knowledge',[])} |
        {signal['knowledge'] for s in sources for signal in s['extraction'].get('signals',[])})
    return {'sources':[{k:s[k] for k in ('grant_id','revision','filename','kind','year','teacher','semester','provenance_kind','confirmed')} for s in sources],
        'approved_count':len(approved),'indexed_count':len(sources),'canonical_count':len(papers),
        'questions':unique_questions(papers),'knowledge_names':names,'aliases':aliases(db,[course_id])[course_id],
        'notice':'仅审核通过且索引完成的当前版本参与；相同试卷只计一次，未确认试题不进入历史统计。'}


@router.post('/shared-courses/{course_id}/knowledge-base/refresh')
def refresh(course_id:str,db:DB,user:USER):
    """Schedule missing current projections idempotently for member user; return source/job states without private IDs."""
    member(db,user,course_id)
    result=[]
    rows=db.execute(readable_grants(db,user).where(SharedCourse.id==course_id).order_by(Document.course_id,Document.id)).all()
    for grant,doc,shared in rows:
        db.scalar(select(Course).where(Course.id==doc.course_id).with_for_update())
        # Refresh after waiting for approval/edit/revocation locks before scheduling a projection.
        grant,doc,shared=readable(db,user,grant.id)
        projection=schedule_projection(db,grant,doc)
        result.append({'grant_id':grant.id,'revision':doc.revision,'status':projection.status})
    db.commit()
    return result


@router.post('/shared-courses/{course_id}/search')
def search(course_id:str,command:SearchInput,db:DB,user:USER):
    """Search shared vectors for member user; returned citations undergo current authorization after recall."""
    return search_shared(db,user,course_id,command.query)


@router.post('/shared-courses/{course_id}/analysis')
def analysis(course_id:str,command:AnalysisInput,db:DB,user:USER):
    """Aggregate only explicitly joined compatible course cohorts; return overall and teacher/semester evidence comparisons."""
    primary=member(db,user,course_id)
    ids=list(dict.fromkeys([course_id,*command.compare_ids]))
    for identifier in ids:
        other=member(db,user,identifier)
        if identifier!=course_id and (not primary.course_code or (other.university_id,other.course_code,other.major)!=(primary.university_id,primary.course_code,primary.major)):
            raise HTTPException(422,'跨学期比较须同高校、相同课程编号与专业，并加入各课程')
    if command.exam_date:
        from datetime import date
        try:
            date.fromisoformat(command.exam_date)
        except ValueError:
            raise HTTPException(422,'考试日期无效')
    sources=normalized_sources(db,user,ids)
    target=command.model_dump(exclude={'weights','compare_ids'})
    target['teacher']=command.teacher or primary.teacher
    result=analyze_sources(sources,target,command.weights,duplicate_links(db,ids))
    result['cohorts']=[{'id':identifier,'teacher':db.get(SharedCourse,identifier).teacher,'semester':db.get(SharedCourse,identifier).semester,
        'analysis':analyze_sources([s for s in sources if s['shared_course_id']==identifier],target,command.weights,duplicate_links(db,[identifier]))} for identifier in ids]
    return result


def validate_correction(db,user,course_id,kind,payload):
    """Validate alias membership/cycles or current readable paper refs; raise 422/409 on invalid or stale evidence."""
    if kind=='knowledge_alias':
        alias,canonical=payload.get('alias','').strip(),payload.get('canonical','').strip()
        sources=normalized_sources(db,user,[course_id])
        names={name for s in sources for q in s['extraction'].get('questions',[]) for name in q.get('knowledge',[])} | {
            signal['knowledge'] for s in sources for signal in s['extraction'].get('signals',[])}
        if not alias or not canonical or alias==canonical or alias not in names or canonical not in names:
            raise HTTPException(422,'请选择知识库中两个不同知识点名称')
        mapping=aliases(db,[course_id])[course_id]
        mapping[alias]=canonical
        try:
            canonical_name(alias,mapping)
        except ValueError:
            raise HTTPException(422,'知识点合并形成循环')
    else:
        refs=payload.get('sources',[])
        if len(refs)!=2 or refs[0].get('grant_id')==refs[1].get('grant_id'):
            raise HTTPException(422,'请选择两份不同资料')
        for ref in refs:
            grant,doc,shared=readable(db,user,ref.get('grant_id',''))
            if shared.id!=course_id or doc.kind!='paper' or doc.revision!=ref.get('revision'):
                raise HTTPException(409,'试卷版本或课程不匹配')


@router.post('/shared-courses/{course_id}/corrections',status_code=201)
def propose(course_id:str,command:CorrectionInput,db:DB,user:USER):
    """Persist user proposal in course_id without changing statistics before independent approval."""
    member(db,user,course_id)
    payload=command.model_dump(exclude={'kind'})
    validate_correction(db,user,course_id,command.kind,payload)
    row=SharedCorrection(shared_course_id=course_id,proposer_id=user,kind=command.kind,payload=payload)
    db.add(row)
    db.commit()
    return {'id':row.id,'status':row.status}


@router.get('/moderation/knowledge-corrections')
def correction_queue(db:DB,user:USER):
    """Return pending shared-only correction proposals to operator user; includes no private learning records."""
    require_operator(db,user)
    return [{'id':r.id,'shared_course_id':r.shared_course_id,'kind':r.kind,'payload':r.payload} for r in db.scalars(
        select(SharedCorrection).where(SharedCorrection.status=='pending').order_by(SharedCorrection.created_at).limit(100))]


@router.post('/moderation/knowledge-corrections/{correction_id}')
def review(correction_id:str,command:Decision,db:DB,user:USER):
    """Apply independently reviewed correction_id transactionally; recheck proposer access and current evidence before publication."""
    require_operator(db,user)
    row=db.scalar(select(SharedCorrection).where(SharedCorrection.id==correction_id).with_for_update())
    if not row or row.status!='pending':
        raise HTTPException(409,'纠错不存在或已审核')
    if row.proposer_id==user:
        raise HTTPException(403,'不能审核自己的纠错')
    # Serialize alias edits in one course, preventing concurrent cycle creation.
    db.scalar(select(SharedCourse).where(SharedCourse.id==row.shared_course_id).with_for_update())
    if command.decision=='approved':
        member(db,row.proposer_id,row.shared_course_id)
        validate_correction(db,row.proposer_id,row.shared_course_id,row.kind,row.payload)
        if row.kind=='knowledge_alias':
            existing=db.scalar(select(SharedAlias).where(SharedAlias.shared_course_id==row.shared_course_id,SharedAlias.alias==row.payload['alias']))
            if existing:
                existing.canonical=row.payload['canonical']
                existing.correction_id=row.id
            else:
                db.add(SharedAlias(shared_course_id=row.shared_course_id,alias=row.payload['alias'],canonical=row.payload['canonical'],correction_id=row.id))
    elif not command.reason.strip():
        raise HTTPException(422,'拒绝须说明原因')
    row.status=command.decision
    row.reviewer_id=user
    row.reviewed_at=now()
    row.reason=command.reason
    db.commit()
    return {'id':row.id,'status':row.status}


@router.get('/contributions/me')
def contributions(db:DB,user:USER):
    """Return only caller's contribution aggregates; distinct accepted uploads and daily non-author uses exclude duplicate review events."""
    docs=list(db.scalars(select(Document).join(Course).where(Course.owner_id==user,Document.state!='deleted',Course.deleted.is_(False))))
    own_ids=[d.id for d in docs]
    approved=set(db.scalars(select(MaterialGrant.document_id).where(MaterialGrant.owner_id==user,MaterialGrant.reviewed_revision.is_not(None))))
    return {'effective_uploads':len({d.sha256 for d in docs if d.confirmed}),
        'approved_uploads':len(approved),'uses':db.scalar(select(func.count()).select_from(MaterialUse).where(MaterialUse.document_id.in_(own_ids))) or 0,
        'corrections_submitted':db.scalar(select(func.count()).select_from(SharedCorrection).where(SharedCorrection.proposer_id==user)) or 0,
        'corrections_approved':db.scalar(select(func.count()).select_from(SharedCorrection).where(SharedCorrection.proposer_id==user,SharedCorrection.status=='approved')) or 0,
        'use_definition':'非作者每份上传记录每 UTC 日最多计一次；不展示使用者身份'}
