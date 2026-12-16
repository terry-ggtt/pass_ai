"""Owner-only draft decisions and transparent per-attempt quality counters, using existing JSON persistence."""
from collections import defaultdict
from fastapi import APIRouter,HTTPException
from sqlalchemy import select
from .sharing_api import DB,USER
from .auth import course_owned,scoped
from .models import Question,Job,Document
from .math_checks import verify

router=APIRouter(prefix='/api/v1/courses/{course_id}',tags=['variant-quality'])


def edited_quality(db,row,content,confirm):
    """Preserve server source/spec for row while independently checking edited content; return metadata, reject failed math on confirm, never trust client verification badges."""
    if confirm and (not content.get('reference_answer') or not content.get('rubric')):raise HTTPException(422,'请填写针对本题的参考答案和评分点后再确认')
    from .assessment import validate_variant,nodes
    structural_issue=''
    try:validate_variant(content)
    except ValueError as exc:
        structural_issue=str(exc)
        if confirm:raise HTTPException(422,structural_issue) from exc
    validation=verify(content)
    if structural_issue:validation={**validation,'status':'failed','reason':structural_issue}
    if confirm and validation['status']=='failed':raise HTTPException(422,'答案独立验算失败：'+validation['reason'])
    ids=(row.content.get('generation_spec') or {}).get('source_document_ids',[])
    if ids:
        from .workflows import check_extraction
        from .schemas import Extraction,AnswerFragment,Evidence
        pages=[page for doc in db.scalars(select(Document).where(Document.course_id==row.course_id,Document.id.in_(ids),Document.state!='deleted')) for page in doc.pages]
        if row.content.get('_shared_grants'):
            from .shared_kb import shared_evidence
            from .models import Course
            pages.extend({'page':item['page'],'text':item['text']} for item in shared_evidence(db,db.get(Course,row.course_id).owner_id,row.content['_shared_grants']))
        for node in nodes(content):
            for field in ('source','answer_source'):
                source=node.get(field)
                valid=False
                if source:
                    checked=Evidence.model_validate(source)
                    for page in pages:
                        if page['page']!=checked.page:continue
                        try:
                            check_extraction(Extraction(answer_fragments=[AnswerFragment(text=checked.quote,source=checked)]),[page])
                            valid=True;break
                        except ValueError:pass
                if not valid:
                    if confirm:raise HTTPException(422,'变式题依据不能定位到资料；请先检查来源')
                    validation={**validation,'status':'review_required','reason':'来源无法定位，暂不可确认'}
            for ref in [*node.get('sources',[]),*[r for m in node.get('materials',[]) for r in m.get('sources',[])]]:
                if not any(ref['page']==p['page'] and ref['quote'] in p['text'] for p in pages):
                    if confirm:raise HTTPException(422,'共享材料来源无法定位')
                    validation={**validation,'status':'review_required','reason':'共享材料来源无法定位'}
    return {'generation_spec':row.content.get('generation_spec'), 'validation':validation,'_shared_grants':row.content.get('_shared_grants',[]),
        'lifecycle':{'state':validation['status'] if validation['status']=='verified' else 'review_required',
            'decision':'confirmed' if confirm else 'draft','discarded':False,'human_confirmed':confirm}}


@router.post('/questions/{question_id}/discard')
def discard(course_id:str,question_id:str,db:DB,user:USER):
    """Soft-discard owned generated question_id under course lock; retain evidence/exams, remove from active selection, and record one human decision."""
    course=course_owned(db,course_id,user,True);row=scoped(db,Question,question_id,course_id)
    if row.origin!='generated':raise HTTPException(409,'只能丢弃生成题，历史题请管理原资料')
    row.content={**row.content,'lifecycle':{**row.content.get('lifecycle',{}),'discarded':True,'state':'review_required','decision':'discarded'}}
    row.confirmed=False;course.version+=1;db.commit()
    return {'discarded':True,'question_id':row.id}


