"""V1 student experience, actual-file example, privacy consent and deployment admission contracts."""
from uuid import uuid4
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_api import account,clients,drain
from app.main import app
from app.config import settings
from app.models import User,Job
from app.db import SessionLocal
from app.providers import request_model


def test_demo_is_private_idempotent_and_uses_actual_files(clients):
    """Two students get independent actual-file examples, real indexes, evidence and automatic objective grading without remote AI."""
    a,b=clients
    one=a.post('/api/v1/courses/demo',json={})
    assert one.status_code==201,one.text
    assert a.post('/api/v1/courses/demo',json={}).json()['id']==one.json()['id']
    two=b.post('/api/v1/courses/demo',json={})
    assert two.status_code==201 and one.json()['id']!=two.json()['id']
    base='/api/v1/courses/'+one.json()['id']
    assert b.get(base+'/documents').status_code==404
    drain()
    docs=a.get(base+'/documents').json()
    assert len(docs)==5 and all(d['state']=='ready' and d['confirmed'] for d in docs)
    assert a.get('/api/v1/demo/files/calculus-2024.pdf').content[:5]==b'%PDF-'
    assert a.get('/api/v1/demo/files/secret.env').status_code==404
    assert a.get(base+'/analysis').json()['payload']['sample_count']==3
    assert a.post(base+'/search',json={'query':'导数'}).json()
    point=next(p for p in a.get(base+'/knowledge').json() if p['name']=='导数的计算')
    exam=a.post(base+'/exams',json={'mode':'knowledge','knowledge_ids':[point['id']],'count':1,'minutes':10}).json()
    assert 'reference_answer' not in exam['items'][0]['content']
    assert a.put(base+'/exams/'+exam['id']+'/responses',json={'expected_version':0,'responses':{exam['items'][0]['id']:'A'}}).status_code==200
    assert a.post(base+'/exams/'+exam['id']+'/submit',json={}).status_code==202
    drain()
    assert a.get(base+'/wrong-questions').json()
    assert a.get('/api/v1/account/summary').json()['courses']==1
    assert not b.get('/api/v1/courses/'+two.json()['id']+'/wrong-questions').json()


def test_profile_consent_does_not_change_roles_or_leak_other_accounts(clients,monkeypatch):
    """Only allowed self-profile fields change; missing consent blocks external requests before network use."""
    a,b=clients
    result=a.put('/api/v1/account/profile',json={'display_name':'同学甲','ai_consent':False,'onboarding_done':True})
    assert result.status_code==200 and result.json()['preferences']['onboarding_done']
    assert a.put('/api/v1/account/profile',json={'is_admin':True}).status_code==422
    assert b.get('/api/v1/auth/me').json()['display_name']==''
    course=a.post('/api/v1/courses',json={'name':'未授权外发'}).json()
    monkeypatch.setattr(settings,'ai_consent',True)
    monkeypatch.setattr(settings,'api_key','test-not-a-real-key')
    with pytest.raises(ValueError,match='个人中心'):
        request_model(course['id'],'consent-test',{'model':'no-call'},'chat/completions')
    assert a.get('/api/v1/ops/status').status_code==403


def test_password_change_revokes_other_sessions_and_preserves_current():
    """Wrong/weak changes fail; verified password update removes other devices and makes the old password unusable."""
    credentials={'email':f'product-{uuid4().hex}@example.com','password':'Product-test-old-2026!'}
    a,b=TestClient(app),TestClient(app)
    assert a.post('/api/v1/auth/register',json=credentials).status_code==201
    for client in (a,b):
        login=client.post('/api/v1/auth/login',json=credentials).json()
        client.headers['X-CSRF-Token']=login['csrf']
    assert a.post('/api/v1/account/password',json={'current_password':'wrong','new_password':'Product-new-pass-2026!'}).status_code==400
    assert b.get('/api/v1/auth/me').status_code==200
    assert a.post('/api/v1/account/password',json={'current_password':credentials['password'],'new_password':'weak'}).status_code==422
    assert a.post('/api/v1/account/password',json={'current_password':credentials['password'],'new_password':'Product-new-pass-2026!'}).status_code==204
    assert a.get('/api/v1/auth/me').status_code==200 and b.get('/api/v1/auth/me').status_code==401
    assert b.post('/api/v1/auth/login',json=credentials).status_code==401
    assert b.post('/api/v1/auth/login',json={**credentials,'password':'Product-new-pass-2026!'}).status_code==200


def test_readiness_and_chunked_upload_admission(clients,monkeypatch):
    """Readiness reports real dependencies, normal users cannot inspect queues, and declared/chunked over-limit bodies are rejected before persistence."""
    a,b=clients
    assert a.get('/api/v1/ready').status_code==200
    monkeypatch.setattr(settings,'redis_url','redis://127.0.0.1:1/0')
    assert a.get('/api/v1/ready').status_code==503
    monkeypatch.undo()
    course=a.post('/api/v1/courses',json={'name':'上传限额'}).json()
    url='/api/v1/courses/'+course['id']+'/documents'
    assert a.post(url,content=b'x',headers={'Content-Length':str(40*1024*1024),'Content-Type':'application/octet-stream'}).status_code==413
    monkeypatch.setattr(settings,'max_upload_bytes',1024)
    pieces=[b'--passai-test\r\nContent-Disposition: form-data; name="file"; filename="large.pdf"\r\nContent-Type: application/pdf\r\n\r\n',
        *[b'x'*1024*1024 for _ in range(3)],b'\r\n--passai-test--\r\n']
    result=a.post(url,content=iter(pieces),headers={'Content-Type':'multipart/form-data; boundary=passai-test'})
    assert result.status_code==413,result.text
    assert a.get(url).json()==[]
