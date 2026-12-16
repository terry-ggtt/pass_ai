"""Read-only official school name suggestions; no institution binding or email-domain inference."""
from functools import lru_cache
from pathlib import Path
import json
from fastapi import APIRouter,HTTPException
from .sharing_api import USER
from datetime import datetime,timezone,timedelta
from .course_names import name_options
from .sharing_api import DB,catalogue as shared_catalogue

router=APIRouter(prefix='/api/v1',tags=['course-options'])


def current_semester(at=None):
    """Return suggested Chinese semester at aware datetime at (default now), using UTC+8 and February/August boundaries."""
    local=(at or datetime.now(timezone.utc)).astimezone(timezone(timedelta(hours=8)))
    year,month=local.year,local.month
    return f'{year if month>=2 else year-1}{"春" if 2<=month<=7 else "秋"}'


@router.get('/course-options/names')
def names(db:DB,user:USER,q:str=''):
    """Suggest canonical names for q and verified caller's campus catalogue; return metadata without linking or granting membership."""
    if len(q)>120:
        raise HTTPException(422,'课程查询过长')
    generic=[{'name':name,'source':'常见课程名称'} for name in name_options(q)]
    candidates=[]
    if q.strip():
        try:
            candidates=shared_catalogue(db,user,q,offset=0,limit=12)
        except HTTPException as exc:
            if exc.status_code!=403:
                raise
    return {'items':generic,'shared_courses':candidates,'semester':current_semester()}


@lru_cache(maxsize=1)
def catalogue():
    """Load bundled official metadata once per process; return source manifest and ordinary university rows without runtime network calls."""
    return json.loads((Path(__file__).parent/'data'/'universities-2026.json').read_text(encoding='utf-8'))


@router.get('/course-options/schools')
def schools(user:USER,q:str='',limit:int=30):
    """Return authenticated prefix-first name matches for query q up to limit; this metadata lookup grants no identity or sharing permissions."""
    if len(q)>120 or not 1<=limit<=50:
        raise HTTPException(422,'学校查询范围无效')
    data=catalogue()
    query=q.strip()
    matches=[s for s in data['schools'] if query in s['name']]
    matches.sort(key=lambda s:(not s['name'].startswith(query),len(s['name']),s['code']))
    return {'items':matches[:limit],'as_of':data['as_of'],'source_url':data['source_url'],'total_matches':len(matches)}
