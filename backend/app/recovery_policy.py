"""One bounded recovery pass; unresolved originals never become a perpetual student to-do list."""
import unicodedata
from .schemas import ExamQuestion,Extraction


def compact(value):
    """Normalize source value for literal text containment only; mathematical operators and variable case are preserved."""
    return ''.join(unicodedata.normalize('NFKC',value).split())


def finalize(output,pages,discard=True):
    """Mutate extraction output using literal pages: promote fully valid candidates, deduplicate represented fragments, optionally drop unrecoverable active candidates with audit counts."""
    from .workflows import check_extraction
    from .content import leaves
    lookup={p['page']:compact(p['text']) for p in pages}
    pending=[]
    accepted=duplicates=0
    for issue in output.get('unresolved',[]):
        raw=issue['candidate']
        text=compact(raw.get('stem',''))
        known=[compact(q['stem']) for root in output.get('questions',[]) for q in [root,*leaves(root)] if q['source']['page']==issue['page']
            and not (raw.get('paper_label') and q.get('paper_label') and raw['paper_label']!=q['paper_label'])
            and not (raw.get('number') and q.get('number') and raw['number']!=q['number'])]
        if len(text)>=12 and any(text in existing for existing in known):
            duplicates+=1
            continue
        try:
            candidate=ExamQuestion.model_validate(raw)
            check_extraction(Extraction(questions=[candidate]),pages)
            if len(text)<12 or text not in lookup.get(candidate.source.page,''):
                raise ValueError('原文未提供完整题干')
            if any(compact(v) not in lookup.get(candidate.source.page,'') for v in candidate.options.values()):
                raise ValueError('原文选项不全')
            output.setdefault('questions',[]).append(candidate.model_dump())
            accepted+=1
        except ValueError:
            pending.append(issue)
    # Missing visual evidence remains repairable; do not silently discard an actual figure question.
    import re
    from .assessment import nodes
    visual_pending=[issue for issue in pending if any(
        re.search(r'如图|图示|下图|看图|图中|右图',node.get('stem','')) or
        any(m.get('kind')=='figure' for m in node.get('materials',[])) or node.get('figures')
        for node in nodes(issue['candidate']))]
    output['unresolved']=visual_pending if discard else pending
    summary=output.get('repair_summary',{})
    output['repair_summary']={**summary,'policy':'automatic-once-v1','local_accepted':summary.get('local_accepted',0)+accepted,
        'duplicates_removed':summary.get('duplicates_removed',0)+duplicates,
        'discarded':summary.get('discarded',0)+(len(pending)-len(visual_pending) if discard else 0),'remaining':len(visual_pending) if discard else len(pending),
        'status':'finished' if discard else 'automatic_pending'}
    if discard:
        output['warnings']=[w for w in output.get('warnings',[]) if not any(word in w for word in ('候选题待补全','保留供人工','请人工核对跨页'))]
        discarded=len(pending)-len(visual_pending)
        if discarded:
            output['warnings']=[*output['warnings'][:29],f'自动处理已结束，{discarded} 处无法从原文可靠恢复的片段已忽略；原文件仍保留。']
        if visual_pending:
            output['warnings']=[*output['warnings'][:29],f'{len(visual_pending)} 道带图题仍需补全配图，已保留在待补全题目中。']
    return output
