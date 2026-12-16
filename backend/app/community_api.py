"""Member-only REST community, transactional versioned ratings and basic reporting."""
from typing import Literal
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import select, func, delete
from sqlalchemy.dialects.postgresql import insert
from .sharing_api import DB, USER, grant_view
from .models import (CommunityPost as Post, CommunityReply as Reply, CommunityLike as Like,
    MaterialRating, CommunityReport as Report, MaterialGrant, MaterialUse, User, Document, Course, now)
from .campus_policy import member, readable, require_operator
from .config import settings

router=APIRouter(prefix='/api/v1',tags=['community'])

class PostInput(BaseModel):
    """Trimmed bounded post text and optional authorized material ID."""
    model_config=ConfigDict(str_strip_whitespace=True,extra='forbid')
    kind:Literal['experience','recommendation','discussion']='discussion'
    title:str=Field(min_length=1,max_length=160)
    body:str=Field(min_length=1,max_length=12000)
    grant_id:str|None=None

class ReplyInput(BaseModel):
    """Bounded reply; parent must belong to this post."""
    model_config=ConfigDict(str_strip_whitespace=True,extra='forbid')
    body:str=Field(min_length=1,max_length=4000)
    parent_id:str|None=None

class RatingInput(BaseModel):
    """Numeric encoding: 0 拉, 1 普通, 2 夯."""
    value:Literal[0,1,2]

class ReportInput(BaseModel):
    """Reason for reporting a currently readable target."""
    target_type:Literal['post','reply','material']
    target_id:str=Field(min_length=1,max_length=36)
    reason:str=Field(min_length=1,max_length=500)

class DecisionInput(BaseModel):
    """Explicit operator action and explanation."""
    action:Literal['dismiss','remove']
    note:str=Field(min_length=1,max_length=500)


def get_post(db,user,post_id,lock=False):
    """Return post_id for member user; optionally serialize mutations, reject hidden/deleted content."""
    query=select(Post).where(Post.id==post_id)
    if lock:query=query.with_for_update()
    post=db.scalar(query)
    if not post or post.deleted:raise HTTPException(404,'帖子不存在或已删除')
    member(db,user,post.shared_course_id)
    return post


def own(author,user):
    """Reject mutation when author differs from authenticated user; returns nothing."""
    if author!=user:raise HTTPException(403,'只能修改自己发布的内容')


def material_link(db,user,course_id,grant_id):
    """Validate grant_id belongs to this course and is currently readable; no-op for absent link."""
    if grant_id and readable(db,user,grant_id)[0].shared_course_id!=course_id:
        raise HTTPException(422,'关联资料必须属于当前课程')


def post_view(db,user,post):
    """Return safe public post fields and live counts to user; suppress revoked material metadata."""
    author=db.get(User,post.author_id)
    linked=None
    if post.grant_id:
        try:
            g,d,c=readable(db,user,post.grant_id);linked=grant_view(g,d,c)
        except HTTPException:pass
    return dict(id=post.id,title=post.title,body=post.body,kind=post.kind,created_at=post.created_at,
        updated_at=post.updated_at,mine=post.author_id==user,author=author.display_name or '同学',
        material=linked,material_unavailable=bool(post.grant_id and not linked),
        likes=db.scalar(select(func.count()).select_from(Like).where(Like.post_id==post.id)),
        replies=db.scalar(select(func.count()).select_from(Reply).where(Reply.post_id==post.id,Reply.deleted.is_(False))),
        liked=bool(db.scalar(select(Like.id).where(Like.post_id==post.id,Like.user_id==user))))


@router.get('/shared-courses/{course_id}/posts')
def posts(course_id:str,db:DB,user:USER,sort:Literal['latest','hot']='latest',offset:int=Query(0,ge=0),limit:int=Query(20,ge=1,le=50)):
    """Return paginated member-only course posts; hot order uses current likes and undeleted replies."""
    member(db,user,course_id)
    query=select(Post).where(Post.shared_course_id==course_id,Post.deleted.is_(False))
    if sort=='hot':
        likes=select(func.count(Like.id)).where(Like.post_id==Post.id).correlate(Post).scalar_subquery()
        replies=select(func.count(Reply.id)).where(Reply.post_id==Post.id,Reply.deleted.is_(False)).correlate(Post).scalar_subquery()
        query=query.order_by((likes+replies).desc())
    return [post_view(db,user,p) for p in db.scalars(query.order_by(Post.created_at.desc(),Post.id).offset(offset).limit(limit))]


