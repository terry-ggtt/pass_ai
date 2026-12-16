"""Course-scoped persistence. JSON columns hold versioned content, not authorization."""
from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import String, Text, DateTime, ForeignKey, Integer, Numeric, JSON, UniqueConstraint, Boolean,Index,text,CheckConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base

J = JSON().with_variant(JSONB(), "postgresql")


def uid():
    """Return a random UUID string for a new database entity."""
    return str(uuid4())


def now():
    """Return the current UTC time for persisted timestamps."""
    return datetime.now(timezone.utc)


class Entity:
    """Common UUID and creation timestamp columns."""
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class User(Entity, Base):
    """Private account with a normalized unique email."""
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, server_default='false')
    display_name: Mapped[str] = mapped_column(String(80),default='',server_default='')
    preferences: Mapped[dict] = mapped_column(J,default=dict,server_default='{}')


class AuthSession(Entity, Base):
    """Revocable hashed session and CSRF tokens."""
    __tablename__ = "auth_sessions"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Course(Entity, Base):
    """V0.1 course is also the private exam-project boundary."""
    __tablename__ = "courses"
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    major: Mapped[str] = mapped_column(String(120), default="")
    school: Mapped[str] = mapped_column(String(120), default="")
    teacher: Mapped[str] = mapped_column(String(120), default="")
    semester: Mapped[str] = mapped_column(String(80), default="")
    syllabus_version: Mapped[str] = mapped_column(String(80), default="")
    exam_date: Mapped[str] = mapped_column(String(10), default="")
    exam_type: Mapped[str] = mapped_column(String(80), default="期末闭卷")
    version: Mapped[int] = mapped_column(Integer, default=0)
    deleted: Mapped[bool] = mapped_column(Boolean, default=False)


class Scoped:
    """Foreign key scope carried by every private course resource."""
    course_id: Mapped[str] = mapped_column(ForeignKey("courses.id"), index=True)


class Document(Entity, Scoped, Base):
    """Private source file plus editable, versioned parsing preview."""
    __tablename__ = "documents"
    filename: Mapped[str] = mapped_column(String(255))
    file_blob_id: Mapped[str | None] = mapped_column(ForeignKey('file_blobs.id'), nullable=True, index=True)
    description: Mapped[str] = mapped_column(Text, default='', server_default='')
    storage_key: Mapped[str] = mapped_column(String(80), unique=True)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    teacher: Mapped[str] = mapped_column(String(120), default="")
    syllabus_version: Mapped[str] = mapped_column(String(80), default="")
    trust: Mapped[float] = mapped_column(Numeric(4, 3), default=.8)
    complete: Mapped[bool] = mapped_column(Boolean, default=False)
    paper_key: Mapped[str] = mapped_column(String(120), default="")
    total_score: Mapped[float | None] = mapped_column(Numeric(8, 2), nullable=True)
    state: Mapped[str] = mapped_column(String(30), default="queued")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    indexed_revision: Mapped[int | None] = mapped_column(Integer,nullable=True)
    pages: Mapped[list] = mapped_column(J, default=list)
    extraction: Mapped[dict] = mapped_column(J, default=dict)
    warnings: Mapped[list] = mapped_column(J, default=list)


Index('ix_documents_ready_revision',Document.course_id,Document.id,Document.revision,
      postgresql_where=text("state = 'ready'"))


class Revision(Entity, Scoped, Base):
    """Immutable document snapshot retained whenever a user edits or confirms."""
    __tablename__ = "document_revisions"
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(J)
    __table_args__ = (UniqueConstraint("document_id", "number"),)


class KnowledgePoint(Entity, Scoped, Base):
    """Canonical course knowledge point with manually confirmable aliases/relations."""
    __tablename__ = "knowledge_points"
    name: Mapped[str] = mapped_column(String(120))
    aliases: Mapped[list] = mapped_column(J, default=list)
    related_ids: Mapped[list] = mapped_column(J, default=list)
    __table_args__ = (UniqueConstraint("course_id", "name"),)


