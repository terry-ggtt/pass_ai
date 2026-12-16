"""Run only the bundled self-authored arithmetic set. An explicit flag allows paid calls."""
import argparse
import json
import time
from pathlib import Path
from hashlib import sha256
from sqlalchemy import select
from app.config import settings
from app.db import SessionLocal
from app.models import User, Course, ModelCall, uid
from app.workflows import generation_graph


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--allow-provider', action='store_true')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not args.allow_provider or not settings.ai_consent:
        parser.error('requires --allow-provider and configured consent in an isolated test DB')
    source = Path('samples/evaluation/core/generation.json').read_bytes()
    dataset = json.loads(source)
    rows = []
    with SessionLocal() as db:
        user = User(email=uid()+'@example.invalid', password_hash='disabled', preferences={'ai_consent':True})
        db.add(user)
        db.flush()
        course = Course(owner_id=user.id,name='synthetic-arithmetic')
        db.add(course)
        db.commit()
        seen = set()
        try:
            for item in dataset['items']:
                stem = item['stem']
                question = dict(type=item['type'], stem=stem, score=3, difficulty='easy',
                                options=item.get('options',{}), knowledge=['四则运算'], source=dict(page=1,quote=stem))
                evidence = [dict(id=item['id'],page=1,text=stem+'。四则运算应先算括号，再乘除后加减。')]
                start = time.perf_counter()
                row = dict(id=item['id'],success=False,correct=False)
                try:
                    result = generation_graph.invoke(dict(kind='answer',course_id=course.id,question=question,
                        evidence=evidence,target_type=item['type'],difficulty='easy',answer_style={}))
                    answer = result['draft']['answer'].strip().strip('$').lower()
                    row.update(success=True,answer=answer,correct=answer==item['expected'].lower(),
                               route=result['report'].get('route','model'),citations=result['draft']['evidence_ids'])
                except Exception as exc:
                    row['error'] = type(exc).__name__
                row['ms'] = round((time.perf_counter()-start)*1000,2)
                calls = [c for c in db.scalars(select(ModelCall).where(ModelCall.course_id==course.id)) if c.id not in seen]
                seen.update(c.id for c in calls)
                row['calls'] = [dict(model=c.model,purpose=c.purpose,**{k:v for k,v in c.usage.items()
                    if k in ('prompt_tokens','completion_tokens','total_tokens','elapsed_ms','http_status','cost',
                             'prompt_cache_hit_tokens','prompt_cache_miss_tokens','estimated_cost')}) for c in calls]
                rows.append(row)
                print(row,flush=True)
                if any(c.usage.get('http_status') in (401,402,403,429) for c in calls) or (not row['success'] and not any('total_tokens' in c.usage for c in calls)):
                    break
        finally:
            user.preferences = {'ai_consent':False}
            db.commit()
    paid = [c for r in rows for c in r['calls']]
    success = sum(r['success'] for r in rows)
    measured = all('total_tokens' in c for c in paid)
    tokens = sum(c['total_tokens'] for c in paid) if measured else None
    output = dict(dataset=dataset['version'],sha256=sha256(source).hexdigest(),status=dataset['status'],
        planned=len(dataset['items']),attempted=len(rows),success=success,calls=len(paid),
        correct=sum(r['correct'] for r in rows),tokens=tokens,
        tokens_per_success=tokens/success if measured and success else None,rows=rows)
    args.output.parent.mkdir(exist_ok=True,parents=True)
    args.output.write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf8')


if __name__ == '__main__':
    main()