@router.post('/shared-courses/{course_id}/posts',status_code=201)
def create_post(course_id:str,command:PostInput,db:DB,user:USER):
    """Publish validated command in user's joined course; return new post, commit once."""
    member(db,user,course_id);material_link(db,user,course_id,command.grant_id)
    post=Post(shared_course_id=course_id,author_id=user,**command.model_dump());db.add(post);db.commit()
    return post_view(db,user,post)


@router.get('/community/posts/{post_id}')
def detail(post_id:str,db:DB,user:USER,offset:int=Query(0,ge=0)):
    """Return authorized post and 50 replies from offset, with tombstones for deleted parents."""
    post=get_post(db,user,post_id)
    rows=db.scalars(select(Reply).where(Reply.post_id==post_id).order_by(Reply.created_at,Reply.id).offset(offset).limit(50))
    return {**post_view(db,user,post),'comments':[dict(id=r.id,parent_id=r.parent_id,body='' if r.deleted else r.body,
        deleted=r.deleted,mine=r.author_id==user,author='已删除' if r.deleted else (db.get(User,r.author_id).display_name or '同学'),created_at=r.created_at) for r in rows]}


@router.put('/community/posts/{post_id}')
def edit_post(post_id:str,command:PostInput,db:DB,user:USER):
    """Replace owned post fields with command; authorize new linked material before commit."""
    post=get_post(db,user,post_id,True);own(post.author_id,user);material_link(db,user,post.shared_course_id,command.grant_id)
    for key,value in command.model_dump().items():setattr(post,key,value)
    post.updated_at=now();db.commit();return post_view(db,user,post)


def remove_post(db,post):
    """Tombstone post and all replies, remove likes in caller's transaction; no commit."""
    post.deleted=True;post.title='已删除';post.body='';post.grant_id=None
    for reply in db.scalars(select(Reply).where(Reply.post_id==post.id)):
        reply.deleted=True;reply.body=''
    db.execute(delete(Like).where(Like.post_id==post.id))


@router.delete('/community/posts/{post_id}')
def delete_post(post_id:str,db:DB,user:USER):
    """Delete user's owned post and subordinate content atomically."""
    post=get_post(db,user,post_id,True);own(post.author_id,user);remove_post(db,post);db.commit();return {'deleted':True}


@router.post('/community/posts/{post_id}/replies',status_code=201)
def reply_create(post_id:str,command:ReplyInput,db:DB,user:USER):
    """Add reply under locked post; optional parent must be a live reply in that same post."""
    get_post(db,user,post_id,True)
    if command.parent_id:
        parent=db.get(Reply,command.parent_id)
        if not parent or parent.post_id!=post_id or parent.deleted:raise HTTPException(422,'回复对象无效')
    reply=Reply(post_id=post_id,author_id=user,**command.model_dump());db.add(reply);db.commit();return {'id':reply.id}


@router.put('/community/replies/{reply_id}')
def reply_edit(reply_id:str,command:ReplyInput,db:DB,user:USER):
    """Edit owned live reply text; parent relationship is immutable."""
    reply=db.get(Reply,reply_id)
    if not reply or reply.deleted:raise HTTPException(404,'回复不存在')
    get_post(db,user,reply.post_id,True);db.refresh(reply)
    if reply.deleted:raise HTTPException(404,'回复已删除')
    own(reply.author_id,user);reply.body=command.body;db.commit();return {'id':reply.id}


@router.delete('/community/replies/{reply_id}')
def reply_delete(reply_id:str,db:DB,user:USER):
    """Remove owned reply text while retaining its children's thread linkage."""
    reply=db.get(Reply,reply_id)
    if not reply:raise HTTPException(404,'回复不存在')
    get_post(db,user,reply.post_id,True);own(reply.author_id,user)
    reply.deleted=True;reply.body='';db.commit();return {'deleted':True}


@router.put('/community/posts/{post_id}/like')
def like(post_id:str,db:DB,user:USER):
    """Idempotently like member-readable post under post lock and unique constraint."""
    get_post(db,user,post_id,True)
    db.execute(insert(Like).values(post_id=post_id,user_id=user).on_conflict_do_nothing(index_elements=['post_id','user_id']))
    db.commit();return {'liked':True}


