"""University catalogue and private verification HTTP boundaries."""
from datetime import timedelta,timezone
from pathlib import Path
import secrets
from typing import Annotated,Literal
from fastapi import APIRouter,Depends,HTTPException,UploadFile,File,Form
from fastapi.responses import FileResponse
from pydantic import BaseModel,Field,HttpUrl,EmailStr,ConfigDict
from sqlalchemy import select,func
from sqlalchemy.orm import Session
from .db import get_db
from .auth import current_user,digest
from .models import University,UniversityDomain,UniversityIdentity,IdentityReview,User,now,uid
from .config import settings
from .campus_policy import require_operator,identity_valid
from .identity_service import audit,cancel_pending,purge_review,revoke_identity_grants,deliver_email,expire_reviews
from .parsing import validate_file

router=APIRouter(prefix='/api/v1',tags=['campus'])
DB=Annotated[Session,Depends(get_db)]
USER=Annotated[str,Depends(current_user)]
NO_CACHE={'Cache-Control':'no-store, private','Pragma':'no-cache','X-Content-Type-Options':'nosniff'}


class UniversityInput(BaseModel):
    """Operator-maintained institution record; code is a stable supplied identifier, not a guessed official code."""
    model_config=ConfigDict(str_strip_whitespace=True,extra='forbid')
    code: str=Field(min_length=1,max_length=80)
    name: str=Field(min_length=1,max_length=160)
    type: str=Field(min_length=1,max_length=80)
    region: str=Field(min_length=1,max_length=120)
    expected_version: int | None=None


class DomainInput(BaseModel):
    """An exact reviewed domain, explicit evidence URL and enable/disable state."""
    domain: str=Field(min_length=3,max_length=253,pattern=r'^[a-zA-Z0-9.-]+$')
    evidence_url: HttpUrl
    active: bool=True


class BindInput(BaseModel):
    """User-selected directory institution; cannot carry a verification flag or student number."""
    model_config=ConfigDict(extra='forbid')
    university_id: str


class EmailInput(BaseModel):
    """Campus mailbox whose domain must have an active reviewed record."""
    email: EmailStr


class TokenInput(BaseModel):
    """Opaque one-time mailbox verification token; never returned by request API."""
    token: str=Field(min_length=1,max_length=200)


class IdentityDecision(BaseModel):
    """Minimal review outcome; fixed reason codes prevent retaining credential numbers in free-text notes."""
    decision: Literal['verified','rejected']
    reason: Literal['','unreadable','mismatch','insufficient','unauthorized','other']=''


def university_view(db,university):
    """Return university metadata and reviewed domain provenance without personal records."""
    return {k:getattr(university,k) for k in ('id','code','name','type','region','version')} | {
        'domains':[{'domain':d.domain,'evidence_url':d.evidence_url,'active':d.active} for d in db.scalars(
            select(UniversityDomain).where(UniversityDomain.university_id==university.id))]}


def review_view(review):
    """Return minimal review state/history; omit image path, destination and token hash for every caller."""
    return {k:getattr(review,k) for k in ('id','user_id','university_id','method','state','expires_at','reviewer_id','reviewed_at','reason','created_at')}


def binding(db,user_id: str,lock: bool=False):
    """Return user_id's selected binding, optionally locking it; reject requests without a selected university."""
    query=select(UniversityIdentity).where(UniversityIdentity.user_id==user_id)
    identity=db.scalar(query.with_for_update() if lock else query)
    if not identity:
        raise HTTPException(409,'请先选择并绑定高校')
    return identity


def allow_attempt(db,user_id: str):
    """Bound verification requests per user to five per ten minutes; caller serializes with its binding lock."""
    count=db.scalar(select(func.count()).select_from(IdentityReview).where(IdentityReview.user_id==user_id,
        IdentityReview.created_at>now()-timedelta(minutes=10)))
    if count>=5:
        raise HTTPException(429,'认证请求过于频繁，请十分钟后重试')


