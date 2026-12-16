"""Finalize a fresh restored database: invalidate sessions/ephemeral identity secrets and rebuild derived indexes."""
from hashlib import sha256
from sqlalchemy import select,delete
from app.db import SessionLocal
from app.models import AuthSession,IdentityReview,UniversityIdentity,Job,ModelCall,Document,Course,SharedProjection,MaterialGrant,now
from app.jobs import enqueue
from app.shared_kb import embedding_version


def main():
    """Reset interrupted/ephemeral state only on an explicitly restored database; preserve study records and schedule real indexes for active sources."""
    with SessionLocal() as db:
        db.execute(delete(AuthSession))
        for review in db.scalars(select(IdentityReview).where(IdentityReview.state=='pending')):
            review.state='rejected'
            review.reason='restore_requires_resubmit'
            review.file_key=None
            review.destination=''
            review.token_hash=''
            review.reviewed_at=now()
        for identity in db.scalars(select(UniversityIdentity).where(UniversityIdentity.state=='pending')):
            identity.state='unverified'
        for job in db.scalars(select(Job).where(Job.state=='running')):
            job.state='queued'
            job.lease_token=None
            job.lease_until=None
        for call in db.scalars(select(ModelCall)):
            if not call.output:
                call.cache_key=sha256((call.cache_key+call.id+'restore').encode()).hexdigest()
        documents=list(db.scalars(select(Document).join(Course).where(Course.deleted.is_(False),Document.confirmed.is_(True),Document.state!='deleted')))
        for doc in documents:
            active=db.scalar(select(Job.id).where(Job.course_id==doc.course_id,Job.resource_id==doc.id,Job.kind=='index',Job.state=='queued',Job.input['revision'].as_integer()==doc.revision))
            if not active:
                enqueue(db,doc.course_id,'index',doc.id,{'revision':doc.revision})
            doc.state='indexing'
        for projection in db.scalars(select(SharedProjection)):
            projection.payload={}
            grant=db.get(MaterialGrant,projection.grant_id)
            doc=db.get(Document,grant.document_id)
            if grant.active and grant.status=='approved' and grant.reviewed_revision==doc.revision==projection.revision and projection.embedding_version==embedding_version():
                projection.status='queued'
                active=db.scalar(select(Job).where(Job.resource_id==projection.id,Job.kind=='shared_index',Job.state=='queued'))
                projection.job_id=(active or enqueue(db,doc.course_id,'shared_index',projection.id,{'revision':doc.revision,'grant_id':grant.id})).id
            else:
                projection.status='withdrawn'
        db.commit()
    print('Restored sessions/ephemeral credentials invalidated; derived indexes scheduled')


if __name__=='__main__':
    main()
