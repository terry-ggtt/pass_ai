"""Private automatic preparation: source-checked publication, one-to-one provided answers and bounded solution jobs."""
from difflib import SequenceMatcher
from hashlib import sha256
import json
import re
import unicodedata
from collections import Counter
from sqlalchemy import select,func
from .config import settings
from .models import User,Course,Document,Question,Job,ModelCall,now
from .schemas import Extraction,ExamQuestion
from .workflows import check_extraction


def enabled(db,course):
    """Return whether course's current owner and platform authorize automatic external study processing in db."""
    owner=db.get(User,course.owner_id)
    return bool(settings.auto_study_processing and settings.ai_consent and settings.api_key and owner and owner.preferences.get('ai_consent'))


def automatic_source(doc):
    """Return whether live doc carries a current source-checked automatic publication stamp, including partially recovered papers."""
    stamp=doc.extraction.get('verification',{})
    return doc.state!='deleted' and stamp.get('mode')=='automatic' and stamp.get('revision')==doc.revision


def source_live(db,course_id,link):
    """Authorize private link's current source revision within course_id; return document or None without reading other courses."""
    doc=db.get(Document,link.get('document_id',''))
    if not doc or doc.course_id!=course_id or doc.state=='deleted' or doc.revision!=link.get('revision'):
        return None
    return doc if doc.confirmed or automatic_source(doc) else None


def leaf_entries(question,path=()):
    """Return (path, contextualized leaf) pairs from question, inheriting parent text/year without duplicating parent statistics."""
    if not question.get('children'):
        return [(list(path),question)]
    result=[]
    for index,child in enumerate(question['children']):
        merged={**child,'materials':[*question.get('materials',[]),*child.get('materials',[])],'stem':question['stem']+'\n'+child['stem'],'year':child.get('year') or question.get('year')}
        result.extend(leaf_entries(merged,(*path,index)))
    return result