class Question(Entity, Scoped, Base):
    """Question content and provenance; subquestions remain in the validated content tree."""
    __tablename__ = "questions"
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id"), nullable=True, index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    origin: Mapped[str] = mapped_column(String(20), default="historical")
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    content: Mapped[dict] = mapped_column(J)
    __table_args__ = (UniqueConstraint("document_id", "ordinal"),)


class QuestionKnowledge(Base):
    """Relational many-to-many mapping; allocation is normalized on publication."""
    __tablename__ = "question_knowledge"
    question_id: Mapped[str] = mapped_column(ForeignKey("questions.id"), primary_key=True)
    knowledge_id: Mapped[str] = mapped_column(ForeignKey("knowledge_points.id"), primary_key=True, index=True)
    allocation: Mapped[float] = mapped_column(Numeric(8, 6))


class Analysis(Entity, Scoped, Base):
    """Reproducible score snapshot with input manifest and algorithm parameters."""
    __tablename__ = "analyses"
    input_version: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict] = mapped_column(J)


class Job(Entity, Scoped, Base):
    """Durable work item; Redis contains only wake-up messages."""
    __tablename__ = "jobs"
    kind: Mapped[str] = mapped_column(String(30))
    resource_id: Mapped[str] = mapped_column(String(36))
    state: Mapped[str] = mapped_column(String(24), default="queued", index=True)
    input: Mapped[dict] = mapped_column(J, default=dict)
    result: Mapped[dict] = mapped_column(J, default=dict)
    stage: Mapped[str] = mapped_column(String(40), default="queued")
    error: Mapped[str] = mapped_column(Text, default="")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    lease_token: Mapped[str | None] = mapped_column(String(36), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)


class ModelCall(Entity, Scoped, Base):
    """Durable bounded model result cache; includes model/prompt/input fingerprint."""
    __tablename__ = "model_calls"
    cache_key: Mapped[str] = mapped_column(String(64), unique=True)
    model: Mapped[str] = mapped_column(String(100))
    purpose: Mapped[str] = mapped_column(String(40))
    output: Mapped[dict] = mapped_column(J, default=dict)
    usage: Mapped[dict] = mapped_column(J, default=dict)


Index('ix_calls_course_time',ModelCall.course_id,ModelCall.created_at)


class Exam(Entity, Scoped, Base):
    """Timed private exam; frozen item snapshots never expose answers before submission."""
    __tablename__ = "exams"
    title: Mapped[str] = mapped_column(String(120))
    mode: Mapped[str] = mapped_column(String(30))
    state: Mapped[str] = mapped_column(String(24), default="in_progress")
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    items: Mapped[list] = mapped_column(J)
    responses: Mapped[dict] = mapped_column(J, default=dict)
    save_version: Mapped[int] = mapped_column(Integer, default=0)
    grading: Mapped[dict] = mapped_column(J, default=dict)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True),nullable=True)
    selection_meta: Mapped[dict] = mapped_column(J,default=dict,server_default='{}')


class WrongQuestion(Entity, Scoped, Base):
    """One tracking row per question, retaining all incorrect attempt evidence."""
    __tablename__ = "wrong_questions"
    question_id: Mapped[str] = mapped_column(ForeignKey("questions.id"))
    history: Mapped[list] = mapped_column(J, default=list)
    mastered: Mapped[bool] = mapped_column(Boolean, default=False)
    __table_args__ = (UniqueConstraint("course_id", "question_id"),)


class StudyPlan(Entity, Scoped, Base):
    """Editable dated tasks with explicit completion state and priority basis."""
    __tablename__ = "study_plans"
    basis_version: Mapped[int] = mapped_column(Integer)
    items: Mapped[list] = mapped_column(J)


class SprintReport(Entity, Scoped, Base):
    """Private, reproducible sprint budget/results; learning completion remains owner-scoped."""
    __tablename__ = 'sprint_reports'
    input_version: Mapped[int] = mapped_column(Integer)
    input_fingerprint: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(J)
    __table_args__ = (Index('ix_sprint_reports_course_created', 'course_id', 'created_at'),)


