"""Supplement dates for one explicitly selected course, never re-extract questions or call models."""
import argparse
import json
from sqlalchemy import select
from app.db import SessionLocal
from app.models import Course,Document,ModelCall
from app.assets import file_path
from app.exam_dates import enrich,assess


def main():
    """Read CLI course and optional apply; print per-file dates and local-only audit. Default rolls back; apply only updates date page metadata and missing document years under owner-course lock."""
    parser=argparse.ArgumentParser()
    parser.add_argument('--course',required=True)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    with SessionLocal() as db:
        course=db.scalar(select(Course).where(Course.id==args.course,Course.deleted.is_(False)).with_for_update())
        if not course:raise ValueError('课程不存在')
        count=len(list(db.scalars(select(ModelCall.id).where(ModelCall.course_id==course.id))))
        output=[]
        changed=0
        for doc in db.scalars(select(Document).where(Document.course_id==course.id,Document.state!='deleted').with_for_update()):
            pages=enrich(file_path(db,doc),doc.filename,doc.pages)
            report=assess(doc.filename,pages,doc.year,explicit=doc.year is not None and doc.extraction.get('date_override')==doc.year)
            output.append({'filename':doc.filename,'year':report['year'],'status':report['status'],
                'message':report['message'],'basis':report['basis']})
            if doc.pages!=pages or doc.year is None and report['year']:
                changed+=1
                doc.pages=pages
                if doc.year is None and report['year']:doc.year=report['year']
        if args.apply:
            if changed:course.version+=1
            db.commit()
        else:db.rollback()
        after=len(list(db.scalars(select(ModelCall.id).where(ModelCall.course_id==args.course))))
        print(json.dumps({'applied':args.apply,'changed':changed,'sources':output,'model_calls_added':after-count},ensure_ascii=True))


if __name__=='__main__':
    main()
