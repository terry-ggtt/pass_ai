"""Explicit zero-model cleanup of one owned automatic course's legacy incomplete candidates; original files and existing answers remain."""
import argparse
from sqlalchemy import select
from app.db import SessionLocal
from app.models import Course,Document,Question
from app.recovery_policy import finalize
from app.content import remap


def main():
    """Apply a specified course's literal candidate validation/drop policy only with --apply; print counts, never question text or user credentials."""
    parser=argparse.ArgumentParser()
    parser.add_argument('--course',required=True)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    with SessionLocal() as db:
        course=db.scalar(select(Course).where(Course.id==args.course,Course.deleted.is_(False)).with_for_update())
        if not course:
            raise ValueError('课程不存在')
        changed=accepted=discarded=0
        for doc in db.scalars(select(Document).where(Document.course_id==course.id,Document.state!='deleted')):
            stamp=doc.extraction.get('verification',{})
            if not doc.extraction.get('unresolved') or stamp.get('mode')!='automatic' or stamp.get('revision')!=doc.revision:
                continue
            before=len(doc.extraction.get('questions',[]))
            output=finalize({**doc.extraction,'questions':list(doc.extraction.get('questions',[]))},doc.pages)
            for index,content in enumerate(output['questions'][before:],before):
                if not db.scalar(select(Question.id).where(Question.document_id==doc.id,Question.ordinal==index)):
                    question=Question(course_id=course.id,document_id=doc.id,ordinal=index,origin='historical',confirmed=True,content=content)
                    db.add(question);db.flush();remap(db,question)
            doc.extraction=output
            doc.confirmed=True
            changed+=1
            accepted+=output['repair_summary']['local_accepted']
            discarded+=output['repair_summary']['discarded']
        if changed:
            course.version+=1
        if args.apply:db.commit()
        else:db.rollback()
        print({'applied':args.apply,'documents':changed,'local_accepted':accepted,'discarded':discarded,'model_calls':0})


if __name__=='__main__':
    main()
