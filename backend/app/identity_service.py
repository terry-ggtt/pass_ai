"""Short-lived student verification material; credentials never reach document parsing or models."""
from datetime import timedelta, timezone
from email.message import EmailMessage
import secrets
import smtplib
from fastapi import HTTPException
from sqlalchemy import select, update
from .auth import digest
from .config import settings
from .models import UniversityIdentity,IdentityReview,MaterialGrant,CourseMembership,GovernanceEvent,now


def audit(db, actor: str, action: str, target: str, detail: dict | None = None):
    """Append minimal action metadata for actor/target, without raw credentials, tokens or student numbers."""
    db.add(GovernanceEvent(actor_id=actor,action=action,target_id=target,detail=detail or {}))


def purge_review(review):
    """Delete review's raw image before clearing its storage reference; propagate file errors instead of losing cleanup tracking."""
    if review.file_key:
        (settings.identity_storage/review.file_key).unlink(missing_ok=True)
        review.file_key=None
    review.destination=''
    review.token_hash=''
    (settings.mail_outbox/(review.id+'.eml')).unlink(missing_ok=True)


def cancel_pending(db,user_id: str,exclude_id: str | None = None):
    """Close and purge all pending verification attempts for user_id while caller holds its binding lock."""
    query=select(IdentityReview).where(IdentityReview.user_id==user_id,IdentityReview.state=='pending')
    if exclude_id:
        query=query.where(IdentityReview.id!=exclude_id)
    for review in db.scalars(query):
        purge_review(review)
        review.state='rejected'
        review.reason='superseded'
        review.reviewed_at=now()


def revoke_identity_grants(db,user_id: str):
    """Permanently revoke current grants/memberships when user_id changes university or loses verified affiliation."""
    db.execute(update(MaterialGrant).where(MaterialGrant.owner_id==user_id,MaterialGrant.active.is_(True)).values(active=False))
    db.execute(update(CourseMembership).where(CourseMembership.user_id==user_id).values(active=False))


def deliver_email(destination: str, token: str, review_id: str):
    """Deliver one high-entropy verification token via configured SMTP or explicitly enabled private development outbox."""
    message=EmailMessage()
    message['Subject']='PassAI 校园邮箱验证'
    message['From']=settings.smtp_sender or settings.smtp_user or 'passai@localhost'
    message['To']=destination
    message.set_content('请在 PassAI 验证页面输入以下验证码（10 分钟内有效，仅验证本次账户绑定）：\n'+token+'\n请求编号：'+review_id)
    if settings.mail_mode=='file':
        settings.mail_outbox.mkdir(parents=True,exist_ok=True)
        (settings.mail_outbox/(review_id+'.eml')).write_bytes(message.as_bytes())
        return
    if settings.mail_mode!='smtp' or not settings.smtp_host or not settings.smtp_sender:
        raise HTTPException(503,'校园邮箱发送服务尚未配置，请使用证件人工审核')
    try:
        with smtplib.SMTP(settings.smtp_host,settings.smtp_port,timeout=15) as smtp:
            if settings.smtp_starttls:
                import ssl
                smtp.starttls(context=ssl.create_default_context())
            if settings.smtp_user:
                smtp.login(settings.smtp_user,settings.smtp_password)
            smtp.send_message(message)
    except Exception as exc:
        raise HTTPException(503,'验证邮件发送失败，请稍后重试或使用人工审核') from exc


def expire_reviews(db,user_id: str | None = None):
    """Purge expired pending credentials/challenges; update only the matching still-pending university binding."""
    query=select(IdentityReview.user_id).where(IdentityReview.state=='pending',IdentityReview.expires_at<now())
    if user_id:
        query=query.where(IdentityReview.user_id==user_id)
    user_ids=set(db.scalars(query))
    for user_id in sorted(user_ids):
        identity=db.scalar(select(UniversityIdentity).where(UniversityIdentity.user_id==user_id).with_for_update())
        for review in db.scalars(select(IdentityReview).where(IdentityReview.user_id==user_id,IdentityReview.state=='pending',IdentityReview.expires_at<now())):
            purge_review(review)
            review.state='rejected'
            review.reason='expired'
            review.reviewed_at=now()
            if identity and identity.university_id==review.university_id and identity.state=='pending':
                identity.state='rejected'
