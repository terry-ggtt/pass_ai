"""Approved course-only projections, incremental vector index and live-authorized source retrieval."""
from copy import deepcopy
from hashlib import sha256
import json
from uuid import uuid5,NAMESPACE_URL
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from qdrant_client import models as qm
from .models import User,Course,SharedProjection,MaterialGrant,Document,SharedCourse,SharedAlias,SharedCorrection,MaterialUse,Job,now
from .campus_policy import readable,readable_grants,member
from .retrieval import client
from .providers import embeddings
from .config import settings
from .content import leaves

_maintenance_cursor=''


def embedding_version():
    """Return configured embedding identity; private and shared collections never share a namespace."""
    base = f'{settings.embedding_provider}:{settings.embedding_model}:{settings.embedding_dim}'
    if settings.embedding_revision:
        base += ':'+settings.embedding_revision
    return base if settings.chunk_strategy=='fixed' else base+':parent-v1'


def collection(version=None):
    """Return a distinct shared-only collection name for the current real embedding model."""
    return 'shared_chunks_'+sha256((version or embedding_version()).encode()).hexdigest()[:12]


def schedule_projection(db,grant,doc):
    """Idempotently create one projection/job for approved grant revision/model; caller owns the source course transaction."""
    from .jobs import enqueue
    projection=db.scalar(select(SharedProjection).where(SharedProjection.grant_id==grant.id,
        SharedProjection.revision==doc.revision,SharedProjection.embedding_version==embedding_version()))
    if projection:
        if projection.status=='failed':
            job=enqueue(db,doc.course_id,'shared_index',projection.id,{'revision':doc.revision,'grant_id':grant.id})
            projection.job_id=job.id
            projection.status='queued'
        return projection
    projection=SharedProjection(grant_id=grant.id,shared_course_id=grant.shared_course_id,revision=doc.revision,embedding_version=embedding_version())
    db.add(projection)
    db.flush()
    job=enqueue(db,doc.course_id,'shared_index',projection.id,{'revision':doc.revision,'grant_id':grant.id})
    projection.job_id=job.id
    return projection


def snapshot(grant,doc,course):
    """Copy only approved document content/declared provenance; exclude uploader's private questions, answers, mappings and study history."""
    return {'grant_id':grant.id,'shared_course_id':course.id,'revision':doc.revision,'filename':doc.filename,
        'sha256':doc.sha256,'kind':doc.kind,'year':doc.year,'teacher':course.teacher,'semester':course.semester,
        'syllabus_version':doc.syllabus_version,'trust':float(doc.trust),'complete':doc.complete,
        'total_score':float(doc.total_score) if doc.total_score is not None else None,
        'confirmed':doc.confirmed,'provenance_kind':grant.provenance_kind,'pages':deepcopy(doc.pages),
        'extraction':deepcopy(doc.extraction),'upload_source':grant.upload_source,'license_note':grant.license_note}


def index_projection(payload,projection_id,source_course_id):
    """Upsert deterministic source chunks from payload using real embeddings; source_course_id supplies provider budget scope."""
    q=client()
    if not q.collection_exists(collection()):
        q.create_collection(collection(),vectors_config=qm.VectorParams(size=settings.embedding_dim,distance=qm.Distance.COSINE))
        for key in ('shared_course_id','grant_id','projection_id'):
            q.create_payload_index(collection(),key,qm.PayloadSchemaType.KEYWORD,wait=True)
    size=256 if settings.embedding_provider=='local' else 1600
    from .chunking import chunks as split
    chunks=[(c.page,c.start,c.text) for c in split(payload['pages'],settings.chunk_strategy,size,payload.get('extraction'))]
    if not chunks:
        raise ValueError('共享资料没有可索引文字')
    for start in range(0,len(chunks),10):
        group=chunks[start:start+10]
        vectors=embeddings(source_course_id,[text for page,offset,text in group])
        points=[]
        for (page,offset,text),vector in zip(group,vectors):
            identity=f'shared:{projection_id}:{page}:{offset}'
            points.append(qm.PointStruct(id=str(uuid5(NAMESPACE_URL,identity)),vector=vector,payload={
                'projection_id':projection_id,'shared_course_id':payload['shared_course_id'],'grant_id':payload['grant_id'],
                'revision':payload['revision'],'page':page,'start':offset,'end':offset+len(text)}))
        q.upsert(collection(),points,wait=True)


