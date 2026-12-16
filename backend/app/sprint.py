"""Deterministic private exam sprint: evidence first, time-budgeted learning second."""
from collections import defaultdict
from copy import deepcopy
from datetime import date, timedelta
from hashlib import sha256
import json
from statistics import mean
from zoneinfo import ZoneInfo
from pydantic import BaseModel, Field, model_validator, ConfigDict
from .content import leaves
from .shared_analysis import question_key
from .models import now

VERSION = 'sprint-v2'
WEIGHTS = {'frequency': .25, 'score_share': .25, 'teacher': .20, 'slides': .10, 'stability': .10, 'recency': .10}


class SprintInput(BaseModel):
    """Bounded personal budget; target points affect historical coverage goals, never promised marks."""
    model_config = ConfigDict(extra='forbid')
    days: int = Field(default=2, ge=1, le=60)
    daily_minutes: int = Field(default=240, ge=20, le=720)
    total_score: float = Field(default=100, gt=0, le=1000)
    target_score: float = Field(default=60, gt=0, le=1000)
    foundation: str = Field(default='weak', pattern='^(weak|basic|good)$')
    types: list[str] = Field(default_factory=list, max_length=7)
    top_k: int = Field(default=20, ge=1, le=50)
    weights: dict[str, float] = Field(default_factory=lambda: dict(WEIGHTS))

    @model_validator(mode='after')
    def check(self):
        """Validate this budget's score, type and coefficient constraints; return self or raise ValueError."""
        if self.target_score > self.total_score:
            raise ValueError('目标分数不能超过考试总分')
        if not set(self.types) <= {'choice','fill','true_false','short','calculation','proof','essay'}:
            raise ValueError('不支持的题型')
        if set(self.weights) != set(WEIGHTS) or any(not 0 <= v <= 1 for v in self.weights.values()) or abs(sum(self.weights.values())-1) > 1e-6:
            raise ValueError('系数必须包含六项且非负，总和为 1')
        return self


def today():
    """Return the current Chinese calendar date used to date private sprint tasks."""
    return now().astimezone(ZoneInfo('Asia/Shanghai')).date()


def compatible(doc, target):
    """Return whether source doc matches known target teacher/version/type; missing metadata remains explicitly uncertain."""
    for key in ('teacher', 'syllabus_version', 'exam_type'):
        value = doc.get(key) or doc.get('extraction', {}).get(key)
        if value and target.get(key) and value != target[key]:
            return False
    return True


def canonical(documents, target, cutoff):
    """Return copied, comparable documents before cutoff, grouping duplicate bytes or identical dated full papers; retain source attribution."""
    groups, hashes, papers = [], {}, {}
    for original in sorted(documents, key=lambda d: (not d.get('confirmed'), not d.get('complete'), d['id'])):
        if not compatible(original, target) or original.get('state') == 'deleted':
            continue
        year = original.get('year')
        if year and year > cutoff:
            continue
        doc = deepcopy(original)
        qs = [q for root in doc.get('extraction', {}).get('questions', []) for q in leaves(root)]
        # Unknown dates can inform current material estimates, never chronological history.
        identity = (year, doc.get('teacher',''), doc.get('syllabus_version',''), doc.get('extraction',{}).get('exam_type',''), tuple(sorted(question_key(q) for q in qs))) if year and qs and doc['kind']=='paper' and doc.get('complete') else None
        index = hashes.get(doc['sha256'])
        if index is None and identity:
            index = papers.get(identity)
        ref = {k: doc.get(k) for k in ('id','filename','revision','year')}
        if index is not None:
            hashes[doc['sha256']] = index
            if groups[index].get('year') and doc.get('year') and groups[index]['year']!=doc['year']:
                groups[index]['year_conflict']=True
            groups[index]['uploads'].append(ref)
            continue
        hashes[doc['sha256']] = len(groups)
        if identity:
            papers[identity] = len(groups)
        doc.update(uploads=[ref], questions=qs)
        groups.append(doc)
    return groups


def fingerprint(documents, personal, target):
    """Hash documents' public revisions/states, private profile and target; used only to detect stale owned reports."""
    manifest = [{**{k:d.get(k) for k in ('id','revision','confirmed','sha256')},'state':'deleted' if d.get('state')=='deleted' else 'active'} for d in documents]
    return sha256(json.dumps([sorted(manifest,key=lambda d:d['id']), personal, target],sort_keys=True,default=str).encode()).hexdigest()