@router.get('/universities')
def universities(db:DB,user:USER,q:str='',limit:int=30):
    """Search authenticated directory by name/code, with bounded result size; no guessed domain inference."""
    if len(q)>160 or not 1<=limit<=100:
        raise HTTPException(422,'查询范围无效')
    escaped=q.replace('\\','\\\\').replace('%',r'\%').replace('_',r'\_')
    query=select(University).where((University.name.ilike('%'+escaped+'%',escape='\\')) | (University.code.ilike('%'+escaped+'%',escape='\\')))
    return [university_view(db,u) for u in db.scalars(query.order_by(University.name).limit(limit))]


@router.post('/universities',status_code=201)
def university_create(command:UniversityInput,db:DB,user:USER):
    """Create an institution only for an operator; reject duplicate stable codes before insertion."""
    require_operator(db,user)
    if db.scalar(select(University.id).where(University.code==command.code)):
        raise HTTPException(409,'高校标识已存在')
    university=University(**command.model_dump(exclude={'expected_version'}))
    db.add(university)
    db.flush()
    audit(db,user,'university_create',university.id)
    db.commit()
    return university_view(db,university)


@router.get('/universities/{university_id}')
def university_read(university_id:str,db:DB,user:USER):
    """Read directory metadata by stable ID so an existing binding remains visible outside the first search page."""
    university=db.get(University,university_id)
    if not university:
        raise HTTPException(404,'高校不存在')
    return university_view(db,university)


@router.put('/universities/{university_id}')
def university_update(university_id:str,command:UniversityInput,db:DB,user:USER):
    """CAS-update operator-maintained metadata without changing students' selected institution ID."""
    require_operator(db,user)
    university=db.scalar(select(University).where(University.id==university_id).with_for_update())
    if not university:
        raise HTTPException(404,'高校不存在')
    if command.expected_version!=university.version:
        raise HTTPException(409,'高校资料已更新，请刷新')
    if db.scalar(select(University.id).where(University.code==command.code,University.id!=university_id)):
        raise HTTPException(409,'高校标识已存在')
    for key,value in command.model_dump(exclude={'expected_version'}).items():
        setattr(university,key,value)
    university.version+=1
    audit(db,user,'university_update',university.id)
    db.commit()
    return university_view(db,university)


@router.post('/universities/{university_id}/domains')
def domain_update(university_id:str,command:DomainInput,db:DB,user:USER):
    """Record/revoke exact campus domain with an evidence URL; existing email identities lose access immediately on revoke."""
    require_operator(db,user)
    if not db.get(University,university_id):
        raise HTTPException(404,'高校不存在')
    name=command.domain.lower().strip('.')
    if '.' not in name or '..' in name or any(not part or part.startswith('-') or part.endswith('-') for part in name.split('.')):
        raise HTTPException(422,'邮箱域名格式无效')
    domain=db.scalar(select(UniversityDomain).where(UniversityDomain.domain==name).with_for_update())
    if domain and domain.university_id!=university_id:
        raise HTTPException(409,'该域名已关联其他高校，请核对可靠依据')
    if not domain:
        domain=UniversityDomain(university_id=university_id,domain=name)
        db.add(domain)
    domain.evidence_url=str(command.evidence_url)
    domain.active=command.active
    domain.reviewer_id=user
    if not command.active:
        for identity in db.scalars(select(UniversityIdentity).where(UniversityIdentity.university_id==university_id,
            UniversityIdentity.method=='campus_email',UniversityIdentity.mail_domain==name).order_by(UniversityIdentity.user_id)):
            identity.state='unverified'
            revoke_identity_grants(db,identity.user_id)
    db.flush()
    audit(db,user,'domain_review',domain.id,{'active':command.active})
    db.commit()
    return {'domain':domain.domain,'active':domain.active,'evidence_url':domain.evidence_url}


@router.get('/identity')
def identity_read(db:DB,user:USER):
    """Return only the current user's binding and minimal review history, with effective verification state."""
    expire_reviews(db,user)
    db.commit()
    identity=db.scalar(select(UniversityIdentity).where(UniversityIdentity.user_id==user))
    return {'binding':None if not identity else {'university_id':identity.university_id,
        'state':identity.state if identity.state!='verified' or identity_valid(db,identity) else 'unverified',
        'method':identity.method,'verified_at':identity.verified_at},
        'history':[review_view(r) for r in db.scalars(select(IdentityReview).where(IdentityReview.user_id==user).order_by(IdentityReview.created_at.desc()).limit(30))],
        'mail_configured':settings.mail_mode=='smtp' and bool(settings.smtp_host and settings.smtp_sender),
        'development_mail':settings.mail_mode=='file'}