@router.get('/generation-metrics')
def metrics(course_id:str,db:DB,user:USER):
    """Aggregate persisted terminal variant attempts by owned course/type/mode; use explicit denominator counts, mark unobserved quality rates None, never trigger models."""
    course_owned(db,course_id,user);groups=defaultdict(lambda:defaultdict(int))
    from collections import Counter
    from math import ceil
    outcomes,failures,stages=Counter(),Counter(),defaultdict(list)
    calls=[]
    traced_successes=0
    for job in db.scalars(select(Job).where(Job.course_id==course_id,Job.kind=='generate',Job.state.in_(['succeeded','failed','retried']))):
        outcomes[job.state]+=1
        if job.state=='succeeded' and job.result.get('trace'):
            traced_successes+=1
        if job.state!='succeeded':
            failures[job.result.get('failure_category','unclassified')]+=1
        for step in job.result.get('trace',[]):
            stages[step['stage']].append(step)
            calls.extend(step['calls'])
        if job.input.get('kind')!='variant':continue
        key=(job.input.get('type','unknown'),job.input.get('variation_mode','legacy_structure'))
        item=groups[key];item['attempts']+=1;item['succeeded']+=job.state=='succeeded'
        validation=job.result.get('variant_draft',{}).get('validation',{})
        item['answer_checked']+=validation.get('status') in ('verified','failed')
        item['answer_failed']+=validation.get('status')=='failed'
        review=job.result.get('quality_review',job.result.get('report',{}).get('review',{}))
        item['duplicate_rejected']+=job.error.startswith(('变式题与','变式题仅','与原题过度重复','这道变式与')) or review.get('novelty_match') is False
        if validation.get('difficulty_fit') is False:item['difficulty_reviewed']+=1
        elif 'difficulty_match' in review:item['difficulty_reviewed']+=1;item['difficulty_matched']+=bool(review['difficulty_match'])
    for row in db.scalars(select(Question).where(Question.course_id==course_id,Question.origin=='generated')):
        spec=row.content.get('generation_spec') or {};key=(row.content.get('type','unknown'),spec.get('variation_mode','legacy_structure'))
        decision=row.content.get('lifecycle',{}).get('decision')
        if decision in ('confirmed','discarded'):groups[key]['human_decisions']+=1;groups[key]['human_rejected']+=decision=='discarded'
    result=[]
    for (kind,mode),counts in sorted(groups.items()):
        item=dict(counts)
        for label,numerator,denominator in [('success_rate','succeeded','attempts'),('near_duplicate_rejection_rate','duplicate_rejected','attempts'),
            ('difficulty_fit_rate','difficulty_matched','difficulty_reviewed'),('answer_verification_failure_rate','answer_failed','answer_checked'),('human_rejection_rate','human_rejected','human_decisions')]:
            item[label]=counts[numerator]/counts[denominator] if counts[denominator] else None
        result.append({'question_type':kind,'variation_mode':mode,**item})
    def total(events,key):
        return sum(c[key] for c in events) if all(c.get(key) is not None for c in events) else None
    performance={}
    for stage,events in stages.items():
        times=sorted(e['ms'] for e in events)
        requests=[c for e in events for c in e['calls']]
        performance[stage]={'n':len(events),'p50_ms':times[ceil(len(events)*.5)-1],
            'p95_ms':times[ceil(len(events)*.95)-1],'tokens':total(requests,'tokens'),
            'estimated_cost':total(requests,'cost'),'cache_hits':sum(c['cached'] for c in requests)}
    count=outcomes.total()
    cost=total(calls,'cost')
    return {'outcomes':outcomes,'failure_reasons':failures,'stages':performance,
        'failure_rate':(count-outcomes['succeeded'])/count if count else None,
        'traced_successes':traced_successes,
        'estimated_cost_per_success':cost/traced_successes if cost is not None and traced_successes else None,
        'course_id':course_id,'groups':result,'notice':'成功表示产出待核对或已验算题，不等于答案均正确。难度符合率统计本地简单任务拒绝或模型审核，未审核不计；答案失败率只统计支持独立验算的尝试。人工率按题目最后一次决定。'}