class University(Entity, Base):
    """Operator-maintained institution directory; identifiers never derive from course names."""
    __tablename__='universities'
    code: Mapped[str] = mapped_column(String(80),unique=True)
    name: Mapped[str] = mapped_column(String(160),index=True)
    type: Mapped[str] = mapped_column(String(80))
    region: Mapped[str] = mapped_column(String(120))
    version: Mapped[int] = mapped_column(Integer,default=1)


class UniversityDomain(Entity, Base):
    """An explicitly reviewed campus mailbox domain and its public authoritative evidence."""
    __tablename__='university_domains'
    university_id: Mapped[str] = mapped_column(ForeignKey('universities.id'),index=True)
    domain: Mapped[str] = mapped_column(String(253),unique=True)
    evidence_url: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean,default=True)
    reviewer_id: Mapped[str] = mapped_column(ForeignKey('users.id'))


class UniversityIdentity(Entity, Base):
    """One current binding per user; no student number or credential image in public profile."""
    __tablename__='university_identities'
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'),unique=True)
    university_id: Mapped[str] = mapped_column(ForeignKey('universities.id'),index=True)
    state: Mapped[str] = mapped_column(String(20),default='unverified')
    method: Mapped[str] = mapped_column(String(30),default='')
    mail_domain: Mapped[str] = mapped_column(String(253),default='')
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True),nullable=True)


class IdentityReview(Entity, Base):
    """Private short-lived credential or email challenge; only minimal review metadata survives resolution."""
    __tablename__='identity_reviews'
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'),index=True)
    university_id: Mapped[str] = mapped_column(ForeignKey('universities.id'))
    method: Mapped[str] = mapped_column(String(30))
    state: Mapped[str] = mapped_column(String(20),default='pending',index=True)
    file_key: Mapped[str | None] = mapped_column(String(80),nullable=True)
    destination: Mapped[str] = mapped_column(String(254),default='')
    token_hash: Mapped[str] = mapped_column(String(64),default='')
    attempts: Mapped[int] = mapped_column(Integer,default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),index=True)
    reviewer_id: Mapped[str | None] = mapped_column(ForeignKey('users.id'),nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True),nullable=True)
    reason: Mapped[str] = mapped_column(String(80),default='')


class SharedCourse(Entity, Base):
    """Campus course catalogue entry, distinct from each student's private preparation course."""
    __tablename__='shared_courses'
    university_id: Mapped[str] = mapped_column(ForeignKey('universities.id'),index=True)
    name: Mapped[str] = mapped_column(String(120))
    course_code: Mapped[str] = mapped_column(String(80),default='')
    major: Mapped[str] = mapped_column(String(120))
    teacher: Mapped[str] = mapped_column(String(120))
    semester: Mapped[str] = mapped_column(String(80))
    fingerprint: Mapped[str] = mapped_column(String(64),unique=True)
    creator_id: Mapped[str] = mapped_column(ForeignKey('users.id'))


class CourseMembership(Entity, Base):
    """Explicit platform course membership; does not assert official university enrollment."""
    __tablename__='course_memberships'
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'),index=True)
    shared_course_id: Mapped[str] = mapped_column(ForeignKey('shared_courses.id'),index=True)
    active: Mapped[bool] = mapped_column(Boolean,default=True)
    __table_args__=(UniqueConstraint('user_id','shared_course_id'),)


class CourseLink(Entity, Base):
    """Explicit link between an owned private course and a matching campus course."""
    __tablename__='course_links'
    course_id: Mapped[str] = mapped_column(ForeignKey('courses.id'),unique=True)
    shared_course_id: Mapped[str] = mapped_column(ForeignKey('shared_courses.id'))


class FileBlob(Entity, Base):
    """Content-addressed original bytes; independent uploads and authorizations keep separate IDs."""
    __tablename__='file_blobs'
    sha256: Mapped[str] = mapped_column(String(64),unique=True)
    storage_key: Mapped[str] = mapped_column(String(80),unique=True)
    byte_size: Mapped[int] = mapped_column(Integer)
    purged: Mapped[bool] = mapped_column(Boolean,default=False)


