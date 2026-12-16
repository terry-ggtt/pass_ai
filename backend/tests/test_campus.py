"""Real PostgreSQL/Redis API acceptance for private identity, moderated sharing and immediate revocation."""
from datetime import timedelta
from pathlib import Path
from email.parser import BytesParser
from email import policy
import re
from uuid import uuid4
import pytest
from sqlalchemy import select
from test_api import account,drain
from app.db import SessionLocal
from app.models import User,Document,FileBlob,IdentityReview,UniversityIdentity,MaterialGrant,now
from app.config import settings
from app.identity_service import expire_reviews,cancel_pending,revoke_identity_grants
from app.assets import collect_unused


@pytest.fixture
def campus(tmp_path,monkeypatch):
    """Create isolated ordinary/operator users and an explicitly fictional campus; development mail is private filesystem only."""
    monkeypatch.setattr(settings,'ai_consent',False)
    monkeypatch.setattr(settings,'identity_storage',tmp_path/'credentials')
    monkeypatch.setattr(settings,'mail_mode','file')
    monkeypatch.setattr(settings,'mail_outbox',tmp_path/'mail')
    operator=account()
    with SessionLocal() as db:
        owner=db.get(User,operator.get('/api/v1/auth/me').json()['id'])
        owner.is_admin=True
        db.commit()
    clients=[account() for _ in range(3)]
    response=operator.post('/api/v1/universities',json={'code':'TEST-'+uuid4().hex,'name':'流程验收大学（虚构）','type':'测试本科','region':'测试地区'})
    assert response.status_code==201,response.text
    school=response.json()
    ids=[client.get('/api/v1/auth/me').json()['id'] for client in clients]
    operator_id=operator.get('/api/v1/auth/me').json()['id']
    yield operator,*clients,school
    with SessionLocal() as db:
        db.get(User,operator_id).is_admin=False
        for user_id in ids:
            cancel_pending(db,user_id)
            revoke_identity_grants(db,user_id)
            identity=db.scalar(select(UniversityIdentity).where(UniversityIdentity.user_id==user_id))
            if identity:
                identity.state='unverified'
        db.commit()


def bind_and_verify(client,operator,school_id):
    """Use a clearly synthetic image to exercise manual review; never assert an actual student's university affiliation."""
    assert client.put('/api/v1/identity/binding',json={'university_id':school_id}).status_code==200
    response=client.post('/api/v1/identity/credential',files={'file':('credential.png',Path('samples/calculus/ocr-notes.png').read_bytes(),'image/png')},data={'method':'student_card'})
    assert response.status_code==202,response.text
    review=response.json()
    assert 'file_key' not in review and 'destination' not in review
    assert operator.get('/api/v1/moderation/identities/'+review['id']+'/image').status_code==200
    with SessionLocal() as db:
        record=db.get(IdentityReview,review['id'])
        image=settings.identity_storage/record.file_key
        assert image.exists()
    response=operator.post('/api/v1/moderation/identities/'+review['id'],json={'decision':'verified'})
    assert response.status_code==200,response.text
    assert not image.exists()
    assert operator.get('/api/v1/moderation/identities/'+review['id']+'/image').status_code==404
    assert client.get('/api/v1/identity').json()['binding']['state']=='verified'


def approve(operator,grant_id):
    """Affirm all required human-review checks for test fixtures, returning the API result."""
    preview=operator.get('/api/v1/moderation/materials/'+grant_id+'/preview')
    assert preview.status_code==200
    result=operator.post('/api/v1/moderation/materials/'+grant_id,json={'decision':'approved','expected_revision':preview.json()['revision'],
        'course_match':True,'accurate':True,'no_private_information':True,'authorization':True,'duplicate_checked':True,'parsed_text_checked':True})
    assert result.status_code==200,result.text
    return result.json()


