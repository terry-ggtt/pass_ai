"""Revocable material projections into private preparation; bytes are never copied."""
from copy import deepcopy
from uuid import uuid4,uuid5,NAMESPACE_URL
from fastapi import APIRouter,HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from .sharing_api import DB,USER
from .models import MaterialReference,Document,Course,MaterialGrant
from .campus_policy import readable

router=APIRouter(prefix='/api/v1',tags=['material-references'])

class AddReference(BaseModel):
    """Explicit private preparation destination."""
    course_id:str


def check_references(db,course):
    """Fail closed for all private derived data if any source authorization/version is lost; course is owned by caller."""
    for ref in db.scalars(select(MaterialReference).where(MaterialReference.course_id==course.id)):
        try:
            grant,source,_=readable(db,course.owner_id,ref.grant_id)
            if source.revision!=ref.revision:raise HTTPException(404,'版本已更新')
        except HTTPException as exc:
            raise HTTPException(403,'备考项目中的共享资料已撤回、更新或权限失效，相关资料及衍生内容已暂停访问') from exc


@router.get('/courses/{course_id}/material-references')
def references(course_id:str,db:DB,user:USER):
    """List own reference IDs and current availability, even when derived project reads are blocked; never return source text."""
    course=db.get(Course,course_id)
    if not course or course.owner_id!=user or course.deleted:raise HTTPException(404,'课程不存在')
    result=[]
    for ref in db.scalars(select(MaterialReference).where(MaterialReference.course_id==course_id)):
        available=False
        try:available=readable(db,user,ref.grant_id)[1].revision==ref.revision
        except HTTPException:pass
        result.append(dict(id=ref.id,grant_id=ref.grant_id,document_id=ref.document_id,available=available))
    return result


@router.post('/courses/{course_id}/recover-owned-originals')
def recover_originals(course_id:str,db:DB,user:USER):
    """Recover user's course_id into a stable clean course from owned raw FileBlobs only. db serializes retries; user ownership and an unavailable reference are required. Return destination/count; preserve blocked original and all histories, enqueue only local parsing, never copy derived text or grants."""
    from .auth import course_owned
    from .jobs import enqueue,wake
    from .assets import file_path
    course=course_owned(db,course_id,user,True,validate_references=False)
    if not any(not item['available'] for item in references(course_id,db,user)):
        raise HTTPException(409,'当前没有失效引用，无需恢复')
    destination_id=str(uuid5(NAMESPACE_URL,'passai:owned-recovery:v1:'+course.id))
    existing=db.get(Course,destination_id)
    if existing:
        if existing.owner_id!=user or existing.deleted:raise HTTPException(409,'恢复课程已删除，请联系管理员处理')
        return {'course_id':existing.id,'already_recovered':True}
    target=Course(id=destination_id,owner_id=user,**{key:getattr(course,key) for key in ('name','major','school','teacher','semester','syllabus_version','exam_date','exam_type')})
    target.name=course.name[:110]+'（原件恢复）'
    db.add(target);db.flush()
    imported=select(MaterialReference.document_id).where(MaterialReference.course_id==course.id)
    originals=list(db.scalars(select(Document).where(Document.course_id==course.id,Document.state!='deleted',Document.file_blob_id.is_not(None),Document.id.not_in(imported))))
    count=0
    for source in originals:
        if not file_path(db,source).is_file():continue
        doc=Document(course_id=target.id,filename=source.filename,file_blob_id=source.file_blob_id,
            storage_key='recovery-'+uuid4().hex,sha256=source.sha256,kind=source.kind,state='queued')
        db.add(doc);db.flush()
        enqueue(db,target.id,'parse',doc.id,{'revision':doc.revision,'local_only':True})
        count+=1
    db.commit();wake()
    return {'course_id':target.id,'already_recovered':False,'documents':count}


@router.post('/shared-materials/{grant_id}/reference',status_code=201)
def add_reference(grant_id:str,command:AddReference,db:DB,user:USER):
    """Idempotently reference approved version in owned destination; copy processing metadata only, reuse FileBlob and existing indexing pipeline."""
    from .auth import course_owned
    from .content import publish
    from .jobs import enqueue,wake
    course=course_owned(db,command.course_id,user,True)
    grant,source,_=readable(db,user,grant_id)
    existing=db.scalar(select(MaterialReference).where(MaterialReference.course_id==course.id,MaterialReference.grant_id==grant_id))
    if existing:return {'document_id':existing.document_id,'already_added':True}
    if not source.file_blob_id:raise HTTPException(409,'该旧资料尚未具备可复用的文件记录')
    doc=Document(course_id=course.id,filename=source.filename,file_blob_id=source.file_blob_id,storage_key='ref-'+uuid4().hex,
        sha256=source.sha256,kind=source.kind,year=source.year,teacher=source.teacher,syllabus_version=source.syllabus_version,
        trust=source.trust,complete=source.complete,paper_key=source.paper_key,total_score=source.total_score,
        confirmed=source.confirmed,pages=deepcopy(source.pages),extraction=deepcopy(source.extraction),state='indexing')
    db.add(doc);db.flush()
    db.add(MaterialReference(course_id=course.id,grant_id=grant.id,revision=source.revision,document_id=doc.id))
    publish(db,doc,doc.extraction,doc.confirmed)
    enqueue(db,course.id,'index',doc.id,{'revision':doc.revision})
    from .shared_kb import record_use
    record_use(db,user,grant);course.version+=1;db.commit();wake()
    return {'document_id':doc.id,'already_added':False}