@router.put('/identity/binding')
def identity_bind(command:BindInput,db:DB,user:USER):
    """Select university; a change revokes old identity, pending images, memberships and grants atomically."""
    db.scalar(select(User).where(User.id==user).with_for_update())
    if not db.get(University,command.university_id):
        raise HTTPException(404,'高校不存在')
    identity=db.scalar(select(UniversityIdentity).where(UniversityIdentity.user_id==user).with_for_update())
    if not identity:
        identity=UniversityIdentity(user_id=user,university_id=command.university_id)
        db.add(identity)
    elif identity.university_id!=command.university_id:
        cancel_pending(db,user)
        revoke_identity_grants(db,user)
        identity.university_id=command.university_id
        identity.state='unverified'
        identity.method=identity.mail_domain=''
        identity.verified_at=None
    audit(db,user,'university_bind',command.university_id)
    db.commit()
    return {'university_id':identity.university_id,'state':identity.state}


@router.post('/identity/email',status_code=202)
def email_request(command:EmailInput,db:DB,user:USER):
    """Send a fresh single-use token only to an explicitly reviewed domain; do not return token or raw destination."""
    identity=binding(db,user,True)
    if identity_valid(db,identity):
        raise HTTPException(409,'当前身份已认证，无需重复提交')
    allow_attempt(db,user)
    address=str(command.email)
    domain_name=address.rsplit('@',1)[1].lower()
    domain=db.scalar(select(UniversityDomain).where(UniversityDomain.university_id==identity.university_id,
        UniversityDomain.domain==domain_name,UniversityDomain.active.is_(True)))
    if not domain:
        raise HTTPException(422,'该高校暂无此邮箱域名的可靠认证依据，请使用证件审核')
    token=secrets.token_urlsafe(32)
    review=IdentityReview(user_id=user,university_id=identity.university_id,method='campus_email',
        destination=address,token_hash=digest(token),expires_at=now()+timedelta(minutes=10))
    db.add(review)
    db.flush()
    deliver_email(address,token,review.id)
    cancel_pending(db,user,exclude_id=review.id)
    identity.state='pending'
    identity.method='campus_email'
    audit(db,user,'email_request',review.id)
    db.commit()
    return {'review_id':review.id,'state':'pending','expires_at':review.expires_at}


@router.post('/identity/email/{review_id}/confirm')
def email_confirm(review_id:str,command:TokenInput,db:DB,user:USER):
    """Consume a bound, unexpired mailbox token once, under binding lock and a persisted five-attempt limit."""
    identity=binding(db,user,True)
    review=db.scalar(select(IdentityReview).where(IdentityReview.id==review_id,IdentityReview.user_id==user).with_for_update())
    if not review or review.method!='campus_email' or review.state!='pending' or review.university_id!=identity.university_id:
        raise HTTPException(404,'认证请求不存在或已失效')
    if review.expires_at.replace(tzinfo=timezone.utc)<=now() or review.attempts>=5:
        purge_review(review)
        review.state=identity.state='rejected'
        review.reason='expired'
        db.commit()
        raise HTTPException(409,'认证已过期或尝试次数超限，请重新申请')
    review.attempts+=1
    if not secrets.compare_digest(review.token_hash,digest(command.token)):
        if review.attempts>=5:
            purge_review(review)
            review.state=identity.state='rejected'
            review.reason='insufficient'
        db.commit()
        raise HTTPException(422,'验证码无效')
    domain_name=review.destination.rsplit('@',1)[1].lower()
    if not db.scalar(select(UniversityDomain.id).where(UniversityDomain.university_id==identity.university_id,
        UniversityDomain.domain==domain_name,UniversityDomain.active.is_(True))):
        raise HTTPException(409,'邮箱域名认证依据已撤销')
    identity.state=review.state='verified'
    identity.method='campus_email'
    identity.mail_domain=domain_name
    identity.verified_at=review.reviewed_at=now()
    purge_review(review)
    audit(db,user,'email_verified',review.id)
    db.commit()
    return {'state':'verified','method':'campus_email'}