def setup_shared(a,school_id):
    """Create a private space plus a fully identified shared course and explicit source association."""
    private=a.post('/api/v1/courses',json={'name':'高等数学','major':'计算机','teacher':'测试教师','semester':'2026秋'}).json()
    result=a.post('/api/v1/shared-courses',json={'university_id':school_id,'name':'高等数学','course_code':'MATH-101',
        'major':'计算机','teacher':'测试教师','semester':'2026秋'})
    assert result.status_code==201,result.text
    shared=result.json()
    base='/api/v1/courses/'+private['id']
    assert a.put(base+'/shared-link',json={'shared_course_id':shared['id']}).status_code==200
    return base,shared


def share(a,base,document_id,shared_id):
    """Submit an explicit test-fixture license/source declaration for owner upload, returning its fresh grant UUID."""
    result=a.put(base+'/documents/'+document_id+'/sharing',json={'visibility':'university_course','shared_course_id':shared_id,
        'description':'自编大学高数测试题','upload_source':'项目自编测试样卷，非真实历年试卷','license_note':'测试作者授权本校课程成员复习使用','authorized':True})
    assert result.status_code==200,result.text
    return result.json()['grant_id']


def test_two_users_share_download_revoke_and_keep_personal_records_private(campus):
    """Exercise all ten requested acceptance steps plus moderation gating, independent upload IDs and old-link permanence."""
    operator,a,b,unverified,school=campus
    bind_and_verify(a,operator,school['id'])
    bind_and_verify(b,operator,school['id'])
    assert unverified.put('/api/v1/identity/binding',json={'university_id':school['id']}).status_code==200
    base,shared=setup_shared(a,school['id'])
    data=Path('samples/calculus/calculus-2023.pdf').read_bytes()
    uploads=[]
    for _ in range(2):
        response=a.post(base+'/documents',files={'file':('paper.pdf',data,'application/pdf')},data={'kind':'paper'})
        assert response.status_code==202,response.text
        uploads.append(response.json()['document_id'])
    assert uploads[0]!=uploads[1]
    drain()
    with SessionLocal() as db:
        assert db.get(Document,uploads[0]).file_blob_id==db.get(Document,uploads[1]).file_blob_id
    grant=share(a,base,uploads[0],shared['id'])
    url='/api/v1/shared-materials/'+grant
    assert b.get(url+'/download').status_code==404
    assert b.post('/api/v1/shared-courses/'+shared['id']+'/join',json={}).status_code==200
    assert b.get(url+'/preview').status_code==404  # pending moderation
    assert not b.get('/api/v1/shared-materials?status=pending').json()
    assert a.get('/api/v1/shared-materials?status=pending').json()[0]['id']==grant
    assert a.post('/api/v1/moderation/materials/'+grant,json={'decision':'approved'}).status_code==403
    assert operator.post('/api/v1/moderation/materials/'+grant,json={'decision':'approved'}).status_code==422
    approve(operator,grant)
    library=b.get('/api/v1/shared-materials',params={'university_id':school['id'],'shared_course_id':shared['id'],
        'semester':'2026秋','kind':'paper','status':'approved','q':'高数'})
    assert library.status_code==200,library.text
    assert library.json()[0]['id']==grant
    assert 'owner_id' not in library.json()[0] and 'document_id' not in library.json()[0]
    assert b.get(url+'/preview').json()['pages']
    download=b.get(url+'/download')
    assert download.status_code==200 and download.content==data
    assert 'no-store' in download.headers['cache-control']
    for path in ('documents','questions','wrong-questions','study-plan','analysis','jobs','sharing'):
        assert b.get(base+'/'+path).status_code==404,path
    assert b.get(base+'/documents/'+uploads[1]+'/download').status_code==404
    assert unverified.get('/api/v1/shared-materials').status_code==403
    assert unverified.get(url+'/preview').status_code==403
    assert unverified.post('/api/v1/shared-courses/'+shared['id']+'/join',json={}).status_code==403
    assert a.put(base+'/documents/'+uploads[0]+'/sharing',json={'visibility':'private','description':'已撤回'}).status_code==200
    assert b.get(url+'/download').status_code==404
    assert b.get(url+'/preview').status_code==404
    assert not b.get('/api/v1/shared-materials').json()
    new=share(a,base,uploads[0],shared['id'])
    assert new!=grant
    approve(operator,new)
    assert b.get(url+'/download').status_code==404  # old link never resurrects
    assert b.get('/api/v1/shared-materials/'+new+'/download').status_code==200
    bbase='/api/v1/courses/'+b.post('/api/v1/courses',json={'name':'B的独立备考空间'}).json()['id']
    bdoc=b.post(bbase+'/documents',files={'file':('my-paper.pdf',data,'application/pdf')},data={'kind':'paper'}).json()['document_id']
    drain()
    assert a.delete(base+'/documents/'+uploads[0]).status_code==200
    assert b.get('/api/v1/shared-materials/'+new+'/download').status_code==404
    assert a.get(base+'/documents/'+uploads[1]+'/download').content==data
    assert a.delete(base).status_code==202
    drain()
    with SessionLocal() as db:
        collect_unused(db)
        db.commit()
    assert b.get(bbase+'/documents/'+bdoc+'/download').content==data