def leaf_key(question):
    """Return a stable key for a contextualized leaf's source/stem/number, used by matching and frozen exam assembly."""
    return sha256(json.dumps([question['stem'],question['source'],question.get('number','')],sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def linked_for_leaf(db,course_id,content,leaf):
    """Return content's currently authorized provided-answer link for leaf in course_id, or None after deletion/revision changes."""
    key=leaf_key(leaf)
    for match in content.get('answer_matches',[]):
        if match.get('leaf_key')==key and source_live(db,course_id,match['reference']):
            return match['reference']
    link=content.get('linked_reference') if not content.get('children') else None
    return link if link and source_live(db,course_id,link) else None


def adopt(db,course,doc):
    """Publish source-checked questions from owned doc without human confirmation; preserve manual approvals and unresolved candidates, queue real indexing once."""
    from .content import publish
    from .jobs import enqueue
    if doc.state=='deleted' or not doc.pages or not doc.extraction:
        return False
    active=db.scalar(select(Job.id).where(Job.course_id==course.id,Job.resource_id==doc.id,Job.kind.in_(['parse','extract','vision']),
        Job.state.in_(['queued','running']),Job.input['revision'].as_integer()==doc.revision))
    if active:
        return False
    if doc.confirmed or automatic_source(doc):
        return False
    parsed=Extraction.model_validate(doc.extraction)
    check_extraction(parsed,doc.pages)
    for root in parsed.questions:
        stack=[root]
        while stack:
            question=stack.pop()
            stack.extend(question.children)
            if question.reference_answer and question.answer_source:
                page=next((p for p in doc.pages if p['page']==question.answer_source.page),None)
                support='\n'.join(span.quote for span in question.answer_sources) if question.answer_sources else (page['text'] if page else '')
                if not page or compact(question.reference_answer) not in compact(support):
                    question.reference_answer=''
                    question.answer_source=None
                    question.answer_sources=[]
                    question.rubric=[]
    if not (parsed.questions or parsed.answer_fragments or parsed.signals):
        return False
    parsed.verification={'mode':'automatic','revision':doc.revision,'human_confirmed':False,
        'checks':['schema','original_page_quote','known_score_totals'],'checked_at':now().isoformat()}
    doc.extraction=parsed.model_dump()
    doc.confirmed=not bool(parsed.unresolved)
    publish(db,doc,doc.extraction,True)
    pending=db.scalar(select(Job.id).where(Job.course_id==course.id,Job.resource_id==doc.id,Job.kind=='index',
        Job.state.in_(['queued','running']),Job.input['revision'].as_integer()==doc.revision))
    if not pending and doc.state!='ready':
        doc.state='indexing'
        enqueue(db,course.id,'index',doc.id,{'revision':doc.revision})
    course.version+=1
    return True


def schedule(db,course,retry_failed=False):
    """Stage or reuse one private course reconciliation job in caller's transaction; optional retry_failed is an explicit user request."""
    from .jobs import enqueue
    if not enabled(db,course) or course.deleted:
        return None
    active=db.scalar(select(Job).where(Job.course_id==course.id,Job.kind=='study_sync',Job.state.in_(['queued','running'])))
    if active:
        if retry_failed:
            active.input={**active.input,'retry_failed':True}
        return active
    return enqueue(db,course.id,'study_sync',course.id,{'retry_failed':retry_failed})


def compact(value):
    """Normalize value's Unicode/spacing for identity checks, not for inferring missing question content."""
    return re.sub(r'\s+','',unicodedata.normalize('NFKC',value)).casefold()


def question_number(item,doc=None):
    """Read item's explicit hierarchical number or anchored printed label; optionally inspect its exact source location in doc, never infer from ordinal."""
    value=item.get('number') or item.get('question_number') or item.get('label','')
    if not value:
        for text in (item.get('stem',''),item.get('source',{}).get('quote','')):
            match=re.match(r'^\s*((?:[一二三四五六七八九十]+[、.．])?\d{1,3}(?:[.．]\d{1,2})*)[、.．)）\s]',text)
            if match:
                value=match[1]
                break
    if not value and doc:
        source=item.get('source',{})
        page=next((p for p in doc.pages if p['page']==source.get('page')),None)
        if page:
            position=page['text'].find(source.get('quote',''))
            before=page['text'][max(0,position-100):position] if position>=0 else ''
            match=re.search(r'(?:^|\n)\s*((?:[一二三四五六七八九十]+[、.．])?\d{1,3})[、.．)）]\s*[^\n]{0,70}$',before)
            if match:
                value=match[1]
    value=re.sub(r'^第(\d+)题$',r'\1',value.strip())
    value=re.sub(r'^第?([一二三四五六七八九十]+)(?:大题|部分|题)?[、.．:\s]*(?=\d)',r'\1.',value)
    return re.sub(r'[、.．()（）\s]+','.',compact(value)).strip('.')


def paper_family(doc):
    """Return normalized filename identity after removing answer/scan/copy markers; this does not establish exam year."""
    value=re.sub(r'\.[^.]+$','',doc.filename)
    value=re.sub(r'[（(]\d+[）)]$','',value)
    value=re.sub(r'参考答案|标准答案|试卷|试题|解答|答案|解析|扫描|副本|复印件|及|与|和|附','',value)
    return re.sub(r'[^\w\u4e00-\u9fff]','',compact(value))


def answer_value(fragment,question):
    """Return a provided fragment's direct answer compatible with question type, or empty for unverifiable choice labels."""
    value=(fragment.get('answer') or fragment['text']).strip()
    if question['type']=='choice':
        match=re.match(r'^(?:参考)?(?:答案|选项)?(?:为|是)?[：:]?\s*([A-Z])(?:[.、。:\s]|$)',value.upper())
        return match[1] if match and match[1] in question['options'] else ''
    return value


def paper_identity(value):
    """Normalize an extracted paper label; discard question-section headings and answer suffixes without discarding explicit A/B paper identity."""
    value=unicodedata.normalize('NFKC',value).strip()
    if re.match(r'^(?:第[一二三四五六七八九十\d]+(?:大题|题|部分)|[一二三四五六七八九十]+[、.])',value):
        return ''
    return compact(re.sub(r'(?:参考答案|标准答案|试题解答|答案|解答|解析)$','',value))


def compatible(question,source,fragment,answer_doc,paper_count):
    """Check explicit question/paper identity and bounded single-paper fallback; return match method or None rather than resolving ambiguous material by order."""
    if source.year and answer_doc.year and source.year!=answer_doc.year:
        return None
    if question.get('year') and fragment.get('year') and question['year']!=fragment['year']:
        return None
    if source.teacher and answer_doc.teacher and source.teacher!=answer_doc.teacher:
        return None
    if source.syllabus_version and answer_doc.syllabus_version and source.syllabus_version!=answer_doc.syllabus_version:
        return None
    label=paper_identity(question.get('paper_label',''))
    other=paper_identity(fragment.get('paper_label',''))
    if label and other and label!=other:
        left_code=re.search(r'([ABCD])卷',label,re.I)
        right_code=re.search(r'([ABCD])卷',other,re.I)
        short_variant=min(len(compact(label)),len(compact(other)))<=3
        if not (short_variant and left_code and right_code and left_code[1].upper()==right_code[1].upper()):
            return None
    stem=fragment.get('question_stem','')
    if len(compact(stem))>=12 and compact(stem)==compact(question['stem']):
        return 'exact_question_stem'
    number=question_number(question,source)
    other_number=question_number(fragment)
    if not number or not other_number:
        return None
    if number!=other_number and (number.split('.')[-1]!=other_number.split('.')[-1] or ('.' in number and '.' in other_number)):
        return None
    if source.id==answer_doc.id:
        return 'same_document_number'
    if source.paper_key and answer_doc.paper_key:
        return 'explicit_paper_key' if source.paper_key==answer_doc.paper_key else None
    source_years=set(re.findall(r'(?:19|20)\d{2}',source.filename))
    answer_years=set(re.findall(r'(?:19|20)\d{2}',answer_doc.filename))
    if source_years and answer_years and not source_years.intersection(answer_years):
        return None
    left_variant=re.search(r'([ABCD])(?:卷|试卷|试题|答案|解答|$)',source.filename,re.I)
    right_variant=re.search(r'([ABCD])(?:卷|试卷|试题|答案|解答|$)',answer_doc.filename,re.I)
    if left_variant and right_variant and left_variant[1].upper()!=right_variant[1].upper():
        return None
    left,right=paper_family(source),paper_family(answer_doc)
    if left and right and (left==right or (min(len(left),len(right))>=6 and SequenceMatcher(None,left,right).ratio()>=.86)):
        return 'filename_and_number'
    return 'single_paper_unique_number' if paper_count==1 else None


def reconcile(db,course,retry_failed=False):
    """Adopt valid owned materials, bind provided answers one-to-one, and enqueue bounded missing-answer generation; return safe counts without any LLM call here."""
    from .jobs import enqueue
    if not enabled(db,course):
        return {'status':'authorization_required'}
    docs=list(db.scalars(select(Document).where(Document.course_id==course.id,Document.state!='deleted')))
    for doc in docs:
        if doc.extraction.get('unresolved') or (doc.kind=='paper' and not doc.extraction.get('questions')):
            from .vision_recovery import queue as queue_vision
            try:
                queue_vision(db,course,doc)
            except ValueError:
                pass
        try:
            adopt(db,course,doc)
        except ValueError:
            continue
        if doc.extraction.get('unresolved') and not doc.confirmed:
            active=db.scalar(select(Job.id).where(Job.course_id==course.id,Job.resource_id==doc.id,
                Job.kind.in_(['extract','vision']),Job.state.in_(['queued','running']),Job.input['revision'].as_integer()==doc.revision))
            attempted=db.scalar(select(Job.id).where(Job.course_id==course.id,Job.resource_id==doc.id,Job.kind=='extract',
                Job.input['repair_only'].as_boolean().is_(True),Job.input['automatic'].as_boolean().is_(True),
                Job.input['revision'].as_integer()==doc.revision))
            if not active and (not attempted or retry_failed):
                enqueue(db,course.id,'extract',doc.id,{'revision':doc.revision,'repair_only':True,'automatic':True})
    # Upgrade answer-only legacy uploads without replacing human-corrected questions or approvals.
    for doc in docs:
        scan=doc.extraction.get('answer_fragment_scan',{})
        inline=any(leaf.get('reference_answer') for root in doc.extraction.get('questions',[]) for path,leaf in leaf_entries(root))
        if not doc.pages or doc.extraction.get('answer_fragments') or inline or scan.get('revision')==doc.revision:
            continue
        if doc.kind!='reference_answer' and not re.search(r'答案|解答|answer',doc.filename,re.I):
            continue
        active=db.scalar(select(Job.id).where(Job.course_id==course.id,Job.resource_id==doc.id,
            Job.kind.in_(['parse','extract','vision']),Job.state.in_(['queued','running']),Job.input['revision'].as_integer()==doc.revision))
        previous=db.scalar(select(Job).where(Job.course_id==course.id,Job.resource_id==doc.id,Job.kind=='extract',
            Job.input['fragments_only'].as_boolean().is_(True),Job.input['revision'].as_integer()==doc.revision)
            .order_by(Job.created_at.desc()))
        if active or (previous and not retry_failed):
            continue
        pending=db.scalar(select(func.count()).select_from(Job).join(Course,Course.id==Job.course_id).where(
            Course.owner_id==course.owner_id,Job.state.in_(['queued','running'])))
        if pending>=settings.max_pending_jobs_per_user:
            break
        enqueue(db,course.id,'extract',doc.id,{'revision':doc.revision,'fragments_only':True})
    db.flush()
    live={d.id:d for d in docs}
    questions=list(db.scalars(select(Question).where(Question.course_id==course.id,Question.confirmed.is_(True),
        Question.document_id.in_(live)).order_by(Question.created_at,Question.id)))
    papers={d.sha256 for d in docs if d.kind=='paper' and d.extraction.get('questions')}
    fragments=[]
    seen=set()
    for doc in docs:
        if not (doc.confirmed or automatic_source(doc)):
            continue
        entries=list(enumerate(doc.extraction.get('answer_fragments',[])))
        for root_index,root in enumerate(doc.extraction.get('questions',[])):
            for path,leaf in leaf_entries(root):
                if leaf.get('reference_answer') and leaf.get('answer_source'):
                    entries.append((f'inline:{root_index}:{path}',{'text':leaf['reference_answer'],'answer':leaf['reference_answer'],
                        'question_number':question_number(leaf,doc),'paper_label':leaf.get('paper_label',''),
                        'question_stem':leaf['stem'],'source':leaf['answer_source'],'year':leaf.get('year')}))
        for index,fragment in entries:
            page=next((p for p in doc.pages if p['page']==fragment['source']['page']),None)
            if not page or compact(fragment['text']) not in compact(page['text']):
                continue
            if fragment.get('answer') and compact(fragment['answer']) not in compact(fragment['text']):
                continue
            key=(doc.sha256,index,compact(fragment['text']))
            if key not in seen:
                fragments.append((doc,index,fragment,key))
                seen.add(key)
    claimed=set()
    numbers=Counter((row.document_id,paper_identity(leaf.get('paper_label','')),question_number(leaf,live[row.document_id]))
        for row in questions for path,leaf in leaf_entries(row.content))
    short_numbers=Counter((row.document_id,paper_identity(leaf.get('paper_label','')),question_number(leaf,live[row.document_id]).split('.')[-1])
        for row in questions for path,leaf in leaf_entries(row.content))
    matched=0
    for row in questions:
        content=dict(row.content)
        matches=[]
        source=live[row.document_id]
        for path,leaf in leaf_entries(content):
            if leaf.get('reference_answer'):
                continue
            manual=content.get('linked_reference') if not path else None
            if manual and not manual.get('automatic') and source_live(db,course.id,manual):
                continue
            candidates=[]
            for doc,index,fragment,key in fragments:
                if key in claimed:
                    continue
                number=question_number(leaf,source)
                fragment_number=question_number(fragment)
                variant=paper_identity(leaf.get('paper_label',''))
                ambiguous=numbers[(source.id,variant,number)]>1 or (number!=fragment_number and short_numbers[(source.id,variant,number.split('.')[-1])]>1)
                if ambiguous and compact(fragment.get('question_stem',''))!=compact(leaf['stem']):
                    continue
                method=compatible(leaf,source,fragment,doc,len(papers))
                value=answer_value(fragment,leaf) if method else ''
                if value:
                    candidates.append((doc,index,fragment,key,method,value))
            # A number repeated in multiple answer sources is deliberately left unmatched.
            if len(candidates)!=1:
                continue
            doc,index,fragment,key,method,value=candidates[0]
            claimed.add(key)
            reference={'document_id':doc.id,'revision':doc.revision,'filename':doc.filename,'source':fragment['source'],
                'answer':value,'text':fragment['text'],'rubric':[],'method':method,'fragment_index':index,'automatic':True}
            matches.append({'leaf_key':leaf_key(leaf),'path':path,'number':question_number(leaf,source),'reference':reference})
            matched+=1
        old_manual=content.get('linked_reference')
        if old_manual and not old_manual.get('automatic') and source_live(db,course.id,old_manual):
            pass
        else:
            content.pop('linked_reference',None)
            if not content.get('children') and matches:
                content['linked_reference']=matches[0]['reference']
        content['answer_matches']=matches
        row.content=content
    unfinished=db.scalar(select(func.count()).select_from(Job).where(Job.course_id==course.id,
        Job.kind.in_(['parse','extract','vision']),Job.state.in_(['queued','running'])))
    if unfinished:
        return {'status':'reading_materials','matched_leaves':matched,'queued_answers':0}
    if not settings.auto_generate_answers:
        return {'status':'on_demand','matched_leaves':matched,'queued_answers':0}
    day=now().replace(hour=0,minute=0,second=0,microsecond=0)
    used=db.scalar(select(func.count()).select_from(ModelCall).where(ModelCall.course_id==course.id,ModelCall.created_at>=day))
    account_used=db.scalar(select(func.count()).select_from(ModelCall).join(Course,Course.id==ModelCall.course_id).where(Course.owner_id==course.owner_id,ModelCall.created_at>=day))
    quota=settings.ai_budget_enabled and (used>=settings.daily_model_calls or account_used>=settings.daily_user_model_calls)
    pending=db.scalar(select(func.count()).select_from(Job).join(Course,Course.id==Job.course_id).where(
        Course.owner_id==course.owner_id,Job.state.in_(['queued','running'])))
    allowance=min(settings.auto_answer_batch_limit,max(0,settings.max_pending_jobs_per_user-pending)) if not quota else 0
    manifest=sorted((d.id,d.revision,sha256(json.dumps(d.extraction.get('answer_fragments',[]),sort_keys=True).encode()).hexdigest()) for d in docs)
    queued=0
    for row in questions:
        if solved(db,course.id,row.content):
            continue
        active=db.scalar(select(Job).where(Job.course_id==course.id,Job.resource_id==row.id,Job.kind=='generate',
            Job.input['kind'].as_string()=='answer',Job.state.in_(['queued','running'])))
        if active:
            continue
        signature=sha256(json.dumps([ExamQuestion.model_validate(row.content).model_dump(),manifest,day.isoformat()],sort_keys=True).encode()).hexdigest()
        previous=db.scalar(select(Job).where(Job.course_id==course.id,Job.resource_id==row.id,Job.kind=='generate',
            Job.input['auto_signature'].as_string()==signature).order_by(Job.created_at.desc()))
        if previous and not retry_failed:
            continue
        if allowance<=queued:
            break
        job=enqueue(db,course.id,'generate',row.id,{'kind':'answer','type':row.content['type'],
            'difficulty':row.content.get('difficulty','medium'),'automatic':True,'auto_signature':signature})
        if previous and retry_failed:
            job.input={**job.input,'retry_of':previous.id}
            from .document_tasks import resume_result
            job.result=resume_result(previous.result)
        row.content={**row.content,'auto_solution':{'state':'queued','job_id':job.id,'source_signature':signature}}
        queued+=1
    return {'status':'quota_exhausted' if quota else 'scheduled','matched_leaves':matched,'queued_answers':queued}


def solved(db,course_id,content):
    """Return whether content has a live provided answer for every leaf or a saved independently reviewed AI answer bundle."""
    if content.get('answer_bundle'):
        return True
    return all(leaf.get('reference_answer') or linked_for_leaf(db,course_id,content,leaf)
        for path,leaf in leaf_entries(content))


def grounding(db,course,question):
    """Return bounded exact excerpts from question and matched answer sources in owned course, independent of vector index readiness."""
    row=question
    doc=db.get(Document,row.document_id) if row.document_id else None
    if not doc or doc.course_id!=course.id or doc.state=='deleted' or not (doc.confirmed or automatic_source(doc)):
        return []
    result=[]
    sources=[(doc,row.content['source'])]
    for path,leaf in leaf_entries(row.content):
        sources.append((doc,leaf['source']))
        if leaf.get('answer_source'):
            sources.append((doc,leaf['answer_source']))
        reference=linked_for_leaf(db,course.id,row.content,leaf)
        if reference:
            source=source_live(db,course.id,reference)
            if source:
                sources.append((source,reference.get('source',leaf['source'])))
    for source,evidence in sources[:16]:
        page=next((p for p in source.pages if p['page']==evidence['page']),None)
        if not page:
            continue
        position=page['text'].find(evidence['quote'])
        if position<0:
            continue
        start=max(0,position-300)
        text=page['text'][start:start+2800]
        identity=f'{source.id}:{source.revision}:{page["page"]}:{start}:{start+len(text)}'
        if any(r['id']==identity for r in result):
            continue
        result.append({'id':identity,'document_id':source.id,'revision':source.revision,'filename':source.filename,
            'page':page['page'],'text':text,'score':1,'basis':'current_original_page'})
        if len(result)>=8:
            break
    return result


def summary(db,course):
    """Return current private automatic-preparation counts for course; no model calls, student answers or other users' data."""
    from .vision_recovery import supported
    docs=list(db.scalars(select(Document).where(Document.course_id==course.id,Document.state!='deleted')))
    live={d.id for d in docs}
    questions=list(db.scalars(select(Question).where(Question.course_id==course.id,Question.document_id.in_(live))))
    valid=[q for q in questions if q.confirmed]
    jobs=list(db.scalars(select(Job).where(Job.course_id==course.id,Job.state.in_(['queued','running']))))
    latest=db.scalar(select(Job).where(Job.course_id==course.id,Job.kind=='study_sync').order_by(Job.created_at.desc()))
    return {'enabled':enabled(db,course),'questions':len(valid),'answered':sum(solved(db,course.id,q.content) for q in valid),
        'ai_answers':sum(bool(q.content.get('answer_bundle')) for q in valid),
        'matched_answers':sum(bool(q.content.get('answer_matches') or q.content.get('linked_reference')) for q in valid),
        'pending':len(jobs),'unrecovered':sum(len(d.extraction.get('unresolved',[])) for d in docs),
        'failed_answers':sum(q.content.get('auto_solution',{}).get('state')=='failed' and not solved(db,course.id,q.content) for q in valid),
        'phase':latest.result.get('status','scheduled') if latest else 'not_started',
        'image_supported':supported()}


def generation_dependencies(db,course,question,evidence,style):
    """Return a fingerprint of question and referenced owned source revisions; reject missing/deleted/unconfirmed dependencies rather than unrelated course updates."""
    sources={e['document_id']:e.get('revision') for e in [*evidence,*style.get('examples',[])] if e.get('document_id')}
    from .figures import all_figures
    sources.update({f['document_id']:f['revision'] for f in all_figures(question.content) if f.get('origin')=='source' and f.get('document_id')})
    shared_figures={f['document_id']:f for f in all_figures(question.content) if f.get('grant_id')}
    for identifier,revision in sources.items():
        doc=db.get(Document,identifier,populate_existing=True)
        if doc and doc.course_id!=course.id and identifier in shared_figures:
            from .campus_policy import readable
            _,shared_doc,_=readable(db,course.owner_id,shared_figures[identifier]['grant_id'])
            if shared_doc.id==identifier and shared_doc.revision==revision:continue
        if (not doc or doc.course_id!=course.id or doc.state=='deleted' or doc.revision!=revision
                or not (doc.confirmed or automatic_source(doc))):
            raise ValueError('本题依赖的资料已修改或删除，请重新生成')
    if not question or not question.confirmed:
        raise ValueError('本题已修改或删除，请重新生成')
    from .answer_quality import VERSION
    from .variant_policy import VERSION as variant_version
    data=[VERSION,variant_version,settings.model_cache_version,settings.llm_model,settings.simple_model,
          settings.complex_model,ExamQuestion.model_validate(question.content).model_dump(),sources,
          [(e['id'],e['text']) for e in evidence],style,question.content.get('answer_matches',[])]
    return sha256(json.dumps(data,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
