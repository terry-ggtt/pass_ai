"""Explicit campus course membership, moderated revocable grants and owner document management."""
from hashlib import sha256
import json
import re
from typing import Annotated,Literal
from fastapi import APIRouter,Depends,HTTPException,Query
from fastapi.responses import FileResponse,JSONResponse
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel,Field,ConfigDict
from sqlalchemy import select,update,delete,or_
from .course_names import search_terms
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from .db import get_db
from .auth import current_user,course_owned,scoped
from .models import SharedCourse,CourseMembership,CourseLink,MaterialGrant,Document,Course,Question,Revision,UniversityIdentity,Job,now
from .campus_policy import verified,member,readable,readable_grants,require_operator,identity_valid
from .identity_service import audit
from .assets import file_path
from .campus_api import NO_CACHE

router=APIRouter(prefix='/api/v1',tags=['sharing'])
DB=Annotated[Session,Depends(get_db)]
USER=Annotated[str,Depends(current_user)]


class SharedCourseInput(BaseModel):
    """Course identity includes university, code, major, teacher and semester; never name alone."""
    model_config=ConfigDict(str_strip_whitespace=True,extra='forbid')
    university_id:str
    name:str=Field(min_length=1,max_length=120)
    course_code:str=Field(default='',max_length=80)
    major:str=Field(min_length=1,max_length=120)
    teacher:str=Field(min_length=1,max_length=120)
    semester:str=Field(min_length=1,max_length=80)


class LinkInput(BaseModel):
    """An explicit association, never inferred from course-name equality."""
    shared_course_id:str


class ShareInput(BaseModel):
    """Owner permission request with explicit source/license declaration; public is reserved, not implemented."""
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    visibility:Literal['private','university_course']='private'
    shared_course_id:str | None=None
    description:str=Field(default='',max_length=2000)
    upload_source:str=Field(default='',max_length=300)
    license_note:str=Field(default='',max_length=500)
    authorized:bool=False
    provenance_kind:Literal['teacher','student_notes','ai_inference','unknown']='unknown'


class MaterialDecision(BaseModel):
    """A human must affirm every checklist item before publication; rejection always retains a reason."""
    decision:Literal['approved','rejected']
    expected_revision:int | None=Field(default=None,ge=1)
    course_match:bool=False
    accurate:bool=False
    no_private_information:bool=False
    authorization:bool=False
    duplicate_checked:bool=False
    parsed_text_checked:bool=False
    reason:str=Field(default='',max_length=300)


def catalogue_view(db,course,user_id):
    """Return public-to-campus catalogue metadata and only the caller's membership flag."""
    return {k:getattr(course,k) for k in ('id','university_id','name','course_code','major','teacher','semester')} | {
        'joined':bool(db.scalar(select(CourseMembership.id).where(CourseMembership.user_id==user_id,
            CourseMembership.shared_course_id==course.id,CourseMembership.active.is_(True))))}


def grant_view(grant,doc,course):
    """Return permitted material metadata without private course IDs, blob keys, owner emails or personal study data."""
    return {k:getattr(grant,k) for k in ('id','shared_course_id','visibility','active','status','description','upload_source',
        'license_note','reviewer_id','reviewed_at','rejection_reason','submitted_revision','reviewed_revision','provenance_kind')} | {
        'filename':doc.filename,'kind':doc.kind,'year':doc.year,'course_name':course.name,'semester':course.semester,
        'university_id':course.university_id,'page_count':len(doc.pages),'teacher':course.teacher,
        'major':course.major,'complete':doc.complete,'year':doc.year,'revision':doc.revision,
        'has_reference_answer':bool(doc.kind=='reference_answer' or any(q.get('reference_answer') for q in doc.extraction.get('questions',[])))}


def revoke_document(db,document_id:str):
    """Permanently invalidate current grants for an owned upload; caller holds source course lock."""
    db.execute(update(MaterialGrant).where(MaterialGrant.document_id==document_id,MaterialGrant.active.is_(True)).values(active=False))


