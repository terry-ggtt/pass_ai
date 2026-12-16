"""Offline metrics and chronological replay; reference labels are never passed to predictors."""
from math import log2
from .shared_analysis import analyze_sources,normalized
from .schemas import Weights


def ratio(numerator,denominator):
    """Return fraction or None for an empty denominator, never turn missing evaluation data into a perfect score."""
    return numerator/denominator if denominator else None


def rank_metrics(predicted,relevance,k):
    """Score unique predicted names at cutoff k against independent held-out graded relevance labels."""
    predicted=list(dict.fromkeys(predicted))[:k]
    relevant={name for name,value in relevance.items() if value>0}
    dcg=sum((2**relevance.get(name,0)-1)/log2(i+2) for i,name in enumerate(predicted))
    ideal=sum((2**value-1)/log2(i+2) for i,value in enumerate(sorted(relevance.values(),reverse=True)[:k]))
    ranks=[i for i,name in enumerate(predicted,1) if name in relevant]
    return {'recall_at_k':ratio(len(ranks),len(relevant)), 'precision_at_k':ratio(len(ranks),k),
            'mrr_at_k':1/ranks[0] if ranks else 0.,'ndcg_at_k':ratio(dcg,ideal)}


def metrics(reference,predictions,pages,k=3):
    """Compare frozen predictions to reference by document/question ID; return seven metrics with explicit missing-data coverage."""
    expected={q['id']:q for q in reference['questions']}
    actual={q['id']:q for q in predictions.get('questions',[])}
    matched={key for key,q in actual.items() if key in expected and normalized(q['stem'])==normalized(expected[key]['stem'])}
    precision,recall=ratio(len(matched),len(actual)),ratio(len(matched),len(expected))
    maps=sum(set(actual[key].get('knowledge',[]))==set(expected[key]['knowledge']) for key in matched)
    answers=sum(normalized(actual[key].get('answer',''))==normalized(expected[key]['answer']) for key in matched)
    citations=predictions.get('citations',[])
    def supported(c):
        return (c.get('document_id') in pages and c.get('page') in pages[c['document_id']] and bool(c.get('quote'))
        and c['quote'] in pages[c['document_id']][c['page']] and c.get('question_id') in expected
        and c['document_id']==expected[c['question_id']]['document_id'] and c['page']==expected[c['question_id']]['page'])
    correct=sum(supported(c) for c in citations)
    variants=predictions.get('variants',[])
    # Independent adjudications, not a generator's self-reported quality bit.
    labels={v['id']:v for v in reference.get('variants',[])}
    valid=sum(v['id'] in labels and labels[v['id']]['valid'] is True and all(
        v.get(field)==labels[v['id']].get(field) for field in ('stem','answer','knowledge','source','page')) for v in variants)
    return {'extraction_precision':precision,'extraction_recall':recall,
        'extraction_f1':2*precision*recall/(precision+recall) if precision is not None and recall is not None and precision+recall else 0.,
        'knowledge_mapping_accuracy':ratio(maps,len(expected)),
        **rank_metrics(predictions.get('ranking',[]),reference.get('relevance',{}),k),
        'question_validity':ratio(valid,len(variants)),
        'answer_accuracy':ratio(answers,len(expected)),'cross_document_citation_accuracy':ratio(correct,len(citations)),
        'citation_coverage':ratio(len({c.get('question_id') for c in citations if supported(c)}),len(expected)),
        'duplicate_question_rate':ratio(len(variants)-len({normalized(v.get('stem','')) for v in variants}),len(variants)),
        'counts':{'reference_questions':len(expected),'predicted_questions':len(actual),'matched_questions':len(matched),'citations':len(citations),'variants':len(variants)},
        'warning':'精确答案指标只适用于可精确核对的固定样本；论述题需独立人工评分，不能据此宣称语义答案准确。'}


def backtest(sources,cutoff,holdout_year,relevance,k=3):
    """Analyze only documents dated <=cutoff and score against later holdout_year labels; undated/future sources are excluded."""
    if holdout_year<=cutoff:
        raise ValueError('留出年份必须晚于训练截止年份')
    training=[s for s in sources if s.get('year') is not None and s['year']<=cutoff]
    result=analyze_sources(training,{'exam_date':f'{cutoff}-12-31','teacher':'','syllabus_version':''},Weights())
    ranking=[r['name'] for r in result['rows'] if not r['excluded'] and r['score'] is not None]
    return {'cutoff':cutoff,'holdout_year':holdout_year,'training_manifest':result['manifest'],'ranking':ranking,
        **rank_metrics(ranking,relevance,k),'training_papers':result['sample_count'],
        'unstable':result['sample_count']<3,'warning':'历史时间切分；未注明年份的教师重点不参与回测，防止未来信息泄漏。'}


def validate_dataset(data):
    """Reject duplicate IDs/queries and undocumented review promotion."""
    seen,queries=set(),set()
    for case in data['cases']:
        query=normalized(case['query'])
        if not query or query in queries or case['id'] in seen:
            raise ValueError('duplicate/empty case or cross-split query')
        seen.add(case['id'])
        queries.add(query)
        if case['split'] not in ('dev','holdout') or case['status'] not in ('pending','confirmed','synthetic'):
            raise ValueError('invalid split/status')
        if case['status']=='confirmed' and not all(case.get(k) for k in ('reviewer','reviewed_at','rationale')):
            raise ValueError('missing review provenance')
        if ('pages' in data['sources'][case['course']]) != (case['status']=='synthetic'):
            raise ValueError('synthetic and external sources must stay separate')
        if not case['relevance'] or any(type(v)!=int or not 1<=v<=3 for v in case['relevance'].values()):
            raise ValueError('expected positive graded page labels')
