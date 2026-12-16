"""Central identity, membership and shared-file policies; personal course authorization stays unchanged."""
from fastapi import HTTPException
from sqlalchemy import select, exists, and_, or_
from .models import User, UniversityIdentity, UniversityDomain, SharedCourse, CourseMembership, MaterialGrant, Document, Course, CourseLink


def require_operator(db, user_id: str):
    """Return administrator user for user_id or reject ordinary accounts; roles are only assigned by local operator CLI."""
    user=db.get(User,user_id)
    if not user or not user.is_admin:
        raise HTTPException(403,'需要审核管理员权限')
    return user


def identity_valid(db, identity) -> bool:
    """Return whether a binding is verified and, for mailbox verification, its reviewed domain is still active."""
    if not identity or identity.state!='verified':
        return False
    if identity.method=='campus_email':
        return bool(db.scalar(select(UniversityDomain.id).where(UniversityDomain.university_id==identity.university_id,
            UniversityDomain.domain==identity.mail_domain,UniversityDomain.active.is_(True))))
    return identity.method in ('student_card','other')


def verified(db, user_id: str, university_id: str | None = None, lock: bool = False):
    """Return current verified binding, optionally for university_id/with lock; reject unverified or mismatched users."""
    query=select(UniversityIdentity).where(UniversityIdentity.user_id==user_id)
    if lock:
        query=query.with_for_update()
    identity=db.scalar(query)
    if not identity_valid(db,identity) or (university_id and identity.university_id!=university_id):
        raise HTTPException(403,'需要对应高校的有效身份认证')
    return identity


def member(db, user_id: str, shared_course_id: str):
    """Authorize explicit active platform membership in the given campus course; return its catalogue entity."""
    course=db.get(SharedCourse,shared_course_id)
    if not course:
        raise HTTPException(404,'课程不存在')
    verified(db,user_id,course.university_id)
    membership=db.scalar(select(CourseMembership).where(CourseMembership.user_id==user_id,
        CourseMembership.shared_course_id==shared_course_id,CourseMembership.active.is_(True)))
    if not membership:
        raise HTTPException(403,'请先加入对应课程')
    return course


def readable_grants(db, user_id: str):
    """Return a SQL query containing every shared-read condition, including uploader identity, current revision and live link."""
    identity=verified(db,user_id)
    author=UniversityIdentity.__table__.alias('author_identity')
    domain=UniversityDomain.__table__.alias('author_domain')
    valid_author=exists(select(author.c.id).where(author.c.user_id==MaterialGrant.owner_id,
        author.c.university_id==SharedCourse.university_id,author.c.state=='verified',or_(
            author.c.method.in_(['student_card','other']),and_(author.c.method=='campus_email',exists(select(domain.c.id).where(
                domain.c.university_id==author.c.university_id,domain.c.domain==author.c.mail_domain,domain.c.active.is_(True)))))))
    membership=exists(select(CourseMembership.id).where(CourseMembership.user_id==user_id,
        CourseMembership.shared_course_id==MaterialGrant.shared_course_id,CourseMembership.active.is_(True)))
    linked=exists(select(CourseLink.id).where(CourseLink.course_id==Document.course_id,CourseLink.shared_course_id==MaterialGrant.shared_course_id))
    return select(MaterialGrant,Document,SharedCourse).join(Document,Document.id==MaterialGrant.document_id).join(
        Course,Course.id==Document.course_id).join(SharedCourse,SharedCourse.id==MaterialGrant.shared_course_id).where(
        SharedCourse.university_id==identity.university_id,MaterialGrant.active.is_(True),MaterialGrant.visibility=='university_course',
        MaterialGrant.status=='approved',MaterialGrant.reviewed_revision==Document.revision,Document.state!='deleted',
        Course.deleted.is_(False),Course.owner_id==MaterialGrant.owner_id,membership,linked,valid_author)


def readable(db, user_id: str, grant_id: str):
    """Resolve grant_id through the same query used by search; reject revoked links even after re-sharing."""
    row=db.execute(readable_grants(db,user_id).where(MaterialGrant.id==grant_id).execution_options(populate_existing=True)).first()
    if not row:
        raise HTTPException(404,'资料不存在或访问授权已失效')
    return row
