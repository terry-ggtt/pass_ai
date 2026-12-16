"""Read-only verification of one explicitly selected real course, exposing aggregate counts only."""
import argparse
import json
from sqlalchemy import select,func
from app.db import SessionLocal
from app.models import Course,ModelCall
from app.sprint_api import inputs
from app.sprint import backtest,SprintInput
from app.ai_budget import summary


def main():
    """Probe specified course's 2023/2024 replay and usage without models or mutation; print only bounded aggregate results."""
    parser=argparse.ArgumentParser()
    parser.add_argument('--course',required=True)
    args=parser.parse_args()
    with SessionLocal() as db:
        course=db.get(Course,args.course)
        if not course or course.deleted:
            raise ValueError('课程不存在')
        before=db.scalar(select(func.count()).select_from(ModelCall))
        docs,points,bank,personal,target=inputs(db,course)
        result=backtest(docs,points,bank,target,SprintInput(),2023,2024)
        usage=summary(db,course)
        after=db.scalar(select(func.count()).select_from(ModelCall))
        print(json.dumps({'documents':len(docs),'questions':sum(len(d['extraction'].get('questions',[])) for d in docs),
            'remaining_candidates':sum(len(d['extraction'].get('unresolved',[])) for d in docs),
            'training_papers':result['training_papers'],'holdout_papers':result['holdout_papers'],
            'known_year_sources':sum(s['eligible'] for s in result['source_audit']),'unknown_year_sources':sum(not s['year'] for s in result['source_audit']),
            'question_coverage':result['question_coverage'],'score_weighted_coverage':result['score_weighted_coverage'],
            'unstable':result['unstable'],'model_calls_added':after-before,'automatic_answers':usage['automatic_answers'],
            'today_calls':usage['course']['calls'],'today_tokens':usage['course']['tokens'],'token_limit':usage['course']['token_limit']},ensure_ascii=True))


if __name__=='__main__':
    main()