class MaterialGrant(Entity, Base):
    """Revocable and moderated permission for exactly one upload revision; re-sharing creates a fresh grant ID."""
    __tablename__='material_grants'
    document_id: Mapped[str] = mapped_column(ForeignKey('documents.id'),index=True)
    shared_course_id: Mapped[str] = mapped_column(ForeignKey('shared_courses.id'),index=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey('users.id'),index=True)
    visibility: Mapped[str] = mapped_column(String(30),default='university_course')
    active: Mapped[bool] = mapped_column(Boolean,default=True)
    status: Mapped[str] = mapped_column(String(20),default='pending',index=True)
    submitted_revision: Mapped[int] = mapped_column(Integer)
    reviewed_revision: Mapped[int | None] = mapped_column(Integer,nullable=True)
    description: Mapped[str] = mapped_column(Text,default='')
    upload_source: Mapped[str] = mapped_column(String(300))
    license_note: Mapped[str] = mapped_column(String(500))
    reviewer_id: Mapped[str | None] = mapped_column(ForeignKey('users.id'),nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True),nullable=True)
    rejection_reason: Mapped[str] = mapped_column(String(300),default='')
    checks: Mapped[dict] = mapped_column(J,default=dict)
    provenance_kind: Mapped[str] = mapped_column(String(30),default='unknown',server_default='unknown')
    __table_args__=(Index('uq_material_grants_active_document','document_id',unique=True,postgresql_where=text('active')),
        CheckConstraint("status IN ('pending','approved','rejected')",name='ck_material_grant_status'),
        CheckConstraint("visibility = 'university_course'",name='ck_material_grant_visibility'))


class GovernanceEvent(Entity, Base):
    """Minimal identity/sharing audit; never contains credentials, mailbox tokens or student numbers."""
    __tablename__='governance_events'
    actor_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    action: Mapped[str] = mapped_column(String(50))
    target_id: Mapped[str] = mapped_column(String(36),index=True)
    detail: Mapped[dict] = mapped_column(J,default=dict)


class SharedProjection(Entity, Base):
    """Immutable approved-source projection; authorization always comes from current grant policy, never this cache."""
    __tablename__='shared_projections'
    grant_id: Mapped[str] = mapped_column(ForeignKey('material_grants.id'),index=True)
    shared_course_id: Mapped[str] = mapped_column(ForeignKey('shared_courses.id'),index=True)
    revision: Mapped[int] = mapped_column(Integer)
    embedding_version: Mapped[str] = mapped_column(String(180))
    status: Mapped[str] = mapped_column(String(20),default='queued',index=True)
    payload: Mapped[dict] = mapped_column(J,default=dict)
    job_id: Mapped[str | None] = mapped_column(ForeignKey('jobs.id'),nullable=True)
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True),nullable=True)
    __table_args__=(UniqueConstraint('grant_id','revision','embedding_version'),)


class SharedCorrection(Entity, Base):
    """Auditable human proposals for shared aliases or scanned-paper duplicate links, never personal learning records."""
    __tablename__='shared_corrections'
    shared_course_id: Mapped[str] = mapped_column(ForeignKey('shared_courses.id'),index=True)
    proposer_id: Mapped[str] = mapped_column(ForeignKey('users.id'),index=True)
    kind: Mapped[str] = mapped_column(String(30))
    payload: Mapped[dict] = mapped_column(J)
    status: Mapped[str] = mapped_column(String(20),default='pending',index=True)
    reviewer_id: Mapped[str | None] = mapped_column(ForeignKey('users.id'),nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True),nullable=True)
    reason: Mapped[str] = mapped_column(String(300),default='')


class SharedAlias(Entity, Base):
    """Operator-approved course-local normalization; no cross-course/private alias reuse."""
    __tablename__='shared_aliases'
    shared_course_id: Mapped[str] = mapped_column(ForeignKey('shared_courses.id'),index=True)
    alias: Mapped[str] = mapped_column(String(120))
    canonical: Mapped[str] = mapped_column(String(120))
    correction_id: Mapped[str] = mapped_column(ForeignKey('shared_corrections.id'))
    __table_args__=(UniqueConstraint('shared_course_id','alias'),)


