"""Deterministic provisional priority from available private materials, separate from confirmed history."""
from .content import leaves
from .analysis import match_factor


def preview(target,documents,points,weights):
    """Return per-point material estimates for target/documents/points/weights; exclude unresolved questions and deduplicate uploads, never infer historical years."""
    docs=[]
    seen=set()
    aliases={n:p['name'] for p in points for n in [p['name'],*p.get('aliases',[])]}
    for doc in sorted(documents,key=lambda d:(bool(d.get('confirmed')),len(d.get('extraction',{}).get('questions',[])),d.get('revision',0)),reverse=True):
        key=doc.get('paper_key') or doc['sha256']
        factor=match_factor(doc['teacher'],doc['syllabus_version'],target)
        if key in seen or not factor:
            continue
        questions=[q for root in doc.get('extraction',{}).get('questions',[]) for q in leaves(root)]
        signals=doc.get('extraction',{}).get('signals',[])
        fragments=list(doc.get('extraction',{}).get('answer_fragments',[]))
        extracted_names={aliases.get(n,n) for item in [*questions,*fragments] for n in item.get('knowledge',[])}
        extracted_names.update(aliases.get(s['knowledge'],s['knowledge']) for s in signals)
        for point in points:
            if point['name'] in extracted_names:
                continue
            match=None
            for page in doc.get('pages',[]):
                for label in [point['name'],*point.get('aliases',[])]:
                    position=page['text'].find(label)
                    if position>=0:
                        quote=page['text'][max(0,position-20):position+len(label)+40]
                        match={'text':quote,'knowledge':[point['name']],'source':{'page':page['page'],'quote':quote},'raw_mention':True}
                        break
                if match:
                    break
            if match:
                fragments.append(match)
        if not (questions or signals or fragments):
            continue
        seen.add(key)
        names={aliases.get(n,n) for item in [*questions,*fragments] for n in item.get('knowledge',[])}
        names.update(aliases.get(s['knowledge'],s['knowledge']) for s in signals)
        docs.append((doc,questions,signals,fragments,names,float(doc['trust'])*factor*(1 if doc.get('confirmed') else .5)))
    coefficients=weights.model_dump()
    total=sum(d[-1] for d in docs)
    output={}
    for point in points:
        name=point['name']
        related=[entry for entry in docs if name in entry[4]]
        evidence=[]
        types=set()
        known_total=known_related=0
        emphasis=[]
        slides=[]
        excluded=False
        positive=False
        for doc,questions,signals,fragments,names,factor in docs:
            for q in questions:
                labels={aliases.get(n,n) for n in q.get('knowledge',[])}
                if q.get('score') is not None:
                    known_total+=q['score']*factor
                    if name in labels:
                        known_related+=q['score']*factor/max(len(labels),1)
                if name in labels:
                    positive=True
                    types.add(q['type'])
                    evidence.append({'document_id':doc['id'],'filename':doc['filename'],'year':q.get('year') or doc.get('year'),
                        'stem':q['stem'],'score':q.get('score'),'type':q['type'],'source':q['source'],
                        'fact':'confirmed_partial_material' if doc.get('confirmed') else 'unconfirmed_material','weight':factor})
            for item in [*signals,*fragments]:
                labels=[item['knowledge']] if isinstance(item.get('knowledge'),str) else item.get('knowledge',[])
                if name not in {aliases.get(n,n) for n in labels}:
                    continue
                evidence.append({'document_id':doc['id'],'filename':doc['filename'],'year':doc.get('year'),
                    'stem':item.get('text',item.get('knowledge','')),'score':None,'type':doc['kind'],'source':item['source'],
                    'fact':'raw_text_mention' if item.get('raw_mention') else 'confirmed_partial_material' if doc.get('confirmed') else 'unconfirmed_material','weight':factor})
                if doc['kind']=='teacher_focus':
                    if item.get('level')=='excluded':
                        excluded=True
                    else:
                        positive=True
                    emphasis.append({'explicit':1,'key':.7,'mention':.2,'excluded':0}.get(item.get('level'),.2)*factor)
                else:
                    positive=True
                if doc['kind']=='slides':
                    slides.append(factor)
        components={'F':sum(d[-1] for d in related)/total if total else None,
            'S':known_related/known_total if known_total else None,'T':min(len(types)/3,1) if types else None,
            'E':max(emphasis,default=0) if any(d[0]['kind']=='teacher_focus' for d in docs) else None,
            'P':max(slides,default=0) if any(d[0]['kind']=='slides' for d in docs) else None}
        coverage=sum(coefficients[k] for k,v in components.items() if v is not None)
        score=100*sum(coefficients[k]*v for k,v in components.items() if v is not None)/coverage if coverage and related else None
        if excluded and not positive:
            score=0
        output[point['id']]={'score':score,'coverage':coverage,'components':components,'evidence':evidence,
            'source_count':len(related),'priority':'资料存在冲突 · 待核对' if excluded and positive else '资料注明排除 · 待核对' if excluded else '暂无资料依据' if score is None else '资料试算 · 优先' if score>=70 else '资料试算 · 常规',
            'contributions':{k:100*coefficients[k]*v/coverage for k,v in components.items() if v is not None and coverage},
            'metric_labels':{'F':'资料知识点覆盖率','S':'已提取已知分值占比','T':'资料题型覆盖','E':'资料中的教师强调','P':'课件提及'},
            'limited':True,'basis':'available_materials'}
    return {'source_count':len(docs),'rows':output}
