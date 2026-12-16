"""Queue an idempotent refresh of an existing course after a model/chunk configuration change."""
import argparse
from sqlalchemy import select
from app.db import SessionLocal
from app.models import Course,Document,Job
from app.jobs import enqueue,wake
from app.retrieval import collection
from app.study_automation import automatic_source


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('course_id')
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    with SessionLocal() as db:
        course=db.scalar(select(Course).where(Course.id==args.course_id,Course.deleted.is_(False)).with_for_update())
        if course is None:
            parser.error('No active course')
        running=set(db.scalars(select(Job.resource_id).where(Job.course_id==course.id,
            Job.kind=='index',Job.state.in_(['queued','running']))))
        documents=list(db.scalars(select(Document).where(Document.course_id==course.id,
                       Document.state.in_(['ready','index_failed']))))
        todo=[d for d in documents if d.id not in running and (d.confirmed or automatic_source(d))]
        print('collection',collection(),'documents',len(todo),'apply',args.apply)
        if args.apply:
            for doc in todo:
                enqueue(db,course.id,'index',doc.id,{'revision':doc.revision})
            db.commit()
            wake()


if __name__=='__main__':
    main()
