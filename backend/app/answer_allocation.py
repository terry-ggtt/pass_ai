"""Deterministic allocation of explicitly AI-reference scoring weights, never alteration of source scores."""
from decimal import Decimal,ROUND_HALF_UP


def allocate(points,total,fallback=()):
    """Return AI points summing to known total using point weights and largest remainders; unknown totals produce no invented marks; fallback supplies step labels only."""
    if total is None:
        return []
    source=[dict(p) for p in points] or [{'point':str(label),'score':1} for label in fallback if str(label).strip()]
    if not source:
        source=[{'point':'按正确解题过程与结论核对（AI参考）','score':1}]
    units=int((Decimal(str(total))*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
    weights=[max(Decimal(0),Decimal(str(p.get('score',0)))) for p in source]
    if not sum(weights):
        weights=[Decimal(1)]*len(source)
    raw=[Decimal(units)*w/sum(weights) for w in weights]
    allocated=[int(v) for v in raw]
    for i in sorted(range(len(source)),key=lambda i:(-(raw[i]-allocated[i]),i))[:units-sum(allocated)]:
        allocated[i]+=1
    return [{**point,'score':allocated[i]/100} for i,point in enumerate(source)]


def normalize(draft,question,kind):
    """Mutate generated draft's AI-reference rubric to question scores; kind separates original answers from newly drafted variants, preserving source score/leaf paths."""
    if kind=='variant':
        q=draft['question']
        from .assessment import nodes
        for item in nodes(q):
            if item.get('type')=='choice' and not item.get('children'):
                from .choice_answers import canonical
                item['reference_answer']=canonical(item.get('reference_answer'),item.get('options',{}))
            if not item.get('rubric'):
                raise ValueError('变式题缺少针对本题的评分点（含小问）')
            item['rubric']=allocate(item['rubric'],item.get('score'))
        return draft
    from .study_automation import leaf_entries
    from .choice_answers import canonical
    if question['type']=='choice' and not question.get('children'):
        draft['answer']=canonical(draft.get('answer') or draft.get('concise',''),question.get('options',{}))
    lookup={tuple(path):leaf for path,leaf in leaf_entries(question)}
    for part in draft.get('parts',[]):
        leaf=lookup.get(tuple(part['path']))
        if leaf is not None:
            if leaf['type']=='choice':part['answer']=canonical(part.get('answer',''),leaf.get('options',{}))
            part['rubric']=allocate(part.get('rubric',[]),leaf.get('score'),['解题步骤与结论'])
    if question.get('children') and draft.get('parts'):
        draft['full']='\n\n'.join(f'第 {".".join(str(i+1) for i in p["path"])} 小问\n{p["full"]}' for p in draft['parts'])
    elif draft.get('solution_steps'):
        draft['full']='\n\n'.join(f'{i+1}. {step}' for i,step in enumerate(draft['solution_steps']))
    draft['rubric']=allocate(draft.get('rubric',[]),question.get('score'),draft.get('structure',[]))
    return draft