def test_email_exact_domain_single_use_expiry_and_no_credential_leak(campus):
    """Exercise actual private dev-mail delivery, reviewed exact domains, one-time tokens and bounded invalid attempts."""
    operator,a,b,c,school=campus
    domain='campus-'+uuid4().hex[:12]+'.example.edu'
    assert a.post('/api/v1/universities',json={'code':'x','name':'伪造','type':'x','region':'x'}).status_code==403
    assert operator.post('/api/v1/universities/'+school['id']+'/domains',json={'domain':domain,
        'evidence_url':'https://example.edu/test-only-domain-policy'}).status_code==200
    for client in (a,b,c):
        assert client.put('/api/v1/identity/binding',json={'university_id':school['id']}).status_code==200
    assert a.post('/api/v1/identity/email',json={'email':'a@sub.'+domain}).status_code==422
    requested=a.post('/api/v1/identity/email',json={'email':'a@'+domain})
    assert requested.status_code==202,requested.text
    review_id=requested.json()['review_id']
    assert 'token' not in requested.text and 'a@' not in requested.text
    message=BytesParser(policy=policy.default).parsebytes((settings.mail_outbox/(review_id+'.eml')).read_bytes())
    token=re.search(r'[A-Za-z0-9_-]{43}',message.get_body().get_content()).group()
    assert b.post('/api/v1/identity/email/'+review_id+'/confirm',json={'token':token}).status_code==404
    assert a.post('/api/v1/identity/email/'+review_id+'/confirm',json={'token':token}).status_code==200
    assert not (settings.mail_outbox/(review_id+'.eml')).exists()
    assert a.post('/api/v1/identity/email/'+review_id+'/confirm',json={'token':token}).status_code==404
    with SessionLocal() as db:
        reviewed=db.get(IdentityReview,review_id)
        assert not reviewed.token_hash and not reviewed.destination and reviewed.file_key is None
    bad=b.post('/api/v1/identity/email',json={'email':'b@'+domain}).json()['review_id']
    for _ in range(5):
        assert b.post('/api/v1/identity/email/'+bad+'/confirm',json={'token':'incorrect'}).status_code==422
    assert b.get('/api/v1/identity').json()['binding']['state']=='rejected'
    assert operator.post('/api/v1/universities/'+school['id']+'/domains',json={'domain':domain,
        'evidence_url':'https://example.edu/test-only-domain-policy','active':False}).status_code==200
    assert a.get('/api/v1/identity').json()['binding']['state']=='unverified'
    assert a.get('/api/v1/shared-courses').status_code==403


