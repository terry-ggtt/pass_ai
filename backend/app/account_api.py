"""Private student profile, explicit external-AI consent and password/session management."""
from fastapi import APIRouter,HTTPException,Request
from pydantic import BaseModel,Field,ConfigDict
from sqlalchemy import select,delete,func
from argon2.exceptions import VerifyMismatchError,InvalidHashError
from .sharing_api import DB,USER
from .models import User,Course,Document,Exam,AuthSession
from .auth import hasher,digest

router=APIRouter(prefix='/api/v1/account',tags=['account'])


class ProfileInput(BaseModel):
    """Allow only own display name/onboarding/external processing choices; roles, email and credentials are never editable here."""
    model_config=ConfigDict(extra='forbid')
    display_name:str | None=Field(default=None,max_length=80)
    onboarding_done:bool | None=None
    ai_consent:bool | None=None
    image_ai_consent:bool | None=None


class PasswordInput(BaseModel):
    """Require current password before replacing it and revoking other sessions."""
    current_password:str=Field(min_length=1,max_length=128)
    new_password:str=Field(min_length=10,max_length=128)


@router.put('/profile')
def profile(command:ProfileInput,db:DB,user:USER):
    """Update only authenticated user's allowed fields from command under row lock; return own safe profile."""
    row=db.scalar(select(User).where(User.id==user).with_for_update())
    if command.display_name is not None:
        row.display_name=command.display_name.strip()
    row.preferences={**row.preferences,**{key:getattr(command,key) for key in ('onboarding_done','ai_consent','image_ai_consent') if getattr(command,key) is not None}}
    db.commit()
    return {'id':row.id,'email':row.email,'display_name':row.display_name,'preferences':row.preferences,'is_admin':row.is_admin}


@router.get('/summary')
def summary(db:DB,user:USER):
    """Count only user's active courses, documents and exams; return no other users' study or identity information."""
    courses=select(Course.id).where(Course.owner_id==user,Course.deleted.is_(False))
    return {'courses':db.scalar(select(func.count()).select_from(Course).where(Course.id.in_(courses))),
        'documents':db.scalar(select(func.count()).select_from(Document).where(Document.course_id.in_(courses),Document.state!='deleted')),
        'exams':db.scalar(select(func.count()).select_from(Exam).where(Exam.course_id.in_(courses)))}


@router.post('/password',status_code=204)
def password(command:PasswordInput,request:Request,db:DB,user:USER):
    """Verify command's current password, replace hash and revoke all sessions except request's current session atomically."""
    row=db.scalar(select(User).where(User.id==user).with_for_update())
    try:
        hasher.verify(row.password_hash,command.current_password)
    except (VerifyMismatchError,InvalidHashError):
        raise HTTPException(400,'当前密码不正确')
    if command.current_password==command.new_password:
        raise HTTPException(422,'新密码不能与当前密码相同')
    row.password_hash=hasher.hash(command.new_password)
    db.execute(delete(AuthSession).where(AuthSession.user_id==user,AuthSession.token_hash!=digest(request.cookies.get('passai_session',''))))
    db.commit()
