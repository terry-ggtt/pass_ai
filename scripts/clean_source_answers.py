"""Targeted local repair of contaminated answer fields; no source files, question identities or model calls are changed."""
import argparse
import json
from copy import deepcopy
from sqlalchemy import select,func
from app.db import SessionLocal
from app.models import Course,Document,Question,ModelCall
from app.answer_quality import sanitize,invalid,VERSION


def main():
    """Read CLI course and optional apply; sanitize only that course's current answers and print counts. Dry runs roll back; active generation makes repair fail safely."""
    from app.models import Job
    parser=argparse.ArgumentParser()
    parser.add_argument('--course',required=True)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    with SessionLocal() as db:
        course=db.scalar(select(Course).where(Course.id==args.course,Course.deleted.is_(False)).with_for_update())
        if not course:raise ValueError('课程不存在')
        if db.scalar(select(Job.id).where(Job.course_id==course.id,Job.state.in_(['running','queued']),Job.kind.in_(['extract','vision','generate']))):
            raise ValueError('课程仍有提取或生成任务，请完成后再清理')
        before=db.scalar(select(func.count()).select_from(ModelCall).where(ModelCall.course_id==args.course))
        counts={'documents':0,'questions':0,'proof_questions':0,'bad_bundles':0}
        for doc in db.scalars(select(Document).where(Document.course_id==course.id,Document.state!='deleted').with_for_update()):
            data=deepcopy(doc.extraction)
            data['questions']=[sanitize(q) for q in data.get('questions',[])]
            data['answer_fragments']=[f for f in data.get('answer_fragments',[]) if not invalid(f.get('answer') or f.get('text',''),f.get('question_stem',''))]
            if data!=doc.extraction:
                data['answer_cleanup']={'version':VERSION}
                doc.extraction=data
                counts['documents']+=1
        for row in db.scalars(select(Question).where(Question.course_id==course.id).with_for_update()):
            data=sanitize(row.content)
            if data!=row.content:
                counts['questions']+=1
                counts['proof_questions']+=row.content.get('type')=='proof'
                counts['bad_bundles']+=bool(row.content.get('answer_bundle') and not data.get('answer_bundle'))
                row.content=data
        if args.apply:
            if counts['documents'] or counts['questions']:course.version+=1
            db.commit()
        else:db.rollback()
        after=db.scalar(select(func.count()).select_from(ModelCall).where(ModelCall.course_id==args.course))
        print(json.dumps({**counts,'applied':args.apply,'model_calls_added':after-before}))


if __name__=='__main__':
    main()
