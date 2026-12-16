"""Explainable priority engine: no language model can change its scores."""
from collections import defaultdict
from datetime import date
from math import isclose
from .content import leaves
from .schemas import Weights


def match_factor(teacher: str, version: str, target: dict) -> float:
    """Return documented compatibility coefficient for source and target teacher/syllabus metadata."""
    if version and target.get('syllabus_version') and version!=target['syllabus_version']:
        return 0
    if teacher and target.get('teacher') and teacher!=target['teacher']:
        return .4
    if not teacher or not version or not target.get('teacher') or not target.get('syllabus_version'):
        return .7
    return 1


def calculate(target: dict, documents: list[dict], points: list[dict], weights: Weights) -> dict:
    """Return reproducible scores/evidence from confirmed source snapshots and canonical knowledge labels."""
    coefficients=weights.model_dump()
    year=date.fromisoformat(target['exam_date']).year if target.get('exam_date') else date.today().year
    aliases={name:p['name'] for p in points for name in [p['name'],*p.get('aliases',[])]}
    papers=[]
    seen=set()
    for doc in documents:
        key=doc.get('paper_key') or doc['sha256']
        if doc['kind']!='paper' or not doc['complete'] or not doc.get('year') or doc['year']>year or key in seen:
            continue
        compatibility=match_factor(doc['teacher'],doc['syllabus_version'],target)
        if compatibility==0:
            continue
        seen.add(key)
        questions=[leaf for question in doc['extraction'].get('questions',[]) for leaf in leaves(question)]
        if not questions:
            continue
        for question in questions:
            question['knowledge']=list(dict.fromkeys(aliases.get(n,n) for n in question.get('knowledge',[])))
        w=doc['trust']*compatibility*(.85**max(0,year-doc['year']))
        valid_scores=doc.get('total_score') and all(q.get('score') is not None for q in questions) and isclose(sum(q['score'] for q in questions),doc['total_score'],abs_tol=.01)
        papers.append({'document':doc,'questions':questions,'w':w,'valid_scores':bool(valid_scores)})
    W=sum(p['w'] for p in papers)
    score_W=sum(p['w'] for p in papers if p['valid_scores'])
    years={p['document']['year'] for p in papers}
    teacher_docs=[d for d in documents if d['kind']=='teacher_focus']
    slides=[d for d in documents if d['kind']=='slides']
    e_available=any(d['complete'] and match_factor(d['teacher'],d['syllabus_version'],target)>0 for d in teacher_docs)
    p_available=any(d['complete'] and match_factor(d['teacher'],d['syllabus_version'],target)>0 for d in slides)
    rows=[]
    for point in points:
        name=point['name']
        frequency_weights=[]
        score_sum=0
        type_years=defaultdict(set)
        type_w=defaultdict(float)
        evidence=[]
        trajectory=defaultdict(set)
        for paper in papers:
            doc=paper['document']
            related=[q for q in paper['questions'] if name in q['knowledge']]
            if related:
                frequency_weights.append(paper['w'])
            if paper['valid_scores']:
                score_sum+=paper['w']*sum(q['score']/len(q['knowledge']) for q in related)/doc['total_score']
            for kind in {q['type'] for q in related}:
                type_years[kind].add(doc['year'])
                type_w[kind]+=paper['w']
                trajectory[str(doc['year'])].add(kind)
            for question in related:
                evidence.append({'document_id':doc['id'],'filename':doc['filename'],'year':doc['year'],
                                 'stem':question['stem'],'score':question.get('score'),'type':question['type'],
                                 'source':question['source'],'weight':round(paper['w'],6),
                                 'fact':'source_verified_history' if doc['extraction'].get('verification',{}).get('mode')=='automatic' else 'confirmed_history'})
        emphasis=[]
        excluded=[]
        slide_pages={}
        all_pages={}
        signal_evidence=[]
        for doc in [*teacher_docs,*slides]:
            c=match_factor(doc['teacher'],doc['syllabus_version'],target)
            if c==0:
                continue
            signals=[s for s in doc['extraction'].get('signals',[]) if aliases.get(s['knowledge'],s['knowledge'])==name]
            if doc['kind']=='teacher_focus':
                for signal in signals:
                    if signal['level']=='excluded':
                        excluded.append(c==1)
                    else:
                        emphasis.append({'explicit':1,'key':.7,'mention':.2}[signal['level']]*doc['trust']*c)
            else:
                for page in doc['pages']:
                    normalized=''.join(page['text'].split())
                    if not normalized:
                        continue
                    all_pages[normalized]=True
                    matching=[s for s in signals if s['source']['page']==page['page']]
                    if matching:
                        slide_pages[normalized]={'highlight':any(s['level'] in ('explicit','key') for s in matching),'factor':doc['trust']*c}
            signal_evidence.extend({'document_id':doc['id'],'filename':doc['filename'],**s,'fact':'confirmed_signal'} for s in signals)
        ppt=None
        if p_available and all_pages:
            n,N=len(slide_pages),len(all_pages)
            h=sum(v['highlight'] for v in slide_pages.values())
            factor=sum(v['factor'] for v in slide_pages.values())/n if n else 1
            ppt=(.6*min((n/N)/.1,1)+.4*h/max(n,1))*factor
        components={'F':sum(frequency_weights)/W if W else None,'S':score_sum/score_W if score_W else None,
                    'T':min(sum(len(ys)>=2 and type_w[t]/W>=.1 for t,ys in type_years.items())/3,1) if W and len(years)>=2 else None,
                    'E':max(emphasis,default=0) if e_available else None,'P':ppt}
        coverage=sum(coefficients[key] for key,value in components.items() if value is not None)
        score=100*sum(coefficients[k]*v for k,v in components.items() if v is not None)/coverage if coverage else None
        limited=coverage<.6 or len(papers)<3
        excluded_flag=any(excluded) and not emphasis
        rows.append({'knowledge_id':point['id'],'name':name,'score':score,'coverage':coverage,
                     'limited':limited,'excluded':excluded_flag,'conflicting_signals':any(excluded) and bool(emphasis),
                     'priority':'明确不考' if excluded_flag else '证据不足/试算' if limited else '优先' if score>=70 else '常规' if score>=40 else '补充',
                     'components':components,'contributions':{k:100*coefficients[k]*v/coverage if coverage else 0 for k,v in components.items() if v is not None},
                     'trajectory':{k:sorted(v) for k,v in trajectory.items()},'evidence':evidence,'signals':signal_evidence})
    rows.sort(key=lambda row:(row['excluded'],-(row['score'] or 0),row['knowledge_id']))
    return {'algorithm_version':'priority-v1','weights':coefficients,'target':target,'sample_count':len(papers),
            'manifest':[{'id':d['id'],'revision':d['revision'],'sha256':d['sha256']} for d in documents],
            'denominators':{'paper_weight':W,'score_weight':score_W},'rows':rows,
            'warning':'考点优先级是历史证据统计，不是下一年考试预测。'+('合格试卷不足三份，分析可信度有限。' if len(papers)<3 else '')}
