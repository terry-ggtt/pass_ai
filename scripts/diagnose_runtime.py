"""Operator-only local diagnostics: aggregate queues and SQL timing without exporting student contents or query parameters."""
import json
from sqlalchemy import select,func,text
from app.db import SessionLocal
from app.models import Job,Course,now


def main():
    """Print current DB queue aggregates and one scoped job-list EXPLAIN timing; requires deployment-side database access, not an unprivileged web route."""
    with SessionLocal() as db:
        counts=dict(db.execute(select(Job.state,func.count()).group_by(Job.state)).all())
        oldest=db.scalar(select(func.min(Job.created_at)).where(Job.state=='queued'))
        course=db.scalar(select(Course.id).where(Course.deleted.is_(False)).limit(1))
        result={'queue':counts,'oldest_queued_seconds':max(0,(now()-oldest).total_seconds()) if oldest else 0,
            'expired_running_leases':db.scalar(select(func.count()).select_from(Job).where(Job.state=='running',Job.lease_until<now()))}
        if course:
            plan=db.execute(text('EXPLAIN (ANALYZE, FORMAT JSON) SELECT id FROM jobs WHERE course_id=:course ORDER BY created_at DESC LIMIT 100'),{'course':course}).scalar_one()[0]
            result['scoped_jobs_query']={'planning_ms':plan['Planning Time'],'execution_ms':plan['Execution Time']}
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    main()
