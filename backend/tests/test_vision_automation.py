"""Separate image consent, bounded rendering and automatic image-to-extraction recovery with source fencing."""
from pathlib import Path
from sqlalchemy import select
import pytest
from test_api import clients,drain
from test_course_material_feedback import material
from test_automatic_preparation import authorize
from app.config import settings
from app.schemas import Extraction
from app.db import SessionLocal
from app.models import Job,User


def test_image_calls_require_separate_current_consent(clients,monkeypatch):
    """Text consent never authorizes images implicitly; image consent is checked before any model request, with bounded real source JPEG rendering."""
    from app.providers import structured
    from app.vision_recovery import Transcript,image_for_page
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'独立图像授权'}).json()
    authorize(a,monkeypatch)
    image=image_for_page(Path('samples/calculus/calculus-2023.pdf'),1)
    assert image.startswith('data:image/jpeg;base64,') and len(image)<3*1024*1024
    calls=[]
    def request(course_id,purpose,body,validator=None):
        """Inspect only authorized image-message structure using synthetic output, without external network."""
        calls.append(body)
        result={'choices':[{'finish_reason':'stop','message':{'content':'{"page":1,"text":"自编试卷文本"}'}}]}
        if validator:
            validator(result)
        return result
    monkeypatch.setattr('app.providers.request_model',request)
    with pytest.raises(ValueError,match='授权'):
        structured(course['id'],'extract-vision-test','读取',{'page':1},Transcript,images=[image])
    assert calls==[]
    a.put('/api/v1/account/profile',json={'image_ai_consent':True})
    assert structured(course['id'],'extract-vision-test','读取',{'page':1},Transcript,images=[image]).page==1
    assert calls[0]['messages'][-1]['content'][1]['type']=='image_url'
    a.put('/api/v1/account/profile',json={'image_ai_consent':False})
    with pytest.raises(ValueError,match='授权'):
        structured(course['id'],'extract-vision-test','读取',{'page':1},Transcript,images=[image])
    assert len(calls)==1


def test_vision_recovers_original_pages_and_auto_publishes_without_manual_confirmation(clients,monkeypatch):
    """A separately authorized old OCR source gets a new fenced revision, bounded vision turns and automatically usable source-backed questions."""
    from app import vision_recovery,extraction_tasks
    from app.vision_recovery import Transcript
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'公式图像恢复'}).json()
    base='/api/v1/courses/'+course['id']
    bad={'type':'choice','stem':'乱码问题','source':{'page':1,'quote':'乱码'},'options':{}}
    doc=material(a,base,'paper.pdf',[{'page':1,'text':'乱码','method':'ocr'}],
        {'unresolved':[{'page':1,'stem':'乱码问题','reason':'OCR不完整','candidate':bad}]})
    authorize(a,monkeypatch,image=True)
    monkeypatch.setattr(settings,'llm_base','https://api.deepseek.com')
    monkeypatch.setattr(settings,'llm_model','deepseek-flash')
    seen=[]
    def read(course_id,path,page_number):
        """Simulate a source-image transcription; actual PDF image rendering is separately verified in the consent test."""
        seen.append(page_number)
        return Transcript(page=page_number,text='一加一等于多少？A. 一 B. 二。参考答案：B。')
    def extract(course_id,document):
        """Return a complete source-cited question after image recovery; no solution generation or manual confirmation is necessary."""
        assert document['pages'][0]['method']=='ai_vision'
        return Extraction(extractor_version='extract-v5',questions=[{'type':'choice','number':'1','stem':'一加一等于多少',
            'source':{'page':1,'quote':'一加一等于多少'},'options':{'A':'一','B':'二'},'reference_answer':'B',
            'answer_source':{'page':1,'quote':'参考答案：B'}}]).model_dump()
    monkeypatch.setattr(vision_recovery,'read_page',read)
    monkeypatch.setattr(extraction_tasks,'extract',extract)
    a.post(base+'/prepare',json={})
    drain()
    result=a.get(base+'/documents').json()[0]
    assert seen==[1] and result['revision']==doc['revision']+1
    assert result['pages'][0]['original_text']=='乱码' and result['pages'][0]['method']=='ai_vision'
    assert result['extraction']['vision_recovery']['completed']
    q=a.get(base+'/questions').json()[0]
    assert q['confirmed'] and q['content']['_verification']['human_confirmed'] is False
    assert a.get(base+'/preparation').json()['answered']==1
    a.post(base+'/prepare',json={})
    drain()
    assert seen==[1]


def test_course_deletion_cancels_image_and_automation_jobs_and_blocks_foreign_users(clients):
    """Delete only the selected owned course, cancel pending derived work and reject every stale link while leaving another course untouched."""
    from app.jobs import enqueue
    a,b=clients
    one=a.post('/api/v1/courses',json={'name':'同名课程'}).json()
    other=a.post('/api/v1/courses',json={'name':'同名课程'}).json()
    base='/api/v1/courses/'+one['id']
    with SessionLocal() as db:
        task=enqueue(db,one['id'],'study_sync',one['id'])
        task_id=task.id
        db.commit()
    assert b.delete(base).status_code==404
    assert a.delete(base).status_code==202
    with SessionLocal() as db:
        assert db.get(Job,task_id).state=='cancelled'
    assert a.get(base).status_code==404
    assert a.get('/api/v1/courses/'+other['id']).status_code==200
    assert all(c['id']!=one['id'] for c in a.get('/api/v1/courses').json())
    drain()
