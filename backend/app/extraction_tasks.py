"""Bounded extraction turns with revision-fenced PostgreSQL checkpoints and conservative merging."""
import re
from .config import settings
from .db import SessionLocal
from .models import Document,now
from .providers import ModelOutputError
from .paper_structure import section_headings
from .schemas import Extraction
from .workflows import extract,check_extraction


def segments(pages,limit=None):
    """Split pages into bounded original-page fragments with boundary overlap; return ordered work units without losing text."""
    limit=limit or settings.extract_chunk_chars
    text=''
    locations=[]
    prior_sections={}
    for page in pages:
        layout={k:v for k,v in page.get('layout',{}).items() if k not in ('date_regions','exam_date')}
        variant=layout.get('variant','')
        layout['section']=prior_sections.get(variant,'')
        page={**page,'layout':layout}
        headings=section_headings(page['text'])
        if headings:
            prior_sections[variant]=headings[-1][1]
        begin=len(text)
        text+=page['text']+'\n'
        locations.append((begin,begin+len(page['text']),page))
    boundaries=[m.start() for m in re.finditer(r'(?m)^[ \t]*(?:[0-9０-９]{1,3}[.．、)）]|[一二三四五六七八九十]+[、．])',text)]
    output=[]
    start=0
    while start<len(text):
        end=min(start+limit,len(text))
        if end<len(text):
            candidates=[b for b in boundaries if start+limit//2<=b<=end]
            if candidates:
                end=candidates[-1]
            else:
                newline=text.rfind('\n',start+limit//2,end)
                if newline>start:
                    end=newline+1
        fragments=[]
        for begin,stop,page in locations:
            left,right=max(start,begin),min(end,stop)
            if right>left:
                headings=section_headings(page['text'][:left-begin])
                layout={**page.get('layout',{})}
                if headings:
                    layout['section']=headings[-1][1]
                fragments.append({**page,'layout':layout,'text':page['text'][left-begin:right-begin]})
        if fragments:
            output.append({'pages':fragments,'output':None,'failures':0,'depth':0})
        if end==len(text):
            break
        # Complete question boundaries need no overlap; arbitrary boundaries retain context.
        start=end if end in boundaries else max(start+1,end-300)
    if not output:
        raise ValueError('资料没有可提取文字，请先检查解析预览')
    if len(output)>settings.extract_max_segments:
        raise ValueError('资料超过单文件处理片段上限，请拆分文件；解析原文已保留')
    return output


def merge_outputs(outputs,pages):
    """Merge segment outputs against full pages; deduplicate exact source/stem matches and retain uncertain candidates for human correction."""
    questions,signals,warnings,unresolved,fragments=[],[],[],[],[]
    seen=set()
    signal_seen=set()
    years={x['year'] for x in outputs if x.get('year') is not None}
    for output in outputs:
        for question in output.get('questions',[]):
            from .paper_structure import restore_identity
            from .schemas import ExtractionDraft
            question=restore_identity(ExtractionDraft(questions=[question]),pages).questions[0].model_dump()
            from .study_automation import question_number,paper_identity
            number=question_number(question)
            key=(question['source']['page'],paper_identity(question.get('paper_label','')),number,question['type']) if number else (
                question['source']['page'],question['source']['quote'],re.sub(r'\s+','',question['stem']),question['type'])
            if key not in seen:
                questions.append(question)
                seen.add(key)
            else:
                from .variant_policy import question_hash
                existing=next((q for q in questions if q['source']['page']==question['source']['page'] and question_number(q)==number and paper_identity(q.get('paper_label',''))==paper_identity(question.get('paper_label',''))),None)
                if existing and question_hash(existing)!=question_hash(question):
                    questions.remove(existing)
                    for candidate in (existing,question):
                        unresolved.append({'page':candidate['source']['page'],'stem':candidate['stem'],'reason':'重叠片段的同题结构冲突，请合并材料与小问后确认','candidate':candidate})
                    warnings.append('重叠片段同题内容不一致，候选均已保留待核对，未任意丢弃小问。')
                elif existing is None:
                    unresolved.append({'page':question['source']['page'],'stem':question['stem'],'reason':'同题已存在结构冲突，请人工合并','candidate':question})
                else:
                    warnings.append('已合并重叠片段中的相同题目；请核对跨页题的小问是否完整。')
        for signal in output.get('signals',[]):
            key=(signal['knowledge'],signal['level'],signal['source']['page'],signal['source']['quote'])
            if key not in signal_seen:
                signals.append(signal)
                signal_seen.add(key)
        warnings.extend(output.get('warnings',[]))
        for issue in output.get('unresolved',[]):
            if issue not in unresolved:
                unresolved.append(issue)
        for fragment in output.get('answer_fragments',[]):
            if fragment not in fragments:
                fragments.append(fragment)
    if len(years)>1:
        warnings.append('文件含多个年份，请逐题核对年份；不将整份文件归入单一年份。')
    warnings.append('资料按片段提取；请人工核对跨页题、题目完整性与同卷归属后确认。')
    if max(len(questions),len(signals),len(unresolved),len(fragments))>200:
        raise ValueError('合并结果超过单文件 200 条题目/重点/待补全候选上限，请拆分资料；已完成片段保留')
    from .study_automation import question_number,paper_identity
    valid={(q['source']['page'],paper_identity(q.get('paper_label','')),question_number(q),q['type']) for q in questions if question_number(q)}
    pending=[]
    pending_seen=set()
    for issue in unresolved:
        q=issue['candidate']
        key=(q['source']['page'],paper_identity(q.get('paper_label','')),question_number(q),q['type'])
        if not question_number(q):
            key+=(''.join(q['stem'].split()),)
        if '结构冲突' in issue['reason'] or '同题已存在' in issue['reason']:
            pending.append(issue)
            continue
        if (question_number(q) and key in valid) or key in pending_seen:
            continue
        pending.append(issue)
        pending_seen.add(key)
    unresolved=pending
    result=Extraction(year=next(iter(years)) if len(years)==1 else None,
        total_score=outputs[0].get('total_score') if len(outputs)==1 else None,
        questions=questions,signals=signals,unresolved=unresolved,answer_fragments=fragments,
        extractor_version='extract-v7' if all(o.get('extractor_version')=='extract-v7' for o in outputs) else
            'extract-v6' if all(o.get('extractor_version')=='extract-v6' for o in outputs) else
            'extract-v5' if all(o.get('extractor_version')=='extract-v5' for o in outputs) else '',
        warnings=list(dict.fromkeys(warnings))[:30])
    from .paper_structure import bind_inline_answers,extract_numbered_answers,missing_printed_questions
    result=bind_inline_answers(result,pages)
    result=extract_numbered_answers(result,pages)
    known_issues={(u.page,u.candidate.number,u.candidate.paper_label) for u in result.unresolved}
    for issue in missing_printed_questions(result,pages):
        if (issue.page,issue.candidate.number,issue.candidate.paper_label) not in known_issues:
            result.unresolved.append(issue)
    check_extraction(result,pages)
    return result.model_dump()


def extraction_turn(job_id,token,doc,course_id):
    """Execute at most one model call for job_id/token/doc/course_id; persist partial work, yield queue, or return completed extraction. Reject stale revisions."""
    from .jobs import guarded
    with SessionLocal() as db:
        job,course=guarded(db,job_id,token)
        current=db.get(Document,doc.id)
        from .page_routing import text_fingerprint
        if text_fingerprint(current.pages)!=text_fingerprint(doc.pages):
            raise ValueError('页文本已变化，请重新提取')
        fragments_only=bool(job.input.get('fragments_only'))
        if current.revision!=doc.revision or (current.confirmed and not fragments_only) or current.state=='deleted':
            raise ValueError('资料已修改或确认，旧提取任务不能覆盖')
        checkpoint=job.result.get('extraction')
        fingerprint=text_fingerprint(doc.pages)
        if not checkpoint or checkpoint.get('version')!=4 or checkpoint.get('input_fingerprint')!=fingerprint:
            checkpoint={'version':4,'input_fingerprint':fingerprint,'segments':segments(doc.pages)}
            if job.input.get('repair_only'):
                checkpoint={'version':4,'input_fingerprint':fingerprint,'segments':[], 'repair':repair_plan(doc.extraction)}
        if checkpoint.get('repair'):
            db.commit()
            return run_repair_turn(job_id,token,doc,course_id,checkpoint)
        units=checkpoint['segments']
        index=next((i for i,unit in enumerate(units) if unit['output'] is None),None)
        job.result={**job.result,'extraction':checkpoint,'progress':{'completed':sum(u['output'] is not None for u in units),'total':len(units),'stage':'extract'}}
        db.commit()
    if index is None:
        return finish_or_repair(job_id,token,doc,checkpoint,merge_outputs([u['output'] for u in units],doc.pages))
    unit=units[index]
    failure=None
    try:
        unit['output']=extract(course_id,{'kind':doc.kind,'year':doc.year,'pages':unit['pages'],'fragments_only':fragments_only})
    except ModelOutputError as exc:
        unit['failures']+=1
        failure=exc
        if unit['depth']<2 and sum(len(p['text']) for p in unit['pages'])>1200:
            smaller=segments(unit['pages'],max(700,max(len(p['text']) for p in unit['pages'])//2))
            if len(units)-1+len(smaller)<=settings.extract_max_segments:
                for child in smaller:
                    child['depth']=unit['depth']+1
                units[index:index+1]=smaller
            else:
                unit['failures']=2
    with SessionLocal() as db:
        job,course=guarded(db,job_id,token)
        current=db.get(Document,doc.id)
        if current.revision!=doc.revision or (current.confirmed and not fragments_only) or current.state=='deleted':
            raise ValueError('资料已修改或确认，旧提取任务不能覆盖')
        completed=sum(u['output'] is not None for u in units)
        if text_fingerprint(current.pages)!=fingerprint:
            raise ValueError('页文本已变化，旧提取结果已丢弃')
        job.result={**job.result,'extraction':checkpoint,'progress':{'completed':completed,'total':len(units),'stage':'extract'}}
        if failure and unit['failures']>=2:
            job.state='failed'
            job.error=str(failure)+'；已完成片段保留，点击重试可继续'
        elif completed<len(units):
            job.state='queued'
            job.stage='extract_segments'
            job.error=''
            job.attempts=0
            job.lease_until=now()
        db.commit()
    if failure or completed<len(units):
        return None
    return finish_or_repair(job_id,token,doc,checkpoint,merge_outputs([u['output'] for u in units],doc.pages))


def repair_plan(output):
    """Return a bounded repair plan for output's unresolved candidates, retaining the full original extraction as fallback."""
    count=len(output.get('unresolved',[]))
    return {'base':output,'groups':[list(range(start,min(start+3,count))) for start in range(0,
        min(count,min(settings.extract_repair_max_groups,2)*3),3)],'next':0,'accepted':{},'attempted':0}


def finish_or_repair(job_id,token,doc,checkpoint,output):
    """Return final output or durably queue optional adjacent-page recovery for current job_id/token/doc/checkpoint."""
    from .jobs import guarded
    from .recovery_policy import finalize
    output=finalize(output,doc.pages,discard=False)
    if not output.get('unresolved') or not settings.extract_repair_max_groups:
        return finalize(output,doc.pages)
    checkpoint['repair']=repair_plan(output)
    with SessionLocal() as db:
        job,course=guarded(db,job_id,token)
        current=db.get(Document,doc.id)
        if current.revision!=doc.revision or current.confirmed or current.state=='deleted':
            raise ValueError('资料已修改，不能发布补全计划')
        job.result={'extraction':checkpoint,'progress':{'completed':0,'total':len(checkpoint['repair']['groups']),'stage':'repair'}}
        job.state='queued'
        job.stage='repair_candidates'
        job.attempts=0
        job.lease_until=now()
        db.commit()
    return None


def run_repair_turn(job_id,token,doc,course_id,checkpoint):
    """Execute one optional repair group for owned course_id/doc and fenced job_id/token; preserve unresolved candidates on errors and return final output only when done."""
    from .jobs import guarded
    from .question_repair import repair
    plan=checkpoint['repair']
    base=plan['base']
    if plan['next']<len(plan['groups']):
        indices=plan['groups'][plan['next']]
        try:
            proposals=repair(course_id,doc.pages,[base['unresolved'][i] for i in indices])
            for proposal in proposals:
                plan['accepted'][str(indices[proposal['candidate_index']])]={
                    'question':proposal['question'],'support_pages':proposal.get('support_pages',[])}
            plan['next']+=1
        except ValueError as exc:
            base['warnings']=[*base.get('warnings',[])[:29],'自动补全未完成，候选保留供人工核对：'+str(exc)[:160]]
            plan['next']=len(plan['groups'])
        plan['attempted']+=1
    done=plan['next']>=len(plan['groups'])
    with SessionLocal() as db:
        job,course=guarded(db,job_id,token)
        current=db.get(Document,doc.id)
        if current.revision!=doc.revision or current.confirmed or current.state=='deleted':
            raise ValueError('资料已修改，旧自动补全不能发布')
        job.result={'extraction':checkpoint,'progress':{'completed':plan['attempted'],'total':len(plan['groups']),'stage':'repair'}}
        if not done:
            job.state='queued'
            job.stage='repair_candidates'
            job.attempts=0
            job.lease_until=now()
        db.commit()
    if not done:
        return None
    pending=[]
    original_count=len(base.get('unresolved',[]))
    for index,issue in enumerate(base.get('unresolved',[])):
        accepted=plan['accepted'].get(str(index))
        if accepted is None or len(base['questions'])>=200:
            pending.append(issue)
            continue
        question=accepted['question']
        if question not in base['questions']:
            base['questions'].append(question)
        base['repairs']=base.get('repairs',[])[-199:]
        base['repairs'].append({'document_id':doc.id,'revision':doc.revision,
            'before':issue['stem'][:120],'source':question['source'],'support_pages':accepted['support_pages'],
            'method':'adjacent_original_pages'})
    base['unresolved']=pending
    base['repair_summary']={'attempted':plan['attempted'],'accepted':original_count-len(pending),
        'remaining':len(pending),'status':'needs_review' if pending else 'recovered_pending_confirmation'}
    merged=merge_outputs([base],doc.pages)
    merged.update(repairs=base.get('repairs',[]),repair_summary=base.get('repair_summary',{}))
    from .recovery_policy import finalize
    return finalize(merged,doc.pages)