def invalidate_revision(db,document_id:str,revision:int):
    """Return active publication to pending review on any source revision change, removing old approved access immediately."""
    db.execute(update(MaterialGrant).where(MaterialGrant.document_id==document_id,MaterialGrant.active.is_(True)).values(
        status='pending',submitted_revision=revision,reviewed_revision=None,reviewer_id=None,reviewed_at=None,rejection_reason='',checks={}))


def set_sharing(db,course,doc,user_id:str,command:ShareInput):
    """Apply owner scope/metadata and create a fresh pending grant; never resurrect a revoked URL or delete upload history."""
    from .models import MaterialReference
    if db.scalar(select(MaterialReference.id).where(MaterialReference.document_id==doc.id)):
        raise HTTPException(403,'引用资料不能再次共享，请由原上传者维护授权')
    doc.description=command.description
    if command.visibility=='private':
        revoke_document(db,doc.id)
        audit(db,user_id,'material_revoke',doc.id)
        return None
    shared=authorize_sharing(db,course,user_id,command)
    revoke_document(db,doc.id)
    grant=MaterialGrant(document_id=doc.id,shared_course_id=shared.id,owner_id=user_id,
        submitted_revision=doc.revision,description=command.description,upload_source=command.upload_source,license_note=command.license_note,provenance_kind=command.provenance_kind)
    db.add(grant)
    db.flush()
    audit(db,user_id,'material_submit',grant.id)
    return grant


def authorize_sharing(db,course,user_id:str,command:ShareInput):
    """Validate permission/license/link before byte storage or grant mutation; return the explicit campus course."""
    missing=[label for label,value in [('对应课程',command.shared_course_id),('传播授权确认',command.authorized),
        ('上传来源',command.upload_source),('传播授权说明',command.license_note)] if not value]
    if missing:
        raise HTTPException(422,'共享资料缺少：'+'、'.join(missing))
    shared=member(db,user_id,command.shared_course_id)
    verified(db,user_id,shared.university_id,True)
    if not db.scalar(select(CourseLink.id).where(CourseLink.course_id==course.id,CourseLink.shared_course_id==shared.id)):
        raise HTTPException(409,'请先将私人课程关联到对应高校课程')
    return shared


@router.get('/shared-courses')
def catalogue(db:DB,user:USER,q:str='',university_id:str | None=None,semester:str='',
              offset:int=Query(0,ge=0),limit:int=Query(100,ge=1,le=100),joined_only:bool=False):
    """Return offset/limit catalogue rows for verified user; q searches names, aliases, code, teacher and major, semester filters exactly, joined_only restricts membership. Reject invalid affiliation/query; never infer enrollment."""
    identity=verified(db,user,university_id)
    if len(q)>160 or len(semester)>80:
        raise HTTPException(422,'查询范围无效')
    query=select(SharedCourse).where(SharedCourse.university_id==identity.university_id)
    if q:
        query=query.where(or_(*[field.contains(q,autoescape=True) for field in (SharedCourse.course_code,SharedCourse.teacher,SharedCourse.major)],
            *[SharedCourse.name.contains(term,autoescape=True) for term in search_terms(q)]))
    if semester:
        query=query.where(SharedCourse.semester==semester)
    if joined_only:
        query=query.where(SharedCourse.id.in_(select(CourseMembership.shared_course_id).where(CourseMembership.user_id==user,CourseMembership.active.is_(True))))
    return [catalogue_view(db,c,user) for c in db.scalars(query.order_by(SharedCourse.created_at.desc(),SharedCourse.id).offset(offset).limit(limit))]