def current_sources(db,user_id,course_ids):
    """Return only indexed current approved sources readable by user_id in each explicitly authorized course ID."""
    for course_id in course_ids:
        member(db,user_id,course_id)
    rows=db.execute(readable_grants(db,user_id).where(SharedCourse.id.in_(course_ids))).all()
    result=[]
    for grant,doc,course in rows:
        projection=db.scalar(select(SharedProjection).where(SharedProjection.grant_id==grant.id,
            SharedProjection.revision==doc.revision,SharedProjection.embedding_version==embedding_version(),SharedProjection.status=='indexed'))
        if projection:
            result.append(deepcopy(projection.payload))
    return result


def aliases(db,course_ids):
    """Return approved normalization maps limited to the supplied authorized course IDs."""
    result={identifier:{} for identifier in course_ids}
    for row in db.scalars(select(SharedAlias).where(SharedAlias.shared_course_id.in_(course_ids))):
        result[row.shared_course_id][row.alias]=row.canonical
    return result


def canonical_name(name,mapping):
    """Resolve a bounded alias chain; detect cycles rather than silently applying ambiguous labels."""
    seen=set()
    while name in mapping:
        if name in seen:
            raise ValueError('知识点别名形成循环')
        seen.add(name)
        name=mapping[name]
    return name


def normalized_sources(db,user_id,course_ids):
    """Return readable source snapshots with course-local accepted aliases applied; no personal alias dictionary is used."""
    sources=current_sources(db,user_id,course_ids)
    maps=aliases(db,course_ids)
    for source in sources:
        mapping=maps[source['shared_course_id']]
        questions=[]
        for root in source['extraction'].get('questions',[]):
            for question in leaves(root):
                question=deepcopy(question)
                from .figures import all_figures
                from .schemas import QuestionFigure
                for figure in all_figures(question):
                    if figure.get('origin')=='source':
                        figure['grant_id']=source['grant_id']
                        figure['preview']=QuestionFigure.model_validate(figure).preview
                question['knowledge']=sorted({canonical_name(name,mapping) for name in question.get('knowledge',[])})
                questions.append(question)
        source['extraction']['questions']=questions
        for signal in source['extraction'].get('signals',[]):
            signal['knowledge']=canonical_name(signal['knowledge'],mapping)
    return sources


def search_shared(db,user_id,course_id,query,limit=8):
    """Retrieve shared-only vectors, then reauthorize every hit against current PG grant/revision/membership before returning text."""
    member(db,user_id,course_id)
    rows=db.execute(readable_grants(db,user_id).where(SharedCourse.id==course_id)).all()
    if not rows:
        return []
    from .retrieval import resolve
    from .ranking import rank
    from .chunking import chunks
    projections = list(db.scalars(select(SharedProjection).join(MaterialGrant,MaterialGrant.id==SharedProjection.grant_id)
        .join(Document,Document.id==MaterialGrant.document_id).where(SharedProjection.grant_id.in_([g.id for g,d,c in rows]),
            SharedProjection.shared_course_id==course_id,SharedProjection.status=='indexed',
            SharedProjection.revision==Document.revision,SharedProjection.embedding_version==embedding_version())))
    sources,corpus = {},{}
    for projection in projections:
        payload = projection.payload
        prefix = f'shared:{projection.grant_id}:{projection.revision}'
        sources[projection.id] = dict(prefix=prefix,pages={p['page']:p for p in payload['pages']},
            meta=dict(grant_id=projection.grant_id,revision=projection.revision,
                      shared_course_id=course_id,filename=payload['filename']))
        for part in chunks(payload['pages'],settings.chunk_strategy,256 if settings.embedding_provider=='local' else 1600,payload.get('extraction')):
            corpus[projection.id,*part.key] = part
    if not corpus:
        return []

    def dense():
        q=client()
        if not q.collection_exists(collection()):
            return []
        budget=rows[0][1].course_id
        if settings.embedding_provider!='local':
            budget=db.scalar(select(Course.id).where(Course.owner_id==user_id,Course.deleted.is_(False)).order_by(Course.created_at).limit(1))
            if not budget:
                raise HTTPException(409,'远程语义检索需先创建个人课程，用于自己的模型调用额度')
        vector=embeddings(budget,[query])[0]
        points=q.query_points(collection(),query=vector,limit=settings.retrieval_candidates,query_filter=qm.Filter(must=[
            qm.FieldCondition(key='shared_course_id',match=qm.MatchValue(value=course_id)),
            qm.FieldCondition(key='projection_id',match=qm.MatchAny(any=list(sources)))])).points
        return [((p['projection_id'],p['page'],p['start'],p['end']),point.score)
                for point in points for p in [point.payload] if p['projection_id'] in sources and
                p['revision']==sources[p['projection_id']]['meta']['revision'] and
                p['grant_id']==sources[p['projection_id']]['meta']['grant_id']]

    trace = {'mode':settings.retrieval_mode}
    ranked = rank(query,corpus,dense,settings.retrieval_mode,trace)
    live = set(db.scalars(select(SharedProjection.id).join(MaterialGrant,MaterialGrant.id==SharedProjection.grant_id)
        .join(Document,Document.id==MaterialGrant.document_id).where(SharedProjection.id.in_(sources),
          SharedProjection.status=='indexed',SharedProjection.revision==Document.revision,
          MaterialGrant.id.in_(readable_grants(db,user_id).where(SharedCourse.id==course_id)
                               .with_only_columns(MaterialGrant.id,maintain_column_froms=True)))))
    hits = resolve(corpus,sources,[r for r in ranked if r[0][0] in live],limit)
    return [{**hit,'timings':trace} for hit in hits]


