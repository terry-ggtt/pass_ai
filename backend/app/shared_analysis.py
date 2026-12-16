"""Deterministic cross-upload paper/question deduplication and evidence-aware course priority analysis."""
from copy import deepcopy
from hashlib import sha256
import json
import unicodedata
from .analysis import calculate
from .schemas import Weights


def normalized(text):
    """Normalize Unicode/whitespace without case-folding mathematical variable names or discarding operators."""
    return ''.join(unicodedata.normalize('NFKC',text).split())


def question_key(question):
    """Fingerprint question content/type/options only, independent of uploader, source pagination and knowledge labels."""
    content=[question['type'],normalized(question['stem']),{k:normalized(v) for k,v in sorted(question.get('options',{}).items())}]
    return sha256(json.dumps(content,ensure_ascii=False,sort_keys=True).encode()).hexdigest()


def source_ref(source):
    """Return member-visible attribution without uploader private course/question IDs or learning data."""
    return {k:source[k] for k in ('grant_id','shared_course_id','revision','filename','teacher','semester','provenance_kind')}


def deduplicate(sources,duplicate_links=()):
    """Group identical bytes or same-year normalized full papers; approved version-bound manual links may merge scans."""
    parents=list(range(len(sources)))
    def find(index):
        """Return and compress the union-find representative for index in this local snapshot."""
        while parents[index]!=index:
            parents[index]=parents[parents[index]]
            index=parents[index]
        return index
    def union(left,right):
        """Merge source indices left/right; duplicates gain attribution, never an extra independent observation."""
        parents[find(right)]=find(left)
    hashes,exams={},{}
    positions={s['grant_id']:i for i,s in enumerate(sources)}
    for i,source in enumerate(sources):
        raw=source['sha256']
        if raw in hashes:
            union(i,hashes[raw])
        hashes[raw]=i
        questions=source['extraction'].get('questions',[])
        if source['kind']=='paper' and source.get('year') and questions:
            key=(source['year'],tuple(sorted(question_key(q) for q in questions)))
            if key in exams:
                union(i,exams[key])
            exams[key]=i
    for link in duplicate_links:
        refs=link.get('sources',[])
        if len(refs)==2 and all(r['grant_id'] in positions and sources[positions[r['grant_id']]]['revision']==r['revision'] for r in refs):
            union(positions[refs[0]['grant_id']],positions[refs[1]['grant_id']])
    groups={}
    for i,source in enumerate(sources):
        groups.setdefault(find(i),[]).append(source)
    papers=[]
    for group in groups.values():
        ordered=sorted(group,key=lambda s:(not s['confirmed'],not s['complete'],s['provenance_kind']=='ai_inference',
            -{'teacher':3,'unknown':2,'student_notes':1,'ai_inference':0}[s['provenance_kind']],-s['trust'],s['grant_id']))
        chosen=deepcopy(ordered[0])
        years={s['year'] for s in group if s.get('year')}
        chosen['sources']=[source_ref(s) for s in sorted(group,key=lambda s:s['grant_id'])]
        chosen['year_conflict']=len(years)>1
        chosen['paper_id']=sha256('|'.join(sorted({s['sha256'] for s in group})).encode()).hexdigest()
        chosen['question_sources']={}
        chosen['mapping_conflicts']=[]
        maps={}
        for source in group:
            for q in source['extraction'].get('questions',[]):
                maps.setdefault(question_key(q),set()).add(tuple(sorted(q.get('knowledge',[]))))
                chosen['question_sources'].setdefault(question_key(q),[]).append({**source_ref(source),'page':q['source']['page'],
                    'quote':q['source']['quote'],'year':source.get('year')})
        chosen['mapping_conflicts']=[key for key,values in maps.items() if len(values)>1]
        papers.append(chosen)
    return sorted(papers,key=lambda s:s['paper_id'])


def unique_questions(papers):
    """Return one practice-bank item per normalized question while preserving every authorized paper/source occurrence."""
    result={}
    for paper in papers:
        for question in paper['extraction'].get('questions',[]):
            key=question_key(question)
            item=result.setdefault(key,{'id':key,'content':deepcopy(question),'confirmed':False,'sources':[],
                'provenance_kind':paper['provenance_kind'],'mapping_conflict':False})
            if paper['confirmed'] and not item['confirmed']:
                item['content']=deepcopy(question)
                item['provenance_kind']=paper['provenance_kind']
            if paper['confirmed'] and paper['provenance_kind']!='ai_inference' and item['provenance_kind']=='ai_inference':
                item['content']=deepcopy(question)
                item['provenance_kind']=paper['provenance_kind']
            item['confirmed']=item['confirmed'] or paper['confirmed']
            item['mapping_conflict']=item['mapping_conflict'] or key in paper['mapping_conflicts'] or set(question.get('knowledge',[]))!=set(item['content'].get('knowledge',[]))
            for ref in paper['question_sources'].get(key,[]):
                if ref not in item['sources']:
                    item['sources'].append(ref)
    return sorted(result.values(),key=lambda item:item['id'])


def analyze_sources(sources,target,weights:Weights,duplicate_links=()):
    """Compute priorities from canonical confirmed historical papers; distinguish student notes, teacher evidence and AI inference."""
    papers=deduplicate(sources,duplicate_links)
    documents=[]
    for paper in papers:
        if not paper['confirmed'] or paper['provenance_kind']=='ai_inference' or paper['year_conflict'] or paper['mapping_conflicts']:
            continue
        if paper['kind'] in ('slides','teacher_focus') and paper['provenance_kind']!='teacher':
            continue
        document=deepcopy(paper)
        document.update(id=paper['paper_id'],paper_key=paper['paper_id'])
        documents.append(document)
    names=sorted({name for source in sources for q in source['extraction'].get('questions',[]) for name in q.get('knowledge',[])} |
                 {s['knowledge'] for source in sources for s in source['extraction'].get('signals',[])})
    result=calculate(target,documents,[{'id':sha256(n.encode()).hexdigest(),'name':n} for n in names],weights)
    for row in result['rows']:
        for evidence in row['evidence']:
            paper=next(p for p in papers if p['paper_id']==evidence['document_id'])
            question=next(q for q in paper['extraction']['questions'] if q['stem']==evidence['stem'] and q['type']==evidence['type'])
            evidence['sources']=paper['question_sources'].get(question_key(question),paper['sources'])
            evidence['mapping_conflict']=bool(paper['mapping_conflicts'])
            evidence.pop('document_id')
        for signal in row['signals']:
            paper=next(p for p in papers if p['paper_id']==signal['document_id'])
            signal['sources']=paper['sources']
            signal.pop('document_id')
    result['algorithm_version']='shared-priority-v1'
    result['manifest']=[{'grant_id':s['grant_id'],'revision':s['revision']} for s in sorted(sources,key=lambda s:s['grant_id'])]
    result['coverage']={'approved_sources':len(sources),'canonical_materials':len(papers),
        'duplicate_uploads':len(sources)-len(papers),'unique_questions':len(unique_questions(papers)),
        'confirmed_sources':sum(s['confirmed'] for s in sources),'year_conflicts':sum(p['year_conflict'] for p in papers),
        'mapping_conflicts':sum(bool(p['mapping_conflicts']) for p in papers),
        'source_types':{kind:sum(s['provenance_kind']==kind for s in sources) for kind in ('teacher','student_notes','ai_inference','unknown')}}
    result['unranked_evidence']=[{'source':source_ref(s),'signals':s['extraction'].get('signals',[]),'confirmed':s['confirmed']} for s in sources
        if s['provenance_kind'] in ('student_notes','ai_inference') or not s['confirmed']]
    return result