def calculate(documents, points, bank, personal, target, config, as_of=None, completed=()):
    """Build a reproducible sprint report from private documents/points/bank/profile, target metadata and config; as_of freezes date, completed preserves task IDs."""
    day = as_of or today()
    cutoff = day.year
    from .history_sources import prepare
    dated,source_audit=prepare(documents,target)
    dated_by_id={d['id']:d for d in dated}
    docs = canonical([dated_by_id.get(d['id'],d) for d in documents], target, cutoff)
    raw_years=defaultdict(set)
    for source in documents:
        if source.get('year'):raw_years[source['sha256']].add(source['year'])
    for doc in docs:
        if len(raw_years[doc['sha256']])>1:doc['year_conflict']=True
    alias = {n:p['name'] for p in points for n in [p['name'], *p.get('aliases',[])]}
    for doc in docs:
        for q in doc['questions']:
            q['knowledge'] = sorted({alias.get(n,n) for n in q.get('knowledge',[])})
    conflicts={key:sorted({d.get(key) or d.get('extraction',{}).get(key) for d in docs if d['kind']=='paper' and (d.get(key) or d.get('extraction',{}).get(key))}) for key in ('teacher','syllabus_version','exam_type') if not target.get(key)}
    conflicts={key:values for key,values in conflicts.items() if len(values)>1}
    history = [d for d in docs if not conflicts and not d.get('year_conflict') and d['kind']=='paper' and d.get('confirmed') and (d.get('complete') or d.get('_allow_observed')) and d.get('year') and d['questions']]
    scored = [d for d in history if d.get('complete') and d.get('total_score') and all(q.get('score') is not None for q in d['questions']) and abs(sum(q['score'] for q in d['questions'])-d['total_score']) < .01]
    stats = {s['name']:s for s in personal.get('knowledge',[])}
    question_rows = {q['id']:q for q in bank if q.get('confirmed') and q.get('origin')=='historical' and not q['content'].get('_source_stale')}
    by_document = defaultdict(list)
    for q in question_rows.values():
        by_document[q.get('document_id')].append(q)
    rows=[]
    for point in points:
        name=point['name']
        evidence=[]
        related=[]
        trajectories=defaultdict(set)
        repeats=defaultdict(set)
        for doc in docs:
            for q in doc['questions']:
                if name not in q['knowledge'] or (config.types and q['type'] not in config.types):
                    continue
                qualified=doc in history
                item={'document_id':doc['id'],'filename':doc['filename'],'revision':doc['revision'],'year':doc.get('year'),
                    'stem':q['stem'],'score':q.get('score'),'type':q['type'],'source':q['source'],
                    'fact':'confirmed_history' if qualified else 'available_material','uploads':doc['uploads']}
                evidence.append(item)
                if qualified:
                    related.append((doc,q))
                    trajectories[str(doc['year'])].add(q['type'])
                    repeats[question_key(q)].add(doc['year'])
        teacher=[]
        slides=[]
        excluded=False
        for doc in docs:
            for signal in doc.get('extraction',{}).get('signals',[]):
                if alias.get(signal['knowledge'],signal['knowledge'])!=name:
                    continue
                level=signal['level']
                # File classification does not establish the teacher's identity.
                verified=doc.get('extraction',{}).get('provenance_kind')=='teacher'
                factor=float(doc.get('trust',.8))*(1 if verified and doc.get('confirmed') else .5)
                if level=='excluded':
                    excluded=True
                value={'explicit':1,'key':.7,'mention':.2,'excluded':0}[level]*factor
                if doc['kind']=='teacher_focus':
                    teacher.append(value)
                if doc['kind']=='slides':
                    slides.append(value)
                evidence.append({'document_id':doc['id'],'filename':doc['filename'],'revision':doc['revision'], 'year':doc.get('year'),
                    'source':signal['source'],'type':doc['kind'],'score':None,'stem':signal['knowledge'],
                    'fact':'teacher_source' if verified else 'unverified_material_signal','level':level,'uploads':doc['uploads']})
        if not evidence:
            continue
        years=sorted({d['year'] for d,q in related})
        matched_docs={d['id'] for d,q in related}
        weighted_total=sum(float(d.get('trust',.8))*.85**max(0,cutoff-d['year']) for d in history)
        frequency=sum(float(d.get('trust',.8))*.85**max(0,cutoff-d['year']) for d in history if d['id'] in matched_docs)/weighted_total if weighted_total else None
        shares=[]
        for doc in scored:
            shares.append(sum(q['score']/max(1,len(q['knowledge'])) for q in doc['questions'] if name in q['knowledge'] and (not config.types or q['type'] in config.types))/doc['total_score'])
        by_type=defaultdict(set)
        for doc,q in related:
            by_type[q['type']].add(doc['year'])
        metrics={'frequency':frequency,'score_share':mean(shares) if shares else None,'teacher':max(teacher) if teacher else None,
            'slides':max(slides) if slides else None,'stability':max((len(y)/len(years) for y in by_type.values()),default=0) if len(years)>=2 else None,
            'recency':.85**max(0,cutoff-max(years)) if years else None}
        # When historical qualification is absent, explicitly separate a material-only estimate.
        basis='history' if related else 'available_materials'
        provisional=len({e['document_id'] for e in evidence})/max(1,len(docs))
        coverage=sum(config.weights[k] for k,v in metrics.items() if v is not None)
        importance=100*sum(config.weights[k]*v for k,v in metrics.items() if v is not None)/coverage if coverage else 100*provisional*.5
        conflict=excluded and any(e.get('level') not in ('excluded',None) or e['fact']=='confirmed_history' for e in evidence)
        blocked=excluded and not conflict
        if blocked:
            importance=0
        mastery=stats.get(name,{}).get('mastery')
        attempts=stats.get(name,{}).get('attempts',0)
        prior={'weak':.15,'basic':.4,'good':.7}[config.foundation]
        ability=mastery if mastery is not None else prior
        samples=[q for d,q in related] or [q for d in docs for q in d['questions'] if name in q['knowledge']]
        complexity=mean({'easy':20,'medium':45,'hard':90}.get(q.get('difficulty'),45) for q in samples) if samples else 45
        minutes=max(20,round(complexity*{'weak':1.5,'basic':1,'good':.7}[config.foundation]*(1-.5*ability)/5)*5)
        confidence=min(1,len({d['year'] for d in history})/3)*coverage*(1 if all(d.get('teacher') and d.get('syllabus_version') for d in history) else .7) if related else .2
        gain=importance/100*(1-ability)*(.5+.5*confidence)
        speed=round(100*gain/minutes*60,2)
        representatives=[]
        seen_questions=set()
        for doc,q in sorted(related,key=lambda pair:(-pair[0]['year'],question_key(pair[1]))) if related else [(d,q) for d in docs for q in d['questions'] if name in q['knowledge'] and (not config.types or q['type'] in config.types)]:
            key=question_key(q)
            if key in seen_questions:
                continue
            seen_questions.add(key)
            source_ids={r['id'] for r in doc['uploads']}
            match=next((b for ident in source_ids for b in by_document[ident] if any(question_key(leaf)==key for leaf in leaves(b['content']))),None)
            if match:
                representatives.append({'question_id':match['id'],'document_id':doc['id'],'revision':doc['revision'],'year':doc.get('year')})
        band='C' if blocked else 'S' if importance>=65 and confidence>=.4 else 'A' if importance>=40 else 'B' if importance>0 else 'C'
        unique_evidence={}
        for item in evidence:
            key=(item['document_id'],item['fact'],item['type'],item['stem'].strip(),item.get('level'))
            unique_evidence.setdefault(key,item)
        evidence=list(unique_evidence.values())
        rows.append({'knowledge_id':point['id'],'name':name,'priority':round(importance,2),'speed_priority':speed,'band':band,
            'basis':basis,'confidence':round(confidence,3),'confidence_label':'资料有限' if confidence<.6 else '证据较充分',
            'metrics':metrics,'metric_coverage':round(coverage,3),'minutes':minutes,'mastery':mastery,'attempts':attempts,
            'cost_basis':'题目难度标签×基础系数×掌握度修正；启发式估算，非逐人实测',
            'years':years,'trajectory':{y:sorted(v) for y,v in trajectories.items()},'repeat_year_groups':[sorted(v) for v in repeats.values() if len(v)>=2],
            'score_range':[min(q['score'] for d,q in related if q.get('score') is not None),max(q['score'] for d,q in related if q.get('score') is not None)] if any(q.get('score') is not None for d,q in related) else None,
            'evidence':evidence,'examples':representatives[:3],'excluded':blocked,'conflict':conflict,
            'reason':f'历史覆盖 {len(years)} 年；{len(matched_docs)} 套独立试卷；预计 {minutes} 分钟。'+('资料注明排除。' if blocked else '排除信息与其他资料冲突，需核对。' if conflict else '')})
    rows.sort(key=lambda r:(r['excluded'],-r['priority'],r['name']))
    for i,row in enumerate(rows):
        row['exam_rank']=i+1
    speed_order=sorted(rows,key=lambda r:(r['excluded'],-r['speed_priority'],r['name']))
    for i,row in enumerate(speed_order):
        row['study_rank']=i+1
    budget=config.days*config.daily_minutes
    chosen=[]
    used=0
    completed=set(completed)
    selected_names=set()
    for row in speed_order:
        if row['excluded'] or row['conflict'] or not row['examples'] or row['priority']<=0:
            continue
        if used+row['minutes']>budget:
            continue
        if scored and selected_names:
            current=mean(sum(q['score'] for q in d['questions'] if set(q['knowledge'])&selected_names and (not config.types or q['type'] in config.types))/d['total_score'] for d in scored)
            if current>=config.target_score/config.total_score:
                break
            marginal=mean(sum(q['score'] for q in d['questions'] if row['name'] in q['knowledge'] and not set(q['knowledge'])&selected_names and (not config.types or q['type'] in config.types))/d['total_score'] for d in scored)
            if marginal==0:
                continue
        chosen.append(row)
        selected_names.add(row['name'])
        used+=row['minutes']
    history_coverage=[]
    for doc in scored:
        # Full question score is covered once even when multiple selected labels overlap.
        covered=sum(q['score'] for q in doc['questions'] if set(q['knowledge'])&selected_names and (not config.types or q['type'] in config.types))
        history_coverage.append({'document_id':doc['id'],'filename':doc['filename'],'year':doc['year'],'covered':covered,'total':doc['total_score'],'ratio':covered/doc['total_score']})
    tasks=[]
    # Finish each knowledge unit's ordered stages together; split only when the daily budget requires it.
    allocated=0
    for row in chosen:
        for stage,label,portion in [('understand','典型原题与核心知识',.2),('original','原题解答与得分步骤',.35),('variant','同题型到跨题型练习',.25),('review','限时检查与失分补救',.2)]:
            count=max(1,round(row['minutes']*portion))
            if stage=='review':
                count=row['minutes']-sum(max(1,round(row['minutes']*p)) for p in (.2,.35,.25))
            remaining=count
            while remaining>0:
                day_index=allocated//config.daily_minutes
                take=min(remaining,config.daily_minutes-allocated%config.daily_minutes)
                source=row['examples'][0]
                identifier=sha256(f'{row["knowledge_id"]}:{source["question_id"]}:{source["revision"]}:{stage}:{day_index}:{take}'.encode()).hexdigest()[:20]
                tasks.append({'id':identifier,'knowledge_id':row['knowledge_id'],'name':row['name'],'stage':stage,'label':label+('（续）' if remaining<count else ''),'minutes':take,
                    'day':day_index+1,'date':(day+timedelta(days=day_index)).isoformat(),'state':'done' if identifier in completed else 'todo',
                    'question_id':row['examples'][0]['question_id']})
                remaining-=take
                allocated+=take
    examples=[]
    seen=set()
    for row in rows:
        if row['excluded'] or row['conflict']:
            continue
        for item in row['examples']:
            if item['question_id'] not in seen:
                examples.append({**item,'knowledge_name':row['name'],'band':row['band']})
                seen.add(item['question_id'])
    coverage=mean(item['ratio'] for item in history_coverage) if history_coverage else None
    return {'algorithm_version':VERSION,'date':day.isoformat(),'config':config.model_dump(),'rows':rows,'tasks':tasks,'examples':examples[:config.top_k],
        'budget_minutes':budget,'scheduled_minutes':used,'unallocated_minutes':budget-used,'selected_knowledge':sorted(selected_names),
        'history_coverage':history_coverage,'coverage_ratio':coverage,'target_coverage_ratio':config.target_score/config.total_score,
        'target_gap':max(0,config.target_score/config.total_score-coverage) if coverage is not None else None,
        'sample_count':len(history),'distinct_years':len({d['year'] for d in history}),'source_count':len(docs),
        'complete_sample_count':sum(bool(d.get('complete')) for d in history),'scored_sample_count':len(scored),'source_audit':source_audit,
        'duplicate_uploads':sum(len(d['uploads'])-1 for d in docs),'manifest':[{'id':d['id'],'revision':d['revision'],'uploads':d['uploads']} for d in docs],
        'context_conflicts':conflicts,
        'warning':'优先级不是命中概率；历史分值覆盖不等于实际得分，不能保证及格。'+('可比历史卷不足三份，建议扩大复习范围。' if len(history)<3 else '')+('部分试卷不完整，只统计已识别题目，不据此估计整卷分值覆盖。' if len(scored)<len(history) else '')+('检测到教师、教学版本或考试类型混杂，未合并为历史统计，请在课程与资料信息中区分。' if conflicts else ''),
        'formula':'考试价值=可用指标加权平均×100；速通收益=考试价值/100×(1−掌握度或基础先验)×(0.5+0.5×证据充分度)/估计分钟×6000。',
        'cost_notice':'时间估算没有真实前置知识图谱或逐人学习耗时校准；未练习掌握度为空，排序暂用基础先验。'}


