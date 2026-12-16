"""Course-authorized retrieval. PostgreSQL owns text and publication, Qdrant stores coordinates."""
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
from time import perf_counter
from uuid import uuid5, NAMESPACE_URL
from sqlalchemy import select
from qdrant_client import QdrantClient, models as qm
from .config import settings
from .models import Document, Course
from .providers import embeddings
from .chunking import chunks, locations
from .ranking import rank


@lru_cache(maxsize=3)
def _client(url):
    return QdrantClient(url=url,timeout=30,check_compatibility=False)


def client():
    return _client(settings.qdrant_url)


def collection(strategy=None):
    identity = settings.embedding_provider+settings.embedding_model+str(settings.embedding_dim)
    if settings.embedding_revision:
        identity += ':'+settings.embedding_revision
    if (strategy or settings.chunk_strategy)=='structured':
        identity += ':parent-v1'
    return 'course_chunks_'+sha256(identity.encode()).hexdigest()[:12]


def scope(**values):
    return qm.Filter(must=[qm.FieldCondition(key=k,match=qm.MatchValue(value=v)) for k,v in values.items()])


def ensure_collection(q):
    name = collection()
    if not q.collection_exists(name):
        try:
            q.create_collection(name,vectors_config=qm.VectorParams(size=settings.embedding_dim,distance=qm.Distance.COSINE))
        except Exception:
            if not q.collection_exists(name):
                raise
        for field in ('owner_id','course_id','document_id','revision'):
            q.create_payload_index(name,field,qm.PayloadSchemaType.KEYWORD,wait=True)


def split(doc):
    return chunks(doc.pages,settings.chunk_strategy,256 if settings.embedding_provider=='local' else 1600,doc.extraction)


def index_document(document: Document, owner_id: str):
    """Reuse identical text vectors across revisions. Only delete observed older points, never newer ones."""
    q = client()
    ensure_collection(q)
    name = collection()
    fields = dict(owner_id=owner_id,course_id=document.course_id,document_id=document.id)
    offset = None
    old, vectors, current = [],{},{}
    while True:
        batch,offset = q.scroll(name,scroll_filter=scope(**fields),limit=128,offset=offset,
                                with_payload=True,with_vectors=True)
        for point in batch:
            rev = int(point.payload['revision'])
            if rev>document.revision:
                raise ValueError('新版本已开始索引，停止旧任务')
            digest = point.payload.get('digest')
            if digest:
                vectors[digest] = point.vector
            if rev<document.revision:
                old.append(point.id)
            else:
                current[point.id] = digest
        if offset is None:
            break
    work = []
    for part in split(document):
        ref = f'{document.id}:{document.revision}:{part.page}:{part.start}:{part.end}'
        key = str(uuid5(NAMESPACE_URL,ref))
        digest = sha256(part.text.encode()).hexdigest()
        payload = dict(**fields,revision=str(document.revision),page=part.page,start=part.start,end=part.end,
                       ref=ref,digest=digest,parent_start=part.parent_start,parent_end=part.parent_end)
        work.append((key,digest,part.text,payload))
    if not work:
        raise ValueError('没有可索引文字')
    created = 0
    for i in range(0,len(work),16):
        group = work[i:i+16]
        missing = {d:t for _,d,t,_ in group if d not in vectors}
        if missing:
            vectors.update(zip(missing,embeddings(document.course_id,list(missing.values())),strict=True))
            created += len(missing)
        points = [qm.PointStruct(id=key,vector=vectors[d],payload=p) for key,d,_,p in group if current.get(key)!=d]
        if points:
            q.upsert(name,points,wait=True)
    for i in range(0,len(old),256):
        q.delete(name,qm.PointIdsList(points=old[i:i+256]),wait=True)
    document.indexed_revision=document.revision
    return dict(children=len(work),embedded=created,reused=len(work)-created,expired=len(old),collection=name)


