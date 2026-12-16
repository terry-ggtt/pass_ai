"""Private token accounting and provider-balance circuit; no credentials or raw prompts are exposed."""
from datetime import timedelta, timezone
from zoneinfo import ZoneInfo
from hashlib import sha256
import json
from sqlalchemy import select
from .models import ModelCall,Course,now
from .config import settings


def day_start():
    """Return today's China midnight in UTC, shared by admission and the visible next-reset clock."""
    return now().astimezone(ZoneInfo('Asia/Shanghai')).replace(hour=0,minute=0,second=0,microsecond=0).astimezone(timezone.utc)


def provider_scope(base,key,endpoint):
    """Return an opaque base/credential/endpoint identity for balance circuit isolation; raw key never enters persistence."""
    return sha256(json.dumps([base,sha256(key.encode()).hexdigest(),endpoint]).encode()).hexdigest()


def token_reservation(body):
    """Estimate a conservative reservation from body text and bounded image count plus max output; not a monetary quote."""
    messages=[]
    images=0
    for message in body.get('messages',[]):
        content=message.get('content','')
        if isinstance(content,list):
            images+=sum(part.get('type')=='image_url' for part in content)
            content='\n'.join(part.get('text','') for part in content if part.get('type')=='text')
        messages.append(str(content))
    text='\n'.join(messages) if messages else json.dumps(body.get('input',[]),ensure_ascii=False)
    return (len(text.encode('utf-8'))+2)//3+images*2048+int(body.get('max_tokens',0))


def used_tokens(usage):
    """Return measured total tokens in usage, or reserved tokens for pending/unknown attempts; provider-rejected requests reserve zero."""
    if usage.get('request_rejected'):
        return 0
    if 'total_tokens' in usage:
        return int(usage['total_tokens'])
    if 'prompt_tokens' in usage or 'completion_tokens' in usage:
        return int(usage.get('prompt_tokens',0))+int(usage.get('completion_tokens',0))
    return int(usage.get('reserved_tokens',0))


def summary(db,course,scope=None):
    """Return owned course/account daily aggregate limits and current provider circuit; db/course are already ownership checked."""
    start=day_start()
    calls=list(db.execute(select(ModelCall.course_id,ModelCall.usage).join(Course).where(Course.owner_id==course.owner_id,ModelCall.created_at>=start)))
    own=[usage for cid,usage in calls if cid==course.id]
    all_usage=[usage for cid,usage in calls]
    scope=scope or provider_scope(settings.llm_base,settings.api_key,'chat/completions')
    blocked=db.scalar(select(ModelCall.id).where(ModelCall.usage['provider_scope'].as_string()==scope,
        ModelCall.usage['http_status'].as_integer()==402,ModelCall.usage['circuit_cleared'].as_boolean().is_not(True),ModelCall.created_at>=now()-timedelta(hours=1))) is not None
    result={'reset_at':(start+timedelta(days=1)).isoformat(),'automatic_answers':settings.auto_generate_answers,'provider_blocked':blocked,'budget_enabled':settings.ai_budget_enabled}
    for key,usage,limit,budget in [('course',own,settings.daily_model_calls,settings.daily_token_budget),('account',all_usage,settings.daily_user_model_calls,settings.daily_user_token_budget)]:
        tokens=sum(used_tokens(u) for u in usage)
        result[key]={'calls':len(usage),'call_limit':limit,'tokens':tokens,'token_limit':budget,'remaining_tokens':max(0,budget-tokens)}
    result['can_request']=not blocked and (not settings.ai_budget_enabled or all(result[k]['calls']<result[k]['call_limit'] and result[k]['remaining_tokens']>0 for k in ('course','account')))
    result['action']='模型服务余额不足，请联系平台管理员充值；暂停期间可查看已有答案、练习原题，勿反复重试。' if blocked else '应用内每日调用次数与 token 上限已临时取消，用量继续记录。' if not settings.ai_budget_enabled else '额度按北京时间每日零点恢复；已有资料和答案仍可使用。'
    return result


def check_admission(db,course,reserve=0,scope=None):
    """Reject a new noncached call for owned course when enabled budgets cannot cover reserve or provider scope is blocked; caller owns locks. Disabled budgets still return usage and enforce the balance circuit."""
    status=summary(db,course,scope)
    if status['provider_blocked']:
        raise ValueError(status['action'])
    if not status['budget_enabled']:
        return status
    for key in ('course','account'):
        item=status[key]
        if item['calls']>=item['call_limit'] or item['remaining_tokens']<=0 or reserve>item['remaining_tokens']:
            name='该课程' if key=='course' else '账号'
            detail=f'本次需预留约 {reserve} token，当前剩余 {item["remaining_tokens"]}。' if reserve else ''
            raise ValueError(name+'今日 AI 额度不足；'+detail+'北京时间每日零点恢复。请先使用已有答案与原题，勿反复重试。')
    return status
