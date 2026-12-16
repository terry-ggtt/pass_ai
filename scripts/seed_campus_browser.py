"""Create only synthetic local-browser test accounts; never certify real students or seed guessed real school domains."""
from uuid import uuid4
import json
from fastapi.testclient import TestClient
from app.main import app
from app.db import SessionLocal
from app.models import User,UniversityIdentity
from sqlalchemy import select
from app.identity_service import cancel_pending,revoke_identity_grants


def seed():
    """Return throwaway account credentials and a fictional school for browser tests; operator role is set only through local DB access."""
    result={}
    for role in ('operator','a','b','unverified'):
        client=TestClient(app)
        credentials={'email':f'campus-browser-{role}-{uuid4().hex[:10]}@example.com','password':'Browser-campus-test-2026!'}
        response=client.post('/api/v1/auth/register',json=credentials)
        if response.status_code!=201:
            raise ValueError('Test account registration failed')
        if role=='operator':
            with SessionLocal() as db:
                db.get(User,response.json()['id']).is_admin=True
                db.commit()
            login=client.post('/api/v1/auth/login',json=credentials).json()
            client.headers['X-CSRF-Token']=login['csrf']
            response=client.post('/api/v1/universities',json={'code':'BROWSER-'+uuid4().hex,'name':'浏览器验收大学（虚构）','type':'测试学校','region':'本地测试'})
            if response.status_code!=201:
                raise ValueError('Test university initialization failed')
            result['university']=response.json()
        result[role]={**credentials,'user_id':client.get('/api/v1/auth/me').json()['id']} if role=='operator' else {**credentials,'user_id':response.json()['id']}
    print(json.dumps(result,ensure_ascii=True))


def cleanup(user_ids):
    """Retire only explicitly supplied synthetic browser accounts, revoking role/grants and deleting pending credential images."""
    with SessionLocal() as db:
        users=[db.get(User,identifier) for identifier in user_ids]
        if any(not user or not user.email.startswith('campus-browser-') or not user.email.endswith('@example.com') for user in users):
            raise ValueError('Refusing to retire non-fixture accounts')
        for user in users:
            user.is_admin=False
            cancel_pending(db,user.id)
            revoke_identity_grants(db,user.id)
            identity=db.scalar(select(UniversityIdentity).where(UniversityIdentity.user_id==user.id))
            if identity:
                identity.state='unverified'
        db.commit()
    print('Synthetic test roles retired')


if __name__=='__main__':
    import sys
    if '--cleanup' in sys.argv:
        cleanup(sys.argv[sys.argv.index('--cleanup')+1].split(','))
    else:
        seed()
