"""Explicit opt-in personal example workspace backed by self-authored, downloadable actual files."""
import json
from pathlib import Path
from fastapi import APIRouter,HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select
from .sharing_api import DB,USER
from .models import User,Course,Document,KnowledgePoint,Analysis,uid
from .assets import store_blob
from .content import publish
from .jobs import enqueue,wake
from .analysis import calculate
from .schemas import Weights

router=APIRouter(prefix='/api/v1',tags=['demo'])
ROOT=Path(__file__).resolve().parents[2]
DATA=Path(__file__).parent/'data'/'demo-course.json'


@router.get('/demo/files/{filename}')
def download(filename:str,user:USER):
    """Serve only whitelisted self-authored filenames to authenticated user; never accept arbitrary paths or private uploads."""
    manifest=json.loads(DATA.read_text(encoding='utf-8'))
    if filename not in {doc['filename'] for doc in manifest['documents']}:
        raise HTTPException(404,'示例文件不存在')
    return FileResponse(ROOT/'samples'/'calculus'/filename,filename=filename)


@router.post('/courses/demo',status_code=201)
def create(db:DB,user:USER):
    """Create one owned curated demo under user lock, with verified sources and asynchronous real indexing; concurrent repeated requests reuse it."""
    owner=db.scalar(select(User).where(User.id==user).with_for_update())
    existing=db.get(Course,owner.preferences.get('demo_course_id',''))
    if existing and existing.owner_id==user and not existing.deleted:
        return {'id':existing.id,'already_exists':True,'notice':'已有私人示例课程，可继续体验'}
    course=Course(owner_id=user,name='高等数学 · 示例课程',teacher='示例教师（自编资料）',semester='示例学期',syllabus_version='demo-v1')
    db.add(course)
    db.flush()
    manifest=json.loads(DATA.read_text(encoding='utf-8'))
    documents=[]
    for source in manifest['documents']:
        raw=(ROOT/'samples'/'calculus'/source['filename']).read_bytes()
        blob=store_blob(db,raw,Path(source['filename']).suffix)
        doc=Document(course_id=course.id,file_blob_id=blob.id,storage_key=uid()+Path(source['filename']).suffix,sha256=blob.sha256,
            filename=source['filename'],kind=source['kind'],year=source['year'],teacher=course.teacher,syllabus_version=course.syllabus_version,
            complete=True,total_score=source['total_score'],trust=1,confirmed=True,state='indexing',pages=source['pages'],extraction=source['extraction'])
        db.add(doc)
        db.flush()
        publish(db,doc,source['extraction'],True)
        enqueue(db,course.id,'index',doc.id,{'revision':doc.revision})
        documents.append({**source,'id':doc.id,'revision':doc.revision,'filename':doc.filename,'sha256':doc.sha256,
            'teacher':doc.teacher,'syllabus_version':doc.syllabus_version,'trust':1,'complete':True})
    points=[{'id':p.id,'name':p.name,'aliases':p.aliases} for p in db.scalars(select(KnowledgePoint).where(KnowledgePoint.course_id==course.id))]
    payload=calculate({'teacher':course.teacher,'syllabus_version':course.syllabus_version,'exam_date':''},documents,points,Weights())
    db.add(Analysis(course_id=course.id,input_version=course.version,payload=payload))
    owner.preferences={**owner.preferences,'demo_course_id':course.id}
    db.commit()
    wake()
    return {'id':course.id,'already_exists':False,'notice':manifest['notice']}