def test_membership_university_change_and_pending_image_retention(campus):
    """University switching revokes historical grants; unresolved raw images expire and remain inaccessible to peers."""
    operator,a,b,c,school=campus
    bind_and_verify(a,operator,school['id'])
    bind_and_verify(b,operator,school['id'])
    base,shared=setup_shared(a,school['id'])
    doc=a.post(base+'/documents',files={'file':('paper.pdf',Path('samples/calculus/calculus-2024.pdf').read_bytes())},
        data={'kind':'paper'}).json()['document_id']
    drain()
    grant=share(a,base,doc,shared['id'])
    approve(operator,grant)
    assert b.post('/api/v1/shared-courses/'+shared['id']+'/join',json={}).status_code==200
    assert b.get('/api/v1/shared-materials/'+grant+'/download').status_code==200
    assert b.delete('/api/v1/shared-courses/'+shared['id']+'/membership').status_code==200
    assert b.get('/api/v1/shared-materials/'+grant+'/download').status_code==404
    other=operator.post('/api/v1/universities',json={'code':'TEST-'+uuid4().hex,'name':'另一测试高校（虚构）','type':'测试','region':'另一地区'}).json()
    assert a.put('/api/v1/identity/binding',json={'university_id':other['id']}).status_code==200
    assert b.post('/api/v1/shared-courses/'+shared['id']+'/join',json={}).status_code==200
    assert b.get('/api/v1/shared-materials/'+grant+'/download').status_code==404
    assert a.put('/api/v1/identity/binding',json={'university_id':school['id']}).status_code==200
    bind_and_verify(a,operator,school['id'])
    assert b.get('/api/v1/shared-materials/'+grant+'/download').status_code==404
    assert c.put('/api/v1/identity/binding',json={'university_id':school['id']}).status_code==200
    response=c.post('/api/v1/identity/credential',files={'file':('proof.png',Path('samples/calculus/ocr-notes.png').read_bytes())})
    assert response.status_code==202
    rid=response.json()['id']
    assert b.get('/api/v1/moderation/identities/'+rid+'/image').status_code==403
    with SessionLocal() as db:
        review=db.get(IdentityReview,rid)
        path=settings.identity_storage/review.file_key
        review.expires_at=now()-timedelta(seconds=1)
        db.commit()
        expire_reviews(db)
        db.commit()
        assert review.file_key is None and review.state=='rejected'
    assert not path.exists()
    assert operator.get('/api/v1/moderation/identities/'+rid+'/image').status_code==404


def test_source_correction_review_rejection_and_upload_scope(campus):
    """Editing approved source invalidates access; rejected/unauthorized sharing never exposes or destroys private uploads."""
    operator,a,b,c,school=campus
    bind_and_verify(a,operator,school['id'])
    bind_and_verify(b,operator,school['id'])
    base,shared=setup_shared(a,school['id'])
    assert b.post('/api/v1/shared-courses/'+shared['id']+'/join',json={}).status_code==200
    data=Path('samples/calculus/calculus-2025.pdf').read_bytes()
    response=a.post(base+'/documents',files={'file':('scope.pdf',data)},data={'kind':'paper','visibility':'university_course',
        'shared_course_id':shared['id'],'upload_source':'自编测试','license_note':'测试授权','authorized':'true'})
    assert response.status_code==202,response.text
    doc_id,grant=response.json()['document_id'],response.json()['grant_id']
    drain()
    approve(operator,grant)
    url='/api/v1/shared-materials/'+grant
    assert b.get(url+'/download').status_code==200
    doc=a.get(base+'/documents').json()[0]
    corrected=a.put(base+'/documents/'+doc_id,json={**doc,'expected_revision':doc['revision'],
        'extraction':doc['extraction'] or {},'confirm':False})
    assert corrected.status_code==200,corrected.text
    assert b.get(url+'/download').status_code==404
    with SessionLocal() as db:
        record=db.get(MaterialGrant,grant)
        assert record.status=='pending' and record.reviewed_revision is None
    stale=operator.post('/api/v1/moderation/materials/'+grant,json={'decision':'approved','expected_revision':doc['revision'],
        'course_match':True,'accurate':True,'no_private_information':True,'authorization':True,'duplicate_checked':True,'parsed_text_checked':True})
    assert stale.status_code==409
    rejected=operator.post('/api/v1/moderation/materials/'+grant,json={'decision':'rejected','expected_revision':doc['revision']+1,'reason':'课程内容不匹配，请核对'})
    assert rejected.status_code==200,rejected.text
    assert b.get(url+'/preview').status_code==404
    assert a.get(base+'/documents/'+doc_id+'/download').content==data
    assert a.get(base+'/sharing').json()['grants'][0]['rejection_reason']=='课程内容不匹配，请核对'
    assert a.put(base+'/documents/'+doc_id+'/sharing',json={'visibility':'public'}).status_code==422
    assert a.put(base+'/documents/'+doc_id+'/sharing',json={'visibility':'private','description':'保留私有'}).status_code==200
    assert operator.get('/api/v1/moderation/materials/'+grant+'/source').status_code==404
    private='/api/v1/courses/'+c.post('/api/v1/courses',json={'name':'未认证用户仍可备考'}).json()['id']
    assert c.post(private+'/documents',files={'file':('private.pdf',data)},data={'kind':'paper'}).status_code==202
    assert c.post(private+'/documents',files={'file':('denied.pdf',data)},data={'kind':'paper','visibility':'university_course',
        'shared_course_id':shared['id'],'authorized':'true','upload_source':'测试','license_note':'测试'}).status_code==403
    assert len(c.get(private+'/documents').json())==1
    drain()


