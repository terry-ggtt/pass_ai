"""Synthetic browser community fixture; no actual student or university affiliation is asserted."""
import json
from uuid import uuid4
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import app
from app.db import SessionLocal
from app.models import User,UniversityIdentity,Document,MaterialGrant,CourseLink,now
from app.assets import store_blob
from pathlib import Path


def seed():
    """Create disposable verified accounts, fictional school/course and one discussion; return login inputs to test runner only."""
    result={};clients={}
    for role in ('a','b','operator'):
        client=TestClient(app);credentials={'email':f'campus-browser-community-{role}-{uuid4().hex[:8]}@example.com','password':'Community-browser-2026!'}
        response=client.post('/api/v1/auth/register',json=credentials);assert response.status_code==201
        identifier=response.json()['id'];login=client.post('/api/v1/auth/login',json=credentials).json();client.headers['X-CSRF-Token']=login['csrf']
        clients[role]=client;result[role]={**credentials,'user_id':identifier}
    with SessionLocal() as db:
        db.get(User,result['operator']['user_id']).is_admin=True;db.commit()
    school=clients['operator'].post('/api/v1/universities',json={'code':'COMMUNITY-'+uuid4().hex,'name':'社区浏览器大学（虚构）','type':'测试','region':'测试'}).json()
    for role in ('a','b'):
        clients[role].put('/api/v1/identity/binding',json={'university_id':school['id']})
        with SessionLocal() as db:
            row=db.scalar(select(UniversityIdentity).where(UniversityIdentity.user_id==result[role]['user_id']));row.state='verified';row.method='other';db.commit()
    course=clients['a'].post('/api/v1/shared-courses',json={'university_id':school['id'],'name':'线性代数社区验收','major':'计算机','teacher':'测试教师','semester':'2026秋'}).json()
    clients['b'].post('/api/v1/shared-courses/'+course['id']+'/join')
    result['course_id']=course['id']
    private=clients['a'].post('/api/v1/courses',json={'name':'社区自编资料'}).json()
    target=clients['b'].post('/api/v1/courses',json={'name':'社区资料备考项目'}).json()
    result['target_id']=target['id']
    with SessionLocal() as db:
        blob=store_blob(db,Path('/app/samples/calculus/calculus-2023.pdf').read_bytes(),'.pdf')
        doc=Document(course_id=private['id'],filename='社区自编测试卷.pdf',file_blob_id=blob.id,storage_key=uuid4().hex,
            sha256=blob.sha256,kind='paper',year=2023,confirmed=True,state='ready',pages=[{'page':1,'text':'函数导数；参考答案：B'}],
            extraction={'questions':[{'type':'choice','stem':'函数 x^2 的导数是？','score':5,'knowledge':['导数'],
                'source':{'page':1,'quote':'函数导数'},'options':{'A':'x','B':'2x'},'reference_answer':'B',
                'answer_source':{'page':1,'quote':'参考答案：B'}}]})
        db.add(doc);db.flush();db.add(CourseLink(course_id=private['id'],shared_course_id=course['id']))
        grant=MaterialGrant(document_id=doc.id,shared_course_id=course['id'],owner_id=result['a']['user_id'],active=True,status='approved',
            submitted_revision=1,reviewed_revision=1,reviewer_id=result['operator']['user_id'],reviewed_at=now(),upload_source='项目自编合成验收资料',license_note='仅用于本地验收',provenance_kind='student_notes')
        db.add(grant);db.commit();result['grant_id']=grant.id
    print(json.dumps(result))


if __name__=='__main__':seed()
