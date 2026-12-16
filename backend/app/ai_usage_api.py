"""Owner-only usage and operator-only service-balance circuit reset."""
from fastapi import APIRouter
from sqlalchemy import select
from .sharing_api import DB,USER
from .auth import course_owned
from .ai_budget import summary,provider_scope
from .config import settings
from .models import ModelCall
from .campus_policy import require_operator

router=APIRouter(prefix='/api/v1',tags=['ai-usage'])


@router.get('/courses/{course_id}/ai-usage')
def usage(course_id:str,db:DB,user:USER):
    """Return only caller-owned course/account budget aggregates, current stop reason and reset time for course_id."""
    return summary(db,course_owned(db,course_id,user))


@router.post('/ops/model-circuit/reset')
def reset(db:DB,user:USER):
    """Allow authenticated operator user to clear current provider-balance circuit in db after refill; quotas and usage records remain intact."""
    require_operator(db,user)
    scope=provider_scope(settings.llm_base,settings.api_key,'chat/completions')
    count=0
    for row in db.scalars(select(ModelCall).where(ModelCall.usage['provider_scope'].as_string()==scope,ModelCall.usage['http_status'].as_integer()==402)):
        row.usage={**row.usage,'circuit_cleared':True}
        count+=1
    db.commit()
    return {'cleared':count,'notice':'已恢复服务请求；每日用量仍按原预算核算，请勿通过重试绕过预算。'}