@router.post('/identity/credential',status_code=202)
async def credential_upload(db:DB,user:USER,file:UploadFile=File(...),method:Literal['student_card','other']=Form('student_card')):
    """Store a bounded image in private verification storage only; retain no student-number text or OCR output."""
    identity=binding(db,user,True)
    if identity_valid(db,identity):
        raise HTTPException(409,'当前身份已认证')
    allow_attempt(db,user)
    data=await file.read(8*1024*1024+1)
    if not data or len(data)>8*1024*1024:
        raise HTTPException(413,'凭证图片需小于 8MB')
    try:
        extension=validate_file(file.filename or '',data)
        if extension not in ('.png','.jpg','.jpeg','.webp'):
            raise ValueError('image only')
    except Exception as exc:
        raise HTTPException(415,'请上传有效 PNG/JPEG/WebP 凭证图片') from exc
    cancel_pending(db,user)
    settings.identity_storage.mkdir(parents=True,exist_ok=True)
    key=uid()+extension
    path=settings.identity_storage/key
    path.write_bytes(data)
    review=IdentityReview(user_id=user,university_id=identity.university_id,method=method,file_key=key,
        expires_at=now()+timedelta(hours=settings.identity_retention_hours))
    try:
        db.add(review)
        identity.state='pending'
        identity.method=method
        db.flush()
        audit(db,user,'credential_submit',review.id)
        db.commit()
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return review_view(review)


@router.get('/moderation/identities')
def identity_queue(db:DB,user:USER,status:Literal['pending','verified','rejected']='pending'):
    """List minimal credential-review records only for operators; no raw-image URLs or student numbers in rows."""
    require_operator(db,user)
    expire_reviews(db)
    db.commit()
    return [{**review_view(r),'university_name':db.get(University,r.university_id).name} for r in db.scalars(select(IdentityReview).where(IdentityReview.state==status,
        IdentityReview.method.in_(['student_card','other'])).order_by(IdentityReview.created_at).limit(100))]


@router.get('/moderation/identities/{review_id}/image')
def credential_read(review_id:str,db:DB,user:USER):
    """Stream pending, unexpired credentials to an operator with no-cache headers and an audit record."""
    require_operator(db,user)
    review=db.get(IdentityReview,review_id)
    if not review or review.state!='pending' or not review.file_key or review.expires_at.replace(tzinfo=timezone.utc)<=now():
        raise HTTPException(404,'凭证已删除或过期')
    audit(db,user,'credential_view',review.id)
    db.commit()
    return FileResponse(settings.identity_storage/review.file_key,media_type='image/'+('jpeg' if review.file_key.endswith(('.jpg','.jpeg')) else review.file_key.rsplit('.',1)[-1]),headers=NO_CACHE)


@router.post('/moderation/identities/{review_id}')
def credential_decide(review_id:str,command:IdentityDecision,db:DB,user:USER):
    """Review a current credential under binding lock; delete raw image before retaining minimal outcome metadata."""
    require_operator(db,user)
    review=db.get(IdentityReview,review_id)
    if not review or review.method=='campus_email':
        raise HTTPException(404,'人工审核请求不存在')
    identity=binding(db,review.user_id,True)
    db.refresh(review,with_for_update=True)
    if user==review.user_id:
        raise HTTPException(403,'不能审核自己的身份凭证')
    if review.state!='pending' or identity.university_id!=review.university_id or review.expires_at.replace(tzinfo=timezone.utc)<=now():
        raise HTTPException(409,'请求已处理或过期')
    if not review.file_key or not (settings.identity_storage/review.file_key).exists():
        raise HTTPException(409,'凭证原图已不存在，请重新提交')
    if command.decision=='rejected' and not command.reason:
        raise HTTPException(422,'拒绝审核须选择原因')
    purge_review(review)
    review.state=identity.state=command.decision
    review.reviewer_id=user
    review.reviewed_at=now()
    review.reason=command.reason if command.decision=='rejected' else ''
    identity.method=review.method
    identity.verified_at=now() if command.decision=='verified' else None
    audit(db,user,'identity_review',review.id,{'decision':command.decision,'reason':review.reason})
    db.commit()
    return review_view(review)