def test_actual_smtp_delivery_to_local_sink(campus,monkeypatch):
    """Exercise smtplib over a real local SMTP connection; no mail goes to a real university or student."""
    import socket
    from aiosmtpd.controller import Controller
    operator,a,b,c,school=campus
    class Sink:
        """Capture only synthetic test deliveries in process memory."""
        def __init__(self):
            """Initialize the in-memory delivery list; no parameters or filesystem side effects."""
            self.messages=[]
        async def handle_DATA(self,server,session,envelope):
            """Record envelope from the local test server/session and return SMTP success without external delivery."""
            self.messages.append(envelope)
            return '250 Message accepted'
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    sink=Sink()
    controller=Controller(sink,hostname='127.0.0.1',port=port)
    controller.start()
    try:
        for key,value in {'mail_mode':'smtp','smtp_host':'127.0.0.1','smtp_port':port,'smtp_starttls':False,
            'smtp_user':'','smtp_password':'','smtp_sender':'passai@example.edu'}.items():
            monkeypatch.setattr(settings,key,value)
        mail_domain='mail-'+uuid4().hex[:12]+'.example.edu'
        address='synthetic-student@'+mail_domain
        assert operator.post('/api/v1/universities/'+school['id']+'/domains',json={'domain':mail_domain,
            'evidence_url':'https://example.edu/synthetic-test-only'}).status_code==200
        assert a.put('/api/v1/identity/binding',json={'university_id':school['id']}).status_code==200
        response=a.post('/api/v1/identity/email',json={'email':address})
        assert response.status_code==202,response.text
        assert len(sink.messages)==1 and sink.messages[0].rcpt_tos==[address]
        message=BytesParser(policy=policy.default).parsebytes(sink.messages[0].content)
        token=re.search(r'[A-Za-z0-9_-]{43}',message.get_body().get_content()).group()
        assert a.post('/api/v1/identity/email/'+response.json()['review_id']+'/confirm',json={'token':token}).status_code==200
    finally:
        controller.stop()


def test_identity_storage_must_not_be_in_public_directory(monkeypatch):
    """Reject a deployment path that would expose private student credentials through static frontend hosting."""
    from app.config import validate_private_paths
    monkeypatch.setattr(settings,'identity_storage',Path('frontend/dist/credentials'))
    with pytest.raises(ValueError,match='separate'):
        validate_private_paths()
