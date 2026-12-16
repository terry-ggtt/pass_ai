"""Chinese BM25, rank-only fusion and optional local cross-encoder. No ORM sessions in workers."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from math import log1p
import re
from threading import Lock
from time import perf_counter
from unicodedata import normalize
from .config import settings

_POOL = ThreadPoolExecutor(max_workers=4,thread_name_prefix='retrieval')
_MODEL_LOCK = Lock()
WORD = re.compile(r'[\u3400-\u9fff]+|[a-z]+[a-z0-9_]*|\d+(?:\.\d+)?|[=+*/^∑∫≤≥]')


def tokens(text):
    for word in WORD.findall(normalize('NFKC',text).lower()):
        if '\u3400'<=word[0]<='\u9fff':
            yield from (word[i:i+2] for i in range(len(word)-1))
            yield from (ch for ch in word if ch not in '的了是和有为在与个吗及请对中下哪什么')
        else:
            yield word


@lru_cache(maxsize=8192)
def frequencies(text):
    return Counter(tokens(text))


def bm25(query, corpus, limit):
    terms = set(tokens(query))
    counts = {key:frequencies(item.text) for key,item in corpus.items()}
    lengths = {key:tf.total() for key,tf in counts.items()}
    n = len(lengths)
    avg = sum(lengths.values())/max(n,1) or 1
    df = Counter(t for tf in counts.values() for t in terms.intersection(tf))
    idf = {t:log1p((n-f+.5)/(f+.5)) for t,f in df.items()}
    scores = {}
    for key,tf in counts.items():
        norm = 1.5*(.25+.75*lengths[key]/avg)
        score = sum(idf[t]*tf[t]*2.5/(tf[t]+norm) for t in sorted(terms.intersection(tf)))
        if score:
            scores[key] = score
    return sorted(scores.items(),key=lambda x:(-x[1],x[0]))[:limit]


def rrf(channels, constant):
    fused = defaultdict(float)
    for ranked in channels.values():
        for rank,(key,_) in enumerate(ranked,1):
            fused[key] += 1/(constant+rank)
    return sorted(fused.items(),key=lambda pair:(-pair[1],pair[0]))


@lru_cache(maxsize=1)
def load_reranker(path, threads):
    if not path:
        raise ValueError('精排需要配置 PASSAI_RERANKER_PATH')
    try:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        torch.set_num_threads(threads)
        tokenizer = AutoTokenizer.from_pretrained(path,local_files_only=True,trust_remote_code=False)
        model = AutoModelForSequenceClassification.from_pretrained(
            path,local_files_only=True,trust_remote_code=False,use_safetensors=True).eval()
        return torch,tokenizer,model
    except (ImportError,OSError,RuntimeError) as exc:
        raise ValueError('本地精排模型或依赖不可用') from exc


def rerank(query, texts):
    with _MODEL_LOCK:
        torch,tokenizer,model = load_reranker(settings.reranker_path,settings.reranker_threads)
        with torch.inference_mode():
            values = []
            for i in range(0,len(texts),4):
                batch = texts[i:i+4]
                pairs = tokenizer([query]*len(batch),batch,padding=True,truncation=True,max_length=512,return_tensors='pt')
                logits = model(**pairs).logits
                if logits.shape[-1]!=1:
                    raise ValueError('精排模型需要输出单一相关性分数')
                values.extend(logits[:,0].sigmoid().tolist())
            return values


def rank(query, corpus, dense, mode, trace):
    """dense is a scoped I/O closure over immutable IDs. Only validated keys enter fusion."""
    def timed(name,fn):
        start = perf_counter()
        result = fn()
        trace[name+'_ms'] = round((perf_counter()-start)*1000,3)
        return result

    channels = {}
    if mode not in ('dense','bm25','hybrid','hybrid_rerank'):
        raise ValueError('未知检索策略')
    limit = settings.retrieval_candidates
    sparse = None
    if mode!='dense':
        sparse = _POOL.submit(timed,'bm25',lambda:bm25(query,corpus,limit))
    if mode!='bm25':
        channels['dense'] = [(key,s) for key,s in timed('dense',dense)
                             if key in corpus and s>=settings.dense_min_score]
    if sparse is not None:
        channels['bm25'] = sparse.result()
    fused = timed('rrf',lambda:rrf(channels,settings.rrf_k)) if len(channels)>1 else next(iter(channels.values()))
    details = defaultdict(dict)
    for name,items in channels.items():
        for i,(key,score) in enumerate(items,1):
            details[key][name] = {'rank':i,'score':score}
    if len(channels)>1:
        for i,(key,score) in enumerate(fused,1):
            details[key]['rrf'] = {'rank':i,'score':score}
    if mode=='hybrid_rerank' and fused:
        keys = [key for key,_ in fused[:settings.rerank_limit]]
        values = timed('rerank',lambda:rerank(query,[corpus[key].text for key in keys]))
        fused = sorted(((k,v) for k,v in zip(keys,values,strict=True) if v>=settings.rerank_min_score),
                       key=lambda pair:-pair[1])
        for i,(key,score) in enumerate(fused,1):
            details[key]['rerank'] = {'rank':i,'score':score}
    return [(key,s,details[key]) for key,s in fused]
