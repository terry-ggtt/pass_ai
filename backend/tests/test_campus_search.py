"""Check full verified catalogue pagination/search beyond the legacy latest 100 rows."""
from uuid import uuid4
from test_campus import campus,bind_and_verify
from app.db import SessionLocal
from app.models import SharedCourse,now
from datetime import timedelta


def test_full_catalogue_search(campus):
    """Use fixture campus actors and 106 isolated rows; assert old teacher/major/alias hits, stable pages and university gate."""
    operator,a,b,other,school=campus
    bind_and_verify(a,operator,school['id'])
    owner=a.get('/api/v1/auth/me').json()['id']
    with SessionLocal() as db:
        for i in range(106):
            db.add(SharedCourse(university_id=school['id'],creator_id=owner,name='高等数学' if i==0 else f'课程{i}',
                course_code=f'CODE{i}',teacher='早期教师' if i==0 else '新教师',major='早期专业' if i==0 else '专业',semester='2026秋',
                fingerprint=uuid4().hex,created_at=now()-timedelta(days=106-i)))
        db.commit()
    url='/api/v1/shared-courses'
    for term in ('早期教师','早期专业','高数','CODE0'):
        result=a.get(url,params={'q':term,'limit':25})
        assert result.status_code==200,result.text
        assert result.json()[0]['course_code']=='CODE0'
    first=a.get(url,params={'limit':25}).json()
    second=a.get(url,params={'limit':25,'offset':25}).json()
    assert len(first)==len(second)==25
    assert not {c['id'] for c in first}&{c['id'] for c in second}
    assert a.get(url,params={'joined_only':True}).json()==[]
    assert b.get(url).status_code==403
    assert a.get(url,params={'offset':-1}).status_code==422
    assert a.get(url,params={'limit':101}).status_code==422
    assert a.get(url,params={'q':'%'}).json()==[]