@router.delete('/community/posts/{post_id}/like')
def unlike(post_id:str,db:DB,user:USER):
    """Idempotently remove caller's like; reject inaccessible posts."""
    get_post(db,user,post_id,True);db.execute(delete(Like).where(Like.post_id==post_id,Like.user_id==user));db.commit();return {'liked':False}


def rating_view(db,user,grant,doc):
    """Aggregate version-matched ratings excluding uploader; return counts, posterior and own vote."""
    counts={0:0,1:0,2:0}
    for value,count in db.execute(select(MaterialRating.value,func.count()).where(MaterialRating.document_id==doc.id,
            MaterialRating.revision==doc.revision,MaterialRating.user_id!=grant.owner_id).group_by(MaterialRating.value)):
        counts[value]=count
    n=sum(counts.values());prior=settings.material_rating_prior_weight
    score=(sum(value*count for value,count in counts.items())+prior*settings.material_rating_prior_mean)/(n+prior)
    own_vote=db.scalar(select(MaterialRating.value).where(MaterialRating.document_id==doc.id,MaterialRating.revision==doc.revision,MaterialRating.user_id==user))
    uses=db.scalar(select(func.count()).select_from(MaterialUse).where(MaterialUse.document_id==doc.id))
    return {'ratings':{'hang':counts[2],'normal':counts[1],'poor':counts[0],'total':n},'rating_score':round(score,4),'my_rating':own_vote,'self_rating_excluded':user==grant.owner_id,'uses':uses}


@router.put('/shared-materials/{grant_id}/rating')
def rate(grant_id:str,command:RatingInput,db:DB,user:USER):
    """Upsert user's single version-bound rating transactionally; recompute counts rather than incrementing."""
    grant,doc,_=readable(db,user,grant_id)
    db.execute(insert(MaterialRating).values(document_id=doc.id,revision=doc.revision,user_id=user,value=command.value).on_conflict_do_update(
        index_elements=['document_id','revision','user_id'],set_={'value':command.value}))
    db.commit();return rating_view(db,user,grant,doc)


@router.post('/community/reports',status_code=201)
def report(command:ReportInput,db:DB,user:USER):
    """Accept a reason only for a currently authorized post/reply/material; returns report ID."""
    if command.target_type=='material':readable(db,user,command.target_id)
    elif command.target_type=='post':get_post(db,user,command.target_id)
    else:
        reply=db.get(Reply,command.target_id)
        if not reply or reply.deleted:raise HTTPException(404,'回复不存在')
        get_post(db,user,reply.post_id)
    row=Report(reporter_id=user,**command.model_dump());db.add(row);db.commit();return {'id':row.id}


@router.get('/moderation/community-reports')
def reports(db:DB,user:USER):
    """Return bounded pending reports to operator only, including content for review."""
    require_operator(db,user)
    result=[]
    for r in db.scalars(select(Report).where(Report.status=='pending').order_by(Report.created_at).limit(100)):
        target=db.get({'post':Post,'reply':Reply,'material':MaterialGrant}[r.target_type],r.target_id)
        result.append(dict(id=r.id,target_type=r.target_type,target_id=r.target_id,reason=r.reason,
            content=getattr(target,'body',getattr(target,'description','已删除')),title=getattr(target,'title','')))
    return result


@router.post('/moderation/community-reports/{report_id}')
def decide(report_id:str,command:DecisionInput,db:DB,user:USER):
    """Resolve report once; removal tombstones discussion or revokes grant within same transaction."""
    require_operator(db,user)
    r=db.scalar(select(Report).where(Report.id==report_id).with_for_update())
    if not r:raise HTTPException(404,'举报不存在')
    if r.status!='pending':raise HTTPException(409,'举报已处理')
    if command.action=='remove':
        if r.target_type=='material':
            target=db.get(MaterialGrant,r.target_id)
            if target:target.active=False
        else:
            target=db.get(Post if r.target_type=='post' else Reply,r.target_id)
            if target:
                db.scalar(select(Post).where(Post.id== (target.id if r.target_type=='post' else target.post_id)).with_for_update())
                if r.target_type=='post':remove_post(db,target)
                else:target.deleted=True;target.body=''
    r.status=command.action;r.decision_note=command.note;r.reviewer_id=user;db.commit();return {'status':r.status}
