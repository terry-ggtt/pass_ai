"""Real Qdrant/PG isolation test with deliberately artificial vectors, independent of provider availability."""
from app.db import SessionLocal
from app.models import User,Course,Document,uid
from app.config import settings
from app import retrieval


def test_qdrant_scope_and_revision_validation(monkeypatch):
    """Identical test vectors across two users cannot cross course scope; stale revisions are discarded."""
    # Only the external embedding provider is substituted; Qdrant and PostgreSQL are real services.
    def fixture_vectors(course_id,texts):
        """Return identical unit vectors for texts, deliberately creating maximal cross-user similarity."""
        return [[1.0]+[0.0]*(settings.embedding_dim-1) for _ in texts]
    monkeypatch.setattr(retrieval,'embeddings',fixture_vectors)
    with SessionLocal() as db:
        users=[User(email=uid()+'@example.com',password_hash='test-only') for _ in range(2)]
        db.add_all(users)
        db.flush()
        courses=[Course(owner_id=user.id,name='隔离检索测试') for user in users]
        db.add_all(courses)
        db.flush()
        docs=[Document(course_id=course.id,filename='private.pdf',storage_key=uid()+'.pdf',sha256=uid(),kind='paper',
            confirmed=True,state='ready',pages=[{'page':1,'text':'private-'+str(index),'method':'fixture'}]) for index,course in enumerate(courses)]
        db.add_all(docs)
        db.commit()
        try:
            for doc,course in zip(docs,courses):
                retrieval.index_document(doc,course.owner_id)
            hits=retrieval.search(db,courses[0],'private')
            assert len(hits)==1 and hits[0]['text']=='private-0'
            docs[0].revision+=1
            db.commit()
            assert retrieval.search(db,courses[0],'private')==[]
        finally:
            for course in courses:
                retrieval.remove_course(course.id)