def resolve(corpus, sources, ranked, limit):
    """Restore each parent once, preserving separate page-local citations for continuation spans."""
    groups = defaultdict(dict)
    for (doc,*_),part in corpus.items():
        groups[doc,part.group][part.page] = part
    seen,results = set(),[]
    for key,score,details in ranked:
        doc = key[0]
        hit = corpus[key]
        source = sources[doc]
        if (doc,hit.group) in seen:
            continue
        seen.add((doc,hit.group))
        spans = sorted(groups[doc,hit.group].values(),key=lambda p:p.page!=hit.page)
        for span in spans:
            page = source['pages'][span.page]
            a,b = span.parent_start,span.parent_end
            text = page['text'][a:b]
            digest = sha256(''.join(text.split()).encode()).digest()
            if digest in seen:
                continue
            seen.add(digest)
            results.append({**source['meta'],'id':f'{source["prefix"]}:{span.page}:{a}:{b}',
                'page':span.page,'text':text,'score':score,'rank':len(results)+1,'ranking':details,
                'start':a,'end':b,'parent_id':source['prefix']+':'+hit.group,
                'matched':{'page':hit.page,'start':hit.start,'end':hit.end},**locations(page,a,b)})
            if len(results)>=limit:
                return results
    return results


def search(db, course, query: str, limit: int = 8, *, mode=None, trace=None) -> list[dict]:
    """Return current exact evidence. The caller authenticates the actor using course_owned."""
    from .study_automation import automatic_source
    started = perf_counter()
    mode = mode or settings.retrieval_mode
    trace = trace if trace is not None else {}
    trace.update(mode=mode,chunking=settings.chunk_strategy)
    if not query.strip() or limit<=0:
        return []
    def authorized():
        return select(Document).join(Course).where(
            Course.id==course.id,Course.owner_id==course.owner_id,Course.deleted.is_(False),
            Document.state=='ready',Document.indexed_revision==Document.revision).execution_options(populate_existing=True)
    docs = [doc for doc in db.scalars(authorized().order_by(Document.id)) if doc.confirmed or automatic_source(doc)]
    sources = {d.id:dict(pages={p['page']:p for p in d.pages},prefix=f'{d.id}:{d.revision}',
                         meta=dict(document_id=d.id,filename=d.filename,revision=d.revision)) for d in docs}
    corpus = {(d.id,*c.key):c for d in docs for c in split(d)}
    trace['scope_ms'] = round((perf_counter()-started)*1000,3)
    if not corpus:
        trace['reason'] = '没有当前可用的已确认资料'
        return []

    def dense():
        q = client()
        if not q.collection_exists(collection()):
            return []
        allowed = scope(owner_id=course.owner_id,course_id=course.id)
        allowed.should = [scope(document_id=d.id,revision=str(d.revision)) for d in docs]
        vector = embeddings(course.id,[query])[0]
        result = q.query_points(collection(),query=vector,limit=settings.retrieval_candidates,query_filter=allowed)
        return [((p['document_id'],p['page'],p['start'],p['end']),point.score)
                for point in result.points for p in [point.payload]
                if p['document_id'] in sources and str(sources[p['document_id']]['meta']['revision'])==p['revision']]

    ranked = rank(query,corpus,dense,mode,trace)
    after = perf_counter()
    candidates = {key[0] for key,_,_ in ranked}
    live = {(doc.id,doc.revision) for doc in db.scalars(authorized().where(Document.id.in_(candidates)))
            if doc.confirmed or automatic_source(doc)} if candidates else set()
    ranked = [x for x in ranked if (x[0][0],sources[x[0][0]]['meta']['revision']) in live]
    from .material_reference import check_references
    check_references(db,course)
    results = resolve(corpus,sources,ranked,limit)
    trace.update(parent_ms=round((perf_counter()-after)*1000,3),total_ms=round((perf_counter()-started)*1000,3))
    if not results:
        trace['reason'] = '当前资料中没有达到相关性要求的证据'
    return [{**r,'timings':dict(trace)} for r in results]


def remove_course(course_id: str):
    q = client()
    for name in (collection('fixed'),collection('structured')):
        if q.collection_exists(name):
            q.delete(name,qm.FilterSelector(filter=scope(course_id=course_id)),wait=True)
