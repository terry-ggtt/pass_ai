"""Real PostgreSQL integration of school/course boundaries, ratings, moderation and reference revocation."""
from pathlib import Path
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import select,func
from test_campus import campus,bind_and_verify,setup_shared,share,approve
from test_api import drain
from app.db import SessionLocal
from app.models import MaterialRating,Document,MaterialReference,CommunityReply,CommunityLike,Job


def test_community_rating_reference_isolation(campus,monkeypatch):
    """Exercise three students across two schools/multiple courses with real authentication and uniqueness constraints."""
    operator,a,b,other,school=campus
    second=operator.post('/api/v1/universities',json={'code':'COMM-'+uuid4().hex,'name':'社区隔离大学（虚构）','type':'测试','region':'测试'}).json()
    for client in (a,b):bind_and_verify(client,operator,school['id'])
    bind_and_verify(other,operator,second['id'])
    base,shared=setup_shared(a,school['id']);_,foreign=setup_shared(other,second['id'])
    assert b.get('/api/v1/shared-courses/'+shared['id']+'/posts').status_code==403
    assert b.post('/api/v1/shared-courses/'+shared['id']+'/join').status_code==200
    own_other=a.post('/api/v1/shared-courses',json={'university_id':school['id'],'name':'概率论','major':'计算机','teacher':'另一教师','semester':'2026秋'}).json()
    url='/api/v1/shared-courses/'+shared['id']+'/posts'
    command={'title':'线代复习经验','body':'优先整理历年题中的解题条件。','kind':'experience'}
    post=a.post(url,json=command);assert post.status_code==201,post.text
    pid=post.json()['id'];purl='/api/v1/community/posts/'+pid
    assert other.get(url).status_code==403
    assert other.get(purl).status_code==403
    assert a.get('/api/v1/shared-courses/'+own_other['id']+'/posts').json()==[]
    assert b.put(purl,json=command).status_code==403
    assert b.delete(purl).status_code==403
    assert a.put(purl,json={**command,'title':'已修订经验'}).status_code==200
    reply=b.post(purl+'/replies',json={'body':'请问如何安排时间？'}).json()
    child=a.post(purl+'/replies',json={'body':'先做一套原题。','parent_id':reply['id']});assert child.status_code==201
    assert a.put('/api/v1/community/replies/'+reply['id'],json={'body':'越权'}).status_code==403
    assert b.put('/api/v1/community/replies/'+reply['id'],json={'body':'修改后的评论'}).status_code==200
    assert b.delete('/api/v1/community/replies/'+reply['id']).status_code==200
    detail=a.get(purl).json();assert detail['replies']==1 and detail['comments'][0]['body']==''
    for _ in range(2):assert b.put(purl+'/like',json={}).status_code==200
    assert a.get(purl).json()['likes']==1
    assert a.get(url+'?sort=hot').json()[0]['id']==pid
    report=b.post('/api/v1/community/reports',json={'target_type':'post','target_id':pid,'reason':'测试举报'}).json()
    assert b.get('/api/v1/moderation/community-reports').status_code==403
    assert operator.post('/api/v1/moderation/community-reports/'+report['id'],json={'action':'dismiss','note':'测试内容无违规'}).status_code==200
    flagged=a.post(url,json={**command,'kind':'discussion'}).json()['id']
    flagged_report=b.post('/api/v1/community/reports',json={'target_type':'post','target_id':flagged,'reason':'合成违规测试'}).json()['id']
    assert operator.post('/api/v1/moderation/community-reports/'+flagged_report,json={'action':'remove','note':'验收移除入口'}).status_code==200
    assert a.get('/api/v1/community/posts/'+flagged).status_code==404
    assert a.delete(purl).status_code==200
    assert b.get(purl).status_code==404
    assert b.post(purl+'/replies',json={'body':'不应成功'}).status_code==404
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(CommunityLike).where(CommunityLike.post_id==pid))==0
        assert not any(not r.deleted or r.body for r in db.scalars(select(CommunityReply).where(CommunityReply.post_id==pid)))
    # Use existing ingestion/review path; source bytes are deduplicated by FileBlob.
    upload=a.post(base+'/documents',files={'file':('community.pdf',Path('samples/calculus/calculus-2023.pdf').read_bytes(),'application/pdf')},data={'kind':'paper'})
    assert upload.status_code==202,upload.text
    docid=upload.json()['document_id'];drain()
    doc=next(d for d in a.get(base+'/documents').json() if d['id']==docid)
    question={'type':'choice','stem':'函数 x^2 的导数是？','score':5,'knowledge':['导数的计算'],
        'source':{'page':1,'quote':'导数'},'options':{'A':'x','B':'2x'},'reference_answer':'B',
        'answer_source':{'page':1,'quote':'参考答案：B'},'rubric':[],'children':[]}
    confirmed=a.put(base+'/documents/'+docid,json={**doc,'expected_revision':doc['revision'],
        'extraction':{'questions':[question]},'complete':True,'total_score':5,'confirm':True})
    assert confirmed.status_code==200,confirmed.text
    drain()
    grant=share(a,base,docid,shared['id']);approve(operator,grant)
    murl='/api/v1/shared-materials/'+grant
    recommendation=b.post(url,json={**command,'kind':'recommendation','grant_id':grant}).json()
    assert recommendation['material']['id']==grant
    assert a.post('/api/v1/shared-courses/'+own_other['id']+'/posts',json={**command,'grant_id':grant}).status_code==422
    assert other.put(murl+'/rating',json={'value':2}).status_code==404
    assert a.put(murl+'/rating',json={'value':2}).json()['ratings']['total']==0
    for _ in range(3):assert b.put(murl+'/rating',json={'value':2}).json()['ratings']['hang']==1
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(lambda _:b.put(murl+'/rating',json={'value':2}),range(8)))
    assert all(r.status_code==200 and r.json()['ratings']['hang']==1 for r in results)
    changed=b.put(murl+'/rating',json={'value':0}).json();assert changed['ratings']=={'hang':0,'normal':0,'poor':1,'total':1}
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(MaterialRating).where(MaterialRating.document_id==docid))==2
    for order in ('recommended','rating','latest','semester','uses'):
        result=b.get('/api/v1/shared-materials',params={'shared_course_id':shared['id'],'sort':order})
        assert result.status_code==200,result.text
        assert result.json()[0]['my_rating']==0
    destination=b.post('/api/v1/courses',json={'name':'引用备考项目'}).json()['id']
    imported=b.post(murl+'/reference',json={'course_id':destination});assert imported.status_code==201,imported.text
    assert b.post(murl+'/reference',json={'course_id':destination}).json()['already_added']
    assert a.post(murl+'/reference',json={'course_id':destination}).status_code==404
    durl='/api/v1/courses/'+destination
    assert b.get(durl+'/documents').status_code==200
    drain()
    imported_questions=b.get(durl+'/questions').json()
    assert len(imported_questions)==1 and imported_questions[0]['confirmed']
    assert imported_questions[0]['content']['reference_answer']=='B'
    analysis=b.post(durl+'/analysis',json={})
    assert analysis.status_code==200,analysis.text
    assert analysis.json()['payload']['sample_count']==1
    with SessionLocal() as db:
        projection=db.get(Document,imported.json()['document_id']);source=db.get(Document,docid)
        assert projection.file_blob_id==source.file_blob_id and projection.storage_key!=source.storage_key
    assert b.put(durl+'/documents/'+imported.json()['document_id']+'/sharing',json={'visibility':'private'}).status_code==403
    own_upload=b.post(durl+'/documents',files={'file':('owned.pdf',Path('samples/calculus/calculus-2023.pdf').read_bytes(),'application/pdf')},data={'kind':'paper'})
    assert own_upload.status_code==202
    drain()
    assert a.put(base+'/documents/'+docid+'/sharing',json={'visibility':'private'}).status_code==200
    assert b.get(murl+'/preview').status_code==404
    assert b.get('/api/v1/community/posts/'+recommendation['id']).json()['material_unavailable']
    assert b.put(murl+'/rating',json={'value':2}).status_code==404
    for path in ('/documents','/questions','/analysis','/jobs'):
        assert b.get(durl+path).status_code==403,path
    assert b.get(durl+'/material-references').json()[0]['available'] is False
    assert a.post(durl+'/recover-owned-originals',json={}).status_code==404
    recovered=b.post(durl+'/recover-owned-originals',json={})
    assert recovered.status_code==200,recovered.text
    assert recovered.json()['documents']==1
    newbase='/api/v1/courses/'+recovered.json()['course_id']
    assert b.post(durl+'/recover-owned-originals',json={}).json()['course_id']==recovered.json()['course_id']
    assert b.get(durl+'/documents').status_code==403
    from app.config import settings
    from app import vision_recovery
    from app.models import User
    monkeypatch.setattr(settings,'ai_consent',True)
    monkeypatch.setattr(settings,'api_key','synthetic-not-a-key')
    with SessionLocal() as db:
        owner=db.get(User,b.get('/api/v1/auth/me').json()['id'])
        owner.preferences={**owner.preferences,'ai_consent':True,'image_ai_consent':True}
        db.commit()
    def forbid_vision(*args,**kwargs):
        """Reject any vision scheduling with arbitrary queue arguments; local recovery must bypass it."""
        raise AssertionError('Recovery must not schedule external image processing')
    monkeypatch.setattr(vision_recovery,'queue',forbid_vision)
    drain()
    originals=b.get(newbase+'/documents').json()
    assert len(originals)==1 and originals[0]['filename']=='owned.pdf'
    assert originals[0]['pages'] and not originals[0]['extraction'].get('questions')
    assert b.get(newbase+'/questions').json()==[]
    assert b.get(newbase+'/material-references').json()==[]
    assert b.post(newbase+'/recover-owned-originals',json={}).status_code==409
    with SessionLocal() as db:
        jobs=list(db.scalars(select(Job).where(Job.course_id==recovered.json()['course_id'])))
        assert jobs and all(j.kind=='parse' and j.input['local_only'] and j.state=='succeeded' for j in jobs)
