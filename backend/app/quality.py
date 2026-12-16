"""Generation policy. Local answers require a literal input anchor and an independent proof."""
from contextvars import ContextVar
from time import perf_counter
from hashlib import sha256
import json
from sqlalchemy import select
from .config import settings
from .db import SessionLocal
from .models import Job
from .math_checks import expected,equivalent,verify
from .schemas import AnswerBundle
from .answer_allocation import normalize


STAGE = ContextVar('generation_stage',default=None)


def local_answer(state):
    from .shared_analysis import normalized
    q = state['question']
    if (state['kind']!='answer' or q.get('children') or q.get('materials') or q.get('figures')
            or state.get('difficulty')=='hard' or q['type'] not in ('choice','fill','true_false','calculation')):
        return None
    source = next((e for e in state['evidence'] if normalized(q['stem']) in normalized(e['text'])),None)
    if not source or not normalized(q['stem']) or len(q['stem'])>512:
        return None
    try:
        if q['type']=='true_false':
            valid = verify({**q,'reference_answer':'true'})
            if valid['method']!='exact_numeric_proposition':
                return None
            answer = 'true' if valid['status']=='verified' else 'false'
            steps = valid['steps']
        else:
            derived = expected(q)
            if not derived:
                return None
            value,method,steps = derived
            answer = str(value)
            if q['type']=='choice':
                matches = [key for key,t in q['options'].items() if equivalent(t,answer) is True]
                if len(matches)!=1:
                    return None
                answer = matches[0]
        if verify({**q,'reference_answer':answer})['status']!='verified':
            return None
        steps = [*steps,'因此答案为 '+answer+'。']
        result = AnswerBundle(full='\n'.join(steps),answer=answer,solution_steps=steps,concise=answer,
                              mnemonic='先识别条件，再逐步计算并核对结论。',structure=['读取条件','独立验算'],
                              evidence_ids=[source['id']])
        return normalize(result.model_dump(),q,'answer')
    except (SyntaxError,TypeError,ValueError,OverflowError):
        return None


def category(message):
    if any(x in message for x in ('依据不能定位','引用了不存在','证据不足','没有已确认')):
        return 'citation'
    if any(x in message for x in ('重复','换措辞','仅替换','仅改变','变式题沿用')):
        return 'duplicate'
    if '验算失败' in message or '选择题答案' in message:
        return 'math'
    if '生成质量' in message:
        return 'semantic'
    if any(x in message for x in ('额度','预算','余额','授权','租约','已取消')):
        return 'admission'
    if any(x in message for x in ('模型服务','HTTP','超时','限流')):
        return 'provider'
    if any(x in message for x in ('评分点','格式','小问','缺少','变式题型','偏离')):
        return 'schema'
    return 'other'


def model_for(purpose,data):
    if purpose.startswith(('review-','blind-solve')):
        return settings.review_model or settings.complex_model or settings.llm_model
    if purpose.startswith('generation-'):
        q=data.get('question',{})
        complex_task=(data.get('difficulty')=='hard' or q.get('children') or
                      q.get('type') in ('proof','essay') or data.get('kind')=='variant')
        return (settings.complex_model if complex_task else settings.simple_model) or settings.llm_model
    return settings.llm_model


def cost(usage,model):
    if usage.get('request_rejected'):
        return 0.
    if model not in settings.model_rates or not {'prompt_tokens','completion_tokens'}<=usage.keys():
        return None
    miss,hit,out = settings.model_rates[model]
    cached = usage.get('prompt_cache_hit_tokens',(usage.get('prompt_tokens_details') or {}).get('cached_tokens',0))
    return round(((usage['prompt_tokens']-cached)*miss+cached*hit+usage['completion_tokens']*out)/1e6,10)


def budget(db,course_id,phase,fallback):
    """Called under the gateway's course row lock. Failed attempts count across lease replay."""
    from .models import ModelCall
    scope = STAGE.get()
    if not scope or not scope['job']:
        return {}
    key = scope['job']
    job = db.scalar(select(Job).where(Job.id==key,Job.course_id==course_id,Job.state=='running',
                                      Job.lease_token==scope['lease']).with_for_update())
    if not job:
        raise ValueError('任务已取消或租约已变更')
    group = 'retry' if fallback or phase=='repair' else phase
    limit = {'generate':settings.generation_call_budget,'review':settings.review_call_budget,
             'retry':settings.retry_call_budget}[group]
    from sqlalchemy import func
    count = db.scalar(select(func.count()).select_from(ModelCall).where(
        ModelCall.course_id==course_id,ModelCall.usage['job'].as_string()==key,
        ModelCall.usage['budget'].as_string()==group))
    if count>=limit:
        raise ValueError('本次任务的'+group+'调用预算已用完，请人工核对')
    return {'job':key,'phase':phase,'budget':group}


def save_step(state,event,failure=None,draft=None):
    if not state.get('lease_token'):
        return
    with SessionLocal() as db:
        job = db.scalar(select(Job).where(Job.id==state['attempt_key'],Job.course_id==state['course_id'],
                        Job.state=='running',Job.lease_token==state['lease_token']).with_for_update())
        if not job:
            raise ValueError('任务已取消或租约已变更')
        result = {**job.result,'trace':[*job.result.get('trace',[]),event][-40:]}
        if failure:
            result['failures'] = [*result.get('failures',[]),failure][-6:]
            if draft:
                result['failed_drafts'] = [*result.get('failed_drafts',[]),draft][-3:]
        job.result=result
        db.commit()


def tracked(name,node):
    """Capture bounded validation failures only. Never replay authentication, provider or lease errors."""
    def wrapped(state):
        start = perf_counter()
        scope = {'job':state.get('attempt_key') if state.get('lease_token') else None,
                 'lease':state.get('lease_token'),'phase':name,'calls':[]}
        if name=='generate' and state.get('repairs'):
            scope['phase']='repair'
        token=STAGE.set(scope)
        error=None
        failure=None
        update={}
        try:
            update=node(state)
        except ValueError as exc:
            from pydantic import ValidationError
            reason = '结构化结果格式不符' if isinstance(exc,ValidationError) else str(exc)[:350]
            code=category(reason)
            failure={'stage':name,'code':code,'reason':reason}
            if code not in ('math','duplicate','citation','schema','semantic') or name not in ('validate','generate','review','math'):
                error=exc
            else:
                prior=state.get('draft') or scope.get('candidate') or {}
                fingerprint=sha256(json.dumps(prior,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
                repeat=bool(prior) and fingerprint in state.get('rejected',[])
                repairable=(code in ('math','schema') or reason.startswith('生成结果引用')
                            or (code=='duplicate' and '完全重复' not in reason))
                retry=(repairable and not repeat and not state.get('local') and
                       state.get('repairs',0)<min(settings.repair_attempts,settings.retry_call_budget))
                update={'failure':failure,'decision':'repair' if retry else 'manual',
                        'rejected':[*state.get('rejected',[]),fingerprint]}
        finally:
            STAGE.reset(token)
        event={'stage':scope['phase'],'ms':round((perf_counter()-start)*1000,2),'calls':scope['calls'],
               'status':failure['code'] if failure else 'passed'}
        save_step(state,event,failure,state.get('draft') or scope.get('candidate'))
        if error:
            raise error
        return {**update,'trace':[*state.get('trace',[]),event]}
    return wrapped
