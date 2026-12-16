"""Run production indexing + search against disposable private courses. Labels stay outside retrieval."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean
from time import perf_counter
from math import ceil
from importlib.metadata import version, PackageNotFoundError
from app import retrieval as rag
from app.config import settings
from app.db import SessionLocal
from app.models import User, Course, Document, uid
from app.parsing import parse
from app.evaluation import rank_metrics

PLANS = {'baseline': ('fixed','dense'), 'A': ('fixed','hybrid'),
         'B': ('fixed','hybrid_rerank'), 'C': ('structured','hybrid_rerank'),
         'sparse': ('fixed','bm25'), 'structured': ('structured','hybrid')}


def summarize(rows):
    times = sorted(row['ms'] for row in rows)
    return {'n':len(rows), **{k:round(mean(r[k] for r in rows),5)
            for k in ('recall_at_k','precision_at_k','mrr_at_k','ndcg_at_k')},
            **{f'p{p}_ms':times[ceil(len(times)*p/100)-1] for p in (50,95)}}


def run(db, course, cases, k):
    rows = []
    for case in cases:
        started = perf_counter()
        trace={}
        hits = rag.search(db,course,case['query'],limit=8,trace=trace)
        ms = round((perf_counter()-started)*1000,2)
        pages = list(dict.fromkeys(str(h['page']) for h in hits))[:k]
        labels = case['relevance']
        row = dict(id=case['id'],pages=pages,ms=ms,trace=trace,**rank_metrics(pages,labels,k))
        rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--dataset',type=Path,default=Path('samples/evaluation/core/retrieval.json'))
    parser.add_argument('--ml',type=Path)
    parser.add_argument('--os',type=Path)
    parser.add_argument('--cache',type=Path)
    parser.add_argument('--plans',nargs='+',choices=list(PLANS),default=['baseline','A','B','C'])
    parser.add_argument('--split',choices=['dev','holdout'],default='dev')
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--status',choices=['pending','confirmed','synthetic'],default='pending')
    args = parser.parse_args()
    if settings.embedding_provider!='local':
        parser.error('Local BGE is required to keep private files offline')
    data = json.loads(args.dataset.read_text(encoding='utf8'))
    cases = [c for c in data['cases'] if c['split']==args.split and c['status']==args.status]
    if not cases or len({c['query'] for c in data['cases']})!=len(data['cases']):
        parser.error('empty subset or repeated query')
    from app.evaluation import validate_dataset
    validate_dataset(data)
    report = dict(config={'version':'retrieval-v1','rrf_k':settings.rrf_k,
                  'candidates':settings.retrieval_candidates,'rerank_limit':settings.rerank_limit,
                  'dense_min_score':settings.dense_min_score,'rerank_min_score':settings.rerank_min_score,
                  'reranker':Path(settings.reranker_path).name,'embedding_revision':settings.embedding_revision},
                  dataset=data['version'],sha256=sha256(args.dataset.read_bytes()).hexdigest(),
                  split=args.split,status=args.status,k=3,embedding=settings.embedding_model,
                  dim=settings.embedding_dim,parser={},plans={})
    for lib in ('qdrant-client','fastembed','transformers','torch','pymupdf'):
        try:
            report['config'][lib]=version(lib)
        except PackageNotFoundError:
            report['config'][lib]=None
    marker = Path(settings.embedding_local_path)/'PASSAI_REVISION'
    if marker.exists():
        report['config']['bge_snapshot']=marker.read_text(encoding='ascii').strip()
    report['config']['retrieval_sha256']=sha256(b''.join(Path('backend/app/'+p+'.py').read_bytes()
        for p in ['chunking','retrieval','ranking','providers'])).hexdigest()
    for name,source in data['sources'].items():
        relevant = [c for c in cases if c['course']==name]
        if not relevant:
            continue
        if 'pages' in source:
            pages = source['pages']
        else:
            path = getattr(args,name)
            if not path or sha256(path.read_bytes()).hexdigest()!=source['sha256']:
                parser.error('Provide matching source using --'+name)
            cache = args.cache / (source['sha256']+'.json') if args.cache else None
            if cache and cache.exists():
                pages = json.loads(cache.read_text(encoding='utf8'))
            else:
                pages = parse(path)[0]
                if cache:
                    cache.parent.mkdir(parents=True,exist_ok=True)
                    cache.write_text(json.dumps(pages,ensure_ascii=False),encoding='utf8')
        if not all(set(c['relevance'])<={str(p['page']) for p in pages} for c in relevant):
            parser.error('label outside source')
        report['parser'][name] = dict(pages=len(pages),text_sha256=sha256(
            json.dumps([(p['page'],p['text']) for p in pages],ensure_ascii=False).encode()).hexdigest())
        with SessionLocal() as db:
            user = User(email=uid()+'@example.invalid',password_hash='disabled')
            db.add(user)
            db.flush()
            course = Course(owner_id=user.id,name=name)
            db.add(course)
            db.flush()
            doc = Document(course_id=course.id,filename=source['name'],sha256=source.get('sha256','synthetic'),
                           kind='paper',confirmed=True,state='ready',storage_key=uid(),pages=pages)
            db.add(doc)
            db.flush()
            active = None
            try:
                for plan in args.plans:
                    chunking,mode = PLANS[plan]
                    if hasattr(settings,'retrieval_mode'):
                        settings.retrieval_mode = mode
                        settings.chunk_strategy = chunking
                    elif plan!='baseline':
                        raise RuntimeError('legacy code only supports baseline')
                    if active!=chunking:
                        rag.index_document(doc,user.id)
                        active = chunking
                    # Warm once per plan so model load is outside request latency.
                    from app.providers import _single_embedding
                    from app.ranking import frequencies
                    _single_embedding.cache_clear()
                    frequencies.cache_clear()
                    rag.search(db,course,'课程概念预热',limit=8)
                    rows = run(db,course,relevant,3)
                    report['plans'].setdefault(plan,dict(mode=mode,chunking=chunking,rows=[]))['rows'].extend(rows)
                    print(name,plan,summarize(rows),flush=True)
            finally:
                try:
                    rag.remove_course(course.id)
                finally:
                    db.rollback()
    for name,plan in report['plans'].items():
        plan['metrics'] = summarize(plan['rows'])
        print(name,plan['metrics'])
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')


if __name__=='__main__':
    main()