class MaterialUse(Entity, Base):
    """At most one non-author material-use credit per reader/upload/UTC day; peers see only aggregate counts."""
    __tablename__='material_uses'
    actor_id: Mapped[str] = mapped_column(ForeignKey('users.id'),index=True)
    document_id: Mapped[str] = mapped_column(ForeignKey('documents.id'),index=True)
    day: Mapped[str] = mapped_column(String(10))
    __table_args__=(UniqueConstraint('actor_id','document_id','day'),)


class StudyOrganization(Entity, Base):
    """One reversible, versioned organization per private course; original knowledge IDs and questions remain intact."""
    __tablename__='study_organizations'
    course_id: Mapped[str] = mapped_column(ForeignKey('courses.id'),unique=True)
    revision: Mapped[int] = mapped_column(Integer,default=1)
    payload: Mapped[dict] = mapped_column(J,default=dict)

class CommunityPost(Entity, Base):
    """Course-member discussion with optional live-authorized material association."""
    __tablename__='community_posts'
    shared_course_id: Mapped[str] = mapped_column(ForeignKey('shared_courses.id'),index=True)
    author_id: Mapped[str] = mapped_column(ForeignKey('users.id'),index=True)
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)
    grant_id: Mapped[str | None] = mapped_column(ForeignKey('material_grants.id'),nullable=True)
    deleted: Mapped[bool] = mapped_column(Boolean,default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),default=now)
    __table_args__=(CheckConstraint("kind IN ('experience','recommendation','discussion')",name='ck_post_kind'),)


class CommunityReply(Entity, Base):
    """Bounded threaded replies; deleted parents remain content-free tombstones."""
    __tablename__='community_replies'
    post_id: Mapped[str] = mapped_column(ForeignKey('community_posts.id'),index=True)
    author_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    parent_id: Mapped[str | None] = mapped_column(ForeignKey('community_replies.id'),nullable=True)
    body: Mapped[str] = mapped_column(Text)
    deleted: Mapped[bool] = mapped_column(Boolean,default=False)


class CommunityLike(Entity, Base):
    """One idempotent like per post/user; aggregates are queried, never incremented blindly."""
    __tablename__='community_likes'
    post_id: Mapped[str] = mapped_column(ForeignKey('community_posts.id'),index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    __table_args__=(UniqueConstraint('post_id','user_id'),)


class MaterialRating(Entity, Base):
    """One mutable rating per source document revision/user across re-publications."""
    __tablename__='material_ratings'
    document_id: Mapped[str] = mapped_column(ForeignKey('documents.id'),index=True)
    revision: Mapped[int] = mapped_column(Integer)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    value: Mapped[int] = mapped_column(Integer)
    __table_args__=(UniqueConstraint('document_id','revision','user_id'),CheckConstraint('value IN (0,1,2)',name='ck_rating_value'))


class MaterialReference(Entity, Base):
    """Private processing projection tied to a revocable grant; original bytes remain shared."""
    __tablename__='material_references'
    course_id: Mapped[str] = mapped_column(ForeignKey('courses.id'),index=True)
    grant_id: Mapped[str] = mapped_column(ForeignKey('material_grants.id'))
    revision: Mapped[int] = mapped_column(Integer)
    document_id: Mapped[str] = mapped_column(ForeignKey('documents.id'),unique=True)
    active: Mapped[bool] = mapped_column(Boolean,default=True)
    __table_args__=(UniqueConstraint('course_id','grant_id'),)


class CommunityReport(Entity, Base):
    """Minimal report and operator decision; no public reporter identity."""
    __tablename__='community_reports'
    reporter_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    target_type: Mapped[str] = mapped_column(String(20))
    target_id: Mapped[str] = mapped_column(String(36),index=True)
    reason: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20),default='pending')
    decision_note: Mapped[str] = mapped_column(String(500),default='')
    reviewer_id: Mapped[str | None] = mapped_column(ForeignKey('users.id'),nullable=True)
