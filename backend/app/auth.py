"""Cookie sessions, CSRF and shared course/resource authorization."""
from datetime import timedelta, timezone
from hashlib import sha256
import secrets
from argon2 import PasswordHasher
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from .db import get_db
from .models import AuthSession, Course, now

hasher = PasswordHasher()
DUMMY_HASH = hasher.hash('passai-timing-equalization-not-an-account')


def digest(value: str) -> str:
    """Return SHA-256 of a high-entropy session/CSRF value without storing its plaintext."""
    return sha256(value.encode()).hexdigest()


def session_create(db: Session, user_id: str):
    """Persist a 7-day session for user_id; return plaintext session and CSRF tokens once."""
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    db.add(AuthSession(user_id=user_id, token_hash=digest(token), csrf_hash=digest(csrf), expires_at=now()+timedelta(days=7)))
    db.commit()
    return token, csrf


def current_user(request: Request, db: Session = Depends(get_db)) -> str:
    """Return authenticated user UUID; reject expired sessions and unsafe requests without CSRF."""
    record = db.scalar(select(AuthSession).where(AuthSession.token_hash == digest(request.cookies.get('passai_session', ''))))
    if not record or record.expires_at.replace(tzinfo=timezone.utc) <= now():
        raise HTTPException(401, '请先登录')
    if request.method not in ('GET', 'HEAD', 'OPTIONS'):
        if not secrets.compare_digest(record.csrf_hash, digest(request.headers.get('X-CSRF-Token', ''))):
            raise HTTPException(403, 'CSRF 校验失败，请重新登录')
    return record.user_id


def course_owned(db: Session, course_id: str, user_id: str, lock: bool = False, validate_references: bool = True) -> Course:
    """Return active user-owned course or 404; lock serializes edits. validate_references is false only for deleting the whole project, never reading content."""
    query = select(Course).where(Course.id == course_id, Course.owner_id == user_id, Course.deleted.is_(False))
    if lock:
        query = query.with_for_update()
    course = db.scalar(query)
    if not course:
        raise HTTPException(404, '资源不存在')
    from .material_reference import check_references
    if validate_references:check_references(db,course)
    return course


def scoped(db: Session, model, resource_id: str, course_id: str):
    """Return model instance restricted to course_id; caller must already authorize that course."""
    row = db.scalar(select(model).where(model.id == resource_id, model.course_id == course_id))
    if not row:
        raise HTTPException(404, '资源不存在')
    return row