def shared_evidence(db,user_id,references,external=False):
    """Resolve authorized references for user_id; external AI generation additionally requires each source author's current processing consent."""
    result=[]
    for ref in references:
        grant,doc,course=readable(db,user_id,ref['grant_id'])
        if external and not db.get(User,grant.owner_id).preferences.get('ai_consent',False):
            raise HTTPException(409,'资料作者尚未授权外部 AI 处理，可先使用已确认题库练习')
        if doc.revision!=ref['revision']:
            raise HTTPException(409,'引用共享资料已更新，请重新选择练习')
        for page in doc.pages:
            result.append({'id':f'shared:{grant.id}:{doc.revision}:{page["page"]}','grant_id':grant.id,
                'revision':doc.revision,'filename':doc.filename,'page':page['page'],'text':page['text'][:1600]})
    return result[:20]


def record_use(db,user_id,grant):
    """Credit an authorized non-author use once per reader/upload/UTC day without exposing reader identity in contribution stats."""
    if user_id==grant.owner_id:
        return
    values={'id':str(uuid5(NAMESPACE_URL,f'{user_id}:{grant.document_id}:{now().date()}')),
        'actor_id':user_id,'document_id':grant.document_id,'day':now().date().isoformat(),'created_at':now()}
    db.execute(insert(MaterialUse).values(**values).on_conflict_do_nothing(index_elements=['actor_id','document_id','day']))


def maintain_shared(db):
    """Backfill missing approved projections and erase withdrawn projection content/vectors in bounded maintenance batches."""
    global _maintenance_cursor
    missing=select(SharedProjection.id).where(SharedProjection.grant_id==MaterialGrant.id,
        SharedProjection.revision==MaterialGrant.reviewed_revision,SharedProjection.embedding_version==embedding_version()).exists()
    grants=list(db.scalars(select(MaterialGrant).join(Document,Document.id==MaterialGrant.document_id).where(
        MaterialGrant.active.is_(True),MaterialGrant.status=='approved',~missing).order_by(Document.course_id,Document.id).limit(500)))
    for grant in grants:
        try:
            doc=db.get(Document,grant.document_id)
            db.scalar(select(Course).where(Course.id==doc.course_id).with_for_update())
            checked,doc,course=readable(db,grant.owner_id,grant.id)
        except HTTPException:
            continue
        schedule_projection(db,grant,doc)
    projections=list(db.scalars(select(SharedProjection).where(SharedProjection.status=='indexed',SharedProjection.id>_maintenance_cursor)
        .order_by(SharedProjection.id).limit(500)))
    _maintenance_cursor=projections[-1].id if len(projections)==500 else ''
    for projection in projections:
        grant=db.get(MaterialGrant,projection.grant_id)
        try:
            checked,doc,course=readable(db,grant.owner_id,grant.id)
            valid=doc.revision==projection.revision
        except HTTPException:
            valid=False
        if not valid:
            q=client()
            namespace=collection(projection.embedding_version)
            if q.collection_exists(namespace):
                q.delete(namespace,qm.FilterSelector(filter=qm.Filter(must=[
                    qm.FieldCondition(key='projection_id',match=qm.MatchValue(value=projection.id))])),wait=True)
            projection.payload={}
            projection.status='withdrawn'