@router.post('/shared-courses',status_code=201)
def catalogue_create(command:SharedCourseInput,db:DB,user:USER):
    """Create campus course under verified affiliation and join its creator; exact duplicate identity returns a conflict."""
    verified(db,user,command.university_id,True)
    values=command.model_dump()
    fingerprint=sha256(json.dumps(values,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    if db.scalar(select(SharedCourse.id).where(SharedCourse.fingerprint==fingerprint)):
        raise HTTPException(409,'同一高校、编号、专业、教师和学期的课程已存在，请选择关联')
    course=SharedCourse(**values,fingerprint=fingerprint,creator_id=user)
    db.add(course)
    try:
        db.flush()
        db.add(CourseMembership(user_id=user,shared_course_id=course.id))
        audit(db,user,'shared_course_create',course.id)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409,'课程已由其他成员创建，请刷新后加入') from exc
    return catalogue_view(db,course,user)


@router.post('/shared-courses/{shared_course_id}/join')
def membership_join(shared_course_id:str,db:DB,user:USER):
    """Activate explicit membership only for a currently verified user of the same university."""
    course=db.get(SharedCourse,shared_course_id)
    if not course:
        raise HTTPException(404,'课程不存在')
    verified(db,user,course.university_id,True)
    record=db.scalar(select(CourseMembership).where(CourseMembership.user_id==user,CourseMembership.shared_course_id==course.id))
    if not record:
        record=CourseMembership(user_id=user,shared_course_id=course.id)
        db.add(record)
    record.active=True
    audit(db,user,'course_join',course.id)
    db.commit()
    return {'joined':True}


@router.delete('/shared-courses/{shared_course_id}/membership')
def membership_leave(shared_course_id:str,db:DB,user:USER):
    """Revoke caller membership and their publication grants for this course; existing reader links then fail live checks."""
    verified(db,user,lock=True)
    db.execute(update(CourseMembership).where(CourseMembership.user_id==user,CourseMembership.shared_course_id==shared_course_id).values(active=False))
    db.execute(update(MaterialGrant).where(MaterialGrant.owner_id==user,MaterialGrant.shared_course_id==shared_course_id).values(active=False))
    audit(db,user,'course_leave',shared_course_id)
    db.commit()
    return {'joined':False}


@router.put('/courses/{course_id}/shared-link')
def course_link(course_id:str,command:LinkInput,db:DB,user:USER):
    """Link an owned private space to an explicitly joined campus course without sharing any learning records."""
    course=course_owned(db,course_id,user,True)
    member(db,user,command.shared_course_id)
    record=db.scalar(select(CourseLink).where(CourseLink.course_id==course.id))
    if record and record.shared_course_id!=command.shared_course_id:
        for document_id in db.scalars(select(Document.id).where(Document.course_id==course.id)):
            revoke_document(db,document_id)
    if not record:
        record=CourseLink(course_id=course.id,shared_course_id=command.shared_course_id)
        db.add(record)
    record.shared_course_id=command.shared_course_id
    audit(db,user,'course_link',course.id,{'shared_course_id':command.shared_course_id})
    db.commit()
    return {'course_id':course.id,'shared_course_id':record.shared_course_id}


@router.get('/courses/{course_id}/sharing')
def owner_sharing(course_id:str,db:DB,user:USER):
    """Return only owner's catalogue association and publication history, including pending/rejected records."""
    course_owned(db,course_id,user)
    link=db.scalar(select(CourseLink).where(CourseLink.course_id==course_id))
    query=select(MaterialGrant,Document,SharedCourse).join(Document,Document.id==MaterialGrant.document_id).join(
        SharedCourse,SharedCourse.id==MaterialGrant.shared_course_id).where(Document.course_id==course_id,MaterialGrant.owner_id==user)
    return {'shared_course_id':link.shared_course_id if link else None,'grants':[
        {**grant_view(g,d,c),'document_id':d.id} for g,d,c in db.execute(query.order_by(MaterialGrant.created_at.desc()))]}


@router.put('/courses/{course_id}/documents/{document_id}/sharing')
def sharing_update(course_id:str,document_id:str,command:ShareInput,db:DB,user:USER):
    """Switch owner upload between private and reviewed campus sharing; changing description/source creates a new review."""
    course=course_owned(db,course_id,user,True)
    doc=scoped(db,Document,document_id,course_id)
    if doc.state=='deleted':
        raise HTTPException(404,'资料不存在')
    grant=set_sharing(db,course,doc,user,command)
    db.commit()
    return {'visibility':command.visibility,'grant_id':grant.id if grant else None,'status':grant.status if grant else 'private'}


@router.delete('/courses/{course_id}/documents/{document_id}')
def document_delete(course_id:str,document_id:str,db:DB,user:USER):
    """Revoke this independent upload immediately; shared physical bytes remain while another live upload references them."""
    course=course_owned(db,course_id,user,True)
    doc=scoped(db,Document,document_id,course_id)
    revoke_document(db,doc.id)
    doc.state='deleted'
    doc.confirmed=False
    doc.pages=[]
    doc.extraction={}
    db.execute(delete(Revision).where(Revision.document_id==doc.id))
    db.execute(update(Question).where(Question.document_id==doc.id).values(confirmed=False))
    for job in db.scalars(select(Job).where(Job.resource_id==doc.id,Job.course_id==course_id,
            Job.kind.in_(['parse','extract','index','vision']))):
        job.result={}
        if job.state in ('queued','running'):
            job.state='cancelled'
            job.error='资料已删除'
            job.lease_token=None
            job.lease_until=None
    course.version+=1
    audit(db,user,'document_delete',doc.id)
    from .study_automation import schedule
    schedule(db,course)
    db.commit()
    return {'state':'deleted'}


@router.get('/shared-materials')
def library(db:DB,user:USER,university_id:str | None=None,shared_course_id:str | None=None,semester:str='',
            kind:Literal['paper','slides','teacher_focus','reference_answer','textbook','other'] | None=None,
            status:Literal['pending','approved','rejected']='approved',q:str='',sort:Literal['recommended','rating','latest','semester','uses']='recommended',teacher:str='',exam_type:str='',target_semester:str='',offset:int=0):
    """Filter live authorized materials by course/kind/query, rank all candidates before offset pagination; target context influences recommendation only."""
    verified(db,user,university_id)
    if status!='approved':
        query=select(MaterialGrant,Document,SharedCourse).join(Document,Document.id==MaterialGrant.document_id).join(
            Course,Course.id==Document.course_id).join(SharedCourse,SharedCourse.id==MaterialGrant.shared_course_id).where(
            MaterialGrant.owner_id==user,MaterialGrant.active.is_(True),MaterialGrant.status==status,Course.deleted.is_(False),Document.state!='deleted')
    else:
        query=readable_grants(db,user)
    if shared_course_id:
        member(db,user,shared_course_id)
        query=query.where(SharedCourse.id==shared_course_id)
    if semester:
        query=query.where(SharedCourse.semester==semester)
    if kind:
        query=query.where(Document.kind==kind)
    if len(q)>200 or len(semester)>80:
        raise HTTPException(422,'查询范围无效')
    if q:
        query=query.where(Document.filename.contains(q,autoescape=True) | MaterialGrant.description.contains(q,autoescape=True))
    from .community_api import rating_view
    from .config import settings
    if offset<0 or len(teacher)>120 or len(exam_type)>80 or len(target_semester)>80:
        raise HTTPException(422,'排序参数无效')
    values=[]
    for g,d,c in db.execute(query):
        v=grant_view(g,d,c)|rating_view(db,user,g,d)
        source_course=db.get(Course,d.course_id)
        match=int(bool(teacher) and c.teacher==teacher)+int(bool(target_semester) and c.semester==target_semester)+int(bool(exam_type) and source_course.exam_type==exam_type)
        age=max(0,(now()-d.created_at).total_seconds()/86400)
        trust=settings.material_provenance_scores.get(g.provenance_kind,.3)
        v['recommendation_score']=settings.material_match_weight*match+settings.material_trust_weight*trust+settings.material_rating_weight*v['rating_score']+settings.material_recency_weight/(1+age/settings.material_recency_days)
        v['created_at']=d.created_at
        year=re.search(r'(20\d{2})',c.semester)
        term=(int(year.group(1)) if year else 0,2 if '秋' in c.semester else 1 if '春' in c.semester else 0)
        key={'recommended':v['recommendation_score'],'rating':v['rating_score'],'latest':d.created_at,'semester':term,'uses':v['uses']}[sort]
        values.append((key,d.created_at,g.id,v))
    values.sort(key=lambda row:row[:3],reverse=True)
    return JSONResponse(content=jsonable_encoder([v for _,_,_,v in values[offset:offset+100]]),headers=NO_CACHE)


@router.get('/shared-materials/{grant_id}/preview')
def shared_preview(grant_id:str,db:DB,user:USER):
    """Return only the approved current revision's source page text under live identity/member/grant checks."""
    grant,doc,course=readable(db,user,grant_id)
    return JSONResponse(content={'material':jsonable_encoder(grant_view(grant,doc,course)),
        'pages':doc.pages},headers=NO_CACHE)


@router.get('/shared-materials/{grant_id}/download')
def shared_download(grant_id:str,db:DB,user:USER):
    """Serve authorized original bytes through the backend on every request; never issue permanent filesystem/signed links."""
    grant,doc,course=readable(db,user,grant_id)
    audit(db,user,'shared_download',grant.id)
    from .shared_kb import record_use
    record_use(db,user,grant)
    db.commit()
    return FileResponse(file_path(db,doc),filename=doc.filename,headers=NO_CACHE)


@router.get('/moderation/materials')
def moderation_queue(db:DB,user:USER,status:Literal['pending','approved','rejected']='pending'):
    """List explicitly submitted active sharing requests for operators; private uploads never enter the queue."""
    require_operator(db,user)
    query=select(MaterialGrant,Document,SharedCourse).join(Document,Document.id==MaterialGrant.document_id).join(
        Course,Course.id==Document.course_id).join(SharedCourse,SharedCourse.id==MaterialGrant.shared_course_id).where(
        MaterialGrant.active.is_(True),MaterialGrant.status==status,Document.state!='deleted',Course.deleted.is_(False))
    return [grant_view(g,d,c) for g,d,c in db.execute(query.order_by(MaterialGrant.created_at).limit(100))]


@router.get('/moderation/materials/{grant_id}/source')
def moderation_source(grant_id:str,db:DB,user:USER):
    """Allow an operator to inspect only explicitly submitted current source, recording access without exposing other private uploads."""
    require_operator(db,user)
    grant=db.get(MaterialGrant,grant_id)
    doc=db.get(Document,grant.document_id) if grant else None
    course=db.get(Course,doc.course_id) if doc else None
    if not grant or not grant.active or not doc or doc.state=='deleted' or not course or course.deleted or grant.submitted_revision!=doc.revision:
        raise HTTPException(404,'审核来源不存在或已撤回')
    audit(db,user,'material_review_source',grant.id)
    db.commit()
    return FileResponse(file_path(db,doc),filename=doc.filename,headers=NO_CACHE)


@router.post('/moderation/materials/{grant_id}')
def moderation_decide(grant_id:str,command:MaterialDecision,db:DB,user:USER):
    """Publish only reviewed current source with every required human check; self-review and stale/revoked approvals are rejected."""
    require_operator(db,user)
    grant=db.get(MaterialGrant,grant_id)
    if not grant:
        raise HTTPException(404,'资料审核请求不存在')
    doc=db.get(Document,grant.document_id)
    source=db.scalar(select(Course).where(Course.id==doc.course_id).with_for_update())
    db.refresh(grant,with_for_update=True)
    db.refresh(doc)
    if not grant.active or grant.status!='pending' or source.deleted or doc.state=='deleted' or grant.submitted_revision!=doc.revision:
        raise HTTPException(409,'资料已撤回、更新或审核过，请刷新')
    if command.expected_revision is None:
        raise HTTPException(422,'审核须携带页面展示的资料修订号')
    if command.expected_revision!=doc.revision:
        raise HTTPException(409,'审核期间资料已更新，请重新查看原件与解析预览')
    if user==grant.owner_id:
        raise HTTPException(403,'不能审核自己上传的共享资料')
    member(db,grant.owner_id,grant.shared_course_id)
    checks=command.model_dump(exclude={'decision','reason','expected_revision'})
    if command.decision=='approved' and (not all(checks.values()) or not doc.pages):
        raise HTTPException(422,'批准前需完成全部审核项，且资料已有解析预览')
    if command.decision=='rejected' and not command.reason.strip():
        raise HTTPException(422,'拒绝审核须说明原因')
    grant.status=command.decision
    grant.checks=checks
    grant.reviewer_id=user
    grant.reviewed_at=now()
    grant.reviewed_revision=doc.revision if command.decision=='approved' else None
    grant.rejection_reason=command.reason if command.decision=='rejected' else ''
    if command.decision=='approved':
        from .shared_kb import schedule_projection
        schedule_projection(db,grant,doc)
    audit(db,user,'material_review',grant.id,{'decision':command.decision})
    db.commit()
    return {'id':grant.id,'status':grant.status,'reviewed_revision':grant.reviewed_revision}


@router.get('/moderation/materials/{grant_id}/preview')
def moderation_preview(grant_id:str,db:DB,user:USER):
    """Expose both parsed/manual page corrections and their revision to an operator for an explicitly active submission only."""
    require_operator(db,user)
    grant=db.get(MaterialGrant,grant_id)
    doc=db.get(Document,grant.document_id) if grant else None
    source=db.get(Course,doc.course_id) if doc else None
    if not grant or not grant.active or not doc or doc.state=='deleted' or not source or source.deleted or grant.submitted_revision!=doc.revision:
        raise HTTPException(404,'审核来源不存在或已撤回')
    audit(db,user,'material_preview_review',grant.id,{'revision':doc.revision})
    db.commit()
    return JSONResponse(content={'pages':doc.pages,'revision':doc.revision},headers=NO_CACHE)


def shingles(text:str) -> set[str]:
    """Return bounded normalized character trigrams for advisory similarity; no model or unauthorized text is consulted."""
    normalized=re.sub(r'\s+','',text.casefold())[:20000]
    return {normalized[i:i+3] for i in range(max(0,len(normalized)-2))}


@router.get('/courses/{course_id}/documents/{document_id}/duplicates')
def duplicate_candidates(course_id:str,document_id:str,db:DB,user:USER):
    """Find exact hashes/text similarity only in owner's uploads and already readable campus materials; never delete records."""
    course_owned(db,course_id,user)
    target=scoped(db,Document,document_id,course_id)
    if target.state=='deleted':
        raise HTTPException(404,'资料不存在')
    candidates=[(doc,None) for doc in db.scalars(select(Document).join(Course,Course.id==Document.course_id).where(
        Course.owner_id==user,Course.deleted.is_(False),Document.state!='deleted',Document.id!=document_id).limit(100))]
    identity=db.scalar(select(UniversityIdentity).where(UniversityIdentity.user_id==user))
    if identity_valid(db,identity):
        candidates.extend((doc,grant.id) for grant,doc,course in db.execute(readable_grants(db,user).limit(100)) if doc.id!=document_id)
    target_text=shingles('\n'.join(p['text'] for p in target.pages))
    result=[]
    seen=set()
    for doc,grant_id in candidates:
        if doc.id in seen:
            continue
        seen.add(doc.id)
        exact=doc.sha256==target.sha256
        other=shingles('\n'.join(p['text'] for p in doc.pages))
        similarity=len(target_text & other)/len(target_text | other) if target_text and other else 0
        if exact or similarity>=.7:
            result.append({'filename':doc.filename,'document_id':doc.id if grant_id is None else None,'grant_id':grant_id,
                'exact_hash':exact,'text_similarity':round(similarity,4),'advisory_only':True})
    return result
