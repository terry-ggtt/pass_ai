"""Private source images, guarded by the same live course/reference checks as source text."""
from typing import Annotated
from fastapi import APIRouter,Depends,HTTPException,Query
from fastapi.responses import Response
from sqlalchemy.orm import Session
from .db import get_db
from .auth import current_user,course_owned
from .models import Document
from .assets import file_path
from .figures import source_crop

router=APIRouter(prefix='/api/v1/figures',tags=['figures'])


@router.get('/source/{document_id}/{revision}/{page}')
def source_image(document_id:str,revision:int,page:int,
                 db:Annotated[Session,Depends(get_db)],user:Annotated[str,Depends(current_user)],
                 bbox:Annotated[str,Query(max_length=120)]='0,0,1,1',grant_id:Annotated[str,Query(max_length=80)]=''):
    """Return JPEG of document_id/revision/page/bbox after db/user ownership or live grant_id checks; stale/invalid crops fail without leaking files."""
    doc=db.get(Document,document_id)
    if not doc or doc.state=='deleted':raise HTTPException(404,'题图不存在')
    if grant_id:
        from .campus_policy import readable
        _,shared_doc,_=readable(db,user,grant_id)
        if shared_doc.id!=doc.id:raise HTTPException(404,'题图不存在')
    else:course_owned(db,doc.course_id,user)
    if doc.revision!=revision:raise HTTPException(409,'题图来源已更新，请刷新题目')
    try:
        data=source_crop(file_path(db,doc),page,tuple(float(v) for v in bbox.split(',')))
    except (ValueError,TypeError,OSError) as exc:
        raise HTTPException(422,'题图无法读取，请检查页码及裁剪范围') from exc
    return Response(data,media_type='image/jpeg',headers={'Cache-Control':'no-store, private','X-Content-Type-Options':'nosniff'})