def backtest(documents, points, bank, target, config, cutoff, holdout_year, k=10):
    """Rank strictly through cutoff using no profile/future sources, then evaluate holdout_year papers; return coverage, type precision and NDCG/Recall."""
    from .evaluation import rank_metrics
    if holdout_year<=cutoff:
        raise ValueError('验证年份必须晚于训练截止年份')
    from .history_sources import prepare
    documents,audit=prepare(documents,target)
    training=[d for d in documents if d.get('year') and d['year']<=cutoff]
    ids={d['id'] for d in training}
    training_points=[p for p in points if any(p['name'] in q.get('knowledge',[]) or any(a in q.get('knowledge',[]) for a in p.get('aliases',[])) for d in training for root in d.get('extraction',{}).get('questions',[]) for q in leaves(root)) or any(p['name']==s['knowledge'] for d in training for s in d.get('extraction',{}).get('signals',[]))]
    report=calculate(training,training_points,[q for q in bank if q.get('document_id') in ids],{},target,config,date(cutoff,12,31))
    ranked=[r for r in report['rows'] if not r['excluded'] and not r['conflict'] and r['basis']=='history'][:k]
    names={r['name'] for r in ranked}
    held=canonical([d for d in documents if d.get('year')==holdout_year and d.get('confirmed') and d['kind']=='paper'],target,holdout_year)
    held=[d for d in held if d['questions'] and not d.get('year_conflict')]
    aliases={label:p['name'] for p in points for label in [p['name'],*p.get('aliases',[])]}
    for doc in held:
        for q in doc['questions']:
            q['knowledge']=sorted({aliases.get(name,name) for name in q.get('knowledge',[])})
    relevance=defaultdict(float)
    actual_types=set()
    total_questions=hits=0
    known_total=known_hits=0
    for doc in held:
        valid=doc.get('complete') and doc.get('total_score') and all(q.get('score') is not None for q in doc['questions']) and abs(sum(q['score'] for q in doc['questions'])-doc['total_score'])<.01
        for q in doc['questions']:
            total_questions+=1
            matched=bool(set(q.get('knowledge',[]))&names)
            hits+=matched
            actual_types.add(q['type'])
            for name in set(q.get('knowledge',[])):
                relevance[name]+=(q.get('score') or 1)/max(1,len(set(q.get('knowledge',[]))))
            if valid:
                known_total+=q['score']
                known_hits+=q['score'] if matched else 0
    predicted_types={t for r in ranked for ts in r['trajectory'].values() for t in ts}
    # NDCG accepts bounded relevance grades; raw marks across many papers can overflow exponential gain.
    largest=max(relevance.values(),default=1)
    graded={name:3*value/largest for name,value in relevance.items()}
    return {'cutoff':cutoff,'holdout_year':holdout_year,'training_manifest':report['manifest'],'ranking':[r['name'] for r in ranked],
        **rank_metrics([r['name'] for r in ranked],graded,k), 'top_k_hit_rate':len(names&set(relevance))/len(names) if names and total_questions else None,
        'question_coverage':hits/total_questions if total_questions else None,'score_weighted_coverage':known_hits/known_total if known_total else None,
        'type_precision':len(predicted_types&actual_types)/len(predicted_types) if predicted_types and total_questions else None,
        'training_papers':report['sample_count'],'holdout_papers':len(held),'unstable':report['sample_count']<3 or len(held)<2,
        'source_audit':audit,'available_years':sorted({d['year'] for d in documents}),'coverage_basis':'observed_questions',
        'complete_training_papers':sum(d.get('complete',False) for d in training),'complete_holdout_papers':sum(d.get('complete',False) for d in held),
        'variant_validity':None,'score_improvement_per_hour':None,
        'warning':'按年份严格切分；明确学年按结束年保守分组，未知年份不猜测。覆盖仅指已识别题目；分值覆盖只用完整且题分齐全的试卷。题目有效率和学习改善缺数据时不报虚构数值。'}
