"""Word ordering, partial OCR failure and durable source-bound course/tutor contracts."""
from io import BytesIO
from docx import Document
import pytest
from app.docx_blocks import read
from app.speed_courses import Outline,Lesson,LessonReview,ChatAnswer,check_citations
from test_api import clients,drain


def test_word_interleaves_table_and_paragraphs():
    """Keep merged chapter headings once and table rows between their surrounding paragraphs."""
    word=Document();word.add_paragraph('表前');t=word.add_table(rows=2,cols=3)
    t.cell(0,0).merge(t.cell(0,2)).text='第二章'
    for cell,text in zip(t.rows[1].cells,['理解','Cache映射','计算地址']):cell.text=text
    word.add_paragraph('表后');buf=BytesIO();word.save(buf)
    pages,warnings=read(buf.getvalue(),lambda data:'图片')
    text=pages[0]['text']
    assert text.index('表前')<text.index('Cache映射')<text.index('表后')
    assert text.count('第二章')==1 and '理解 | Cache映射 | 计算地址' in text
    assert pages[0]['layout']['blocks'][2]['location'].endswith('行2')


def test_bad_image_does_not_discard_text():
    """Preserve image location and surrounding text when the OCR callback fails."""
    from PIL import Image
    image=BytesIO();Image.new('RGB',(12,12),'white').save(image,format='PNG');image.seek(0)
    word=Document();word.add_paragraph('之前');word.add_picture(image);word.add_paragraph('之后')
    doc=BytesIO();word.save(doc)
    def fail(data):
        """Simulate unreadable image bytes; no external service is called."""
        raise ValueError('unreadable')
    pages,warnings=read(doc.getvalue(),fail)
    assert '之前' in pages[0]['text'] and '之后' in pages[0]['text']
    assert '图片待核对' in pages[0]['text'] and any('正文块' in w for w in warnings)


def test_fabricated_quote_rejected():
    """Reject a fabricated quote even if its identifier is valid."""
    with pytest.raises(ValueError):check_citations({'citations':[{'evidence_id':'x','quote':'假'}]},[{'id':'x','text':'真'}])


def test_quality_retry_changes_cache_identity_but_transport_retry_preserves_it():
    """Persist semantic failures and network failures; assert retries repair content without losing resumable cache identity."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.models import Base,User,Course
    from app.speed_courses import queue_work
    engine=create_engine('sqlite:///:memory:');Base.metadata.create_all(engine)
    with sessionmaker(engine,expire_on_commit=False)() as db:
        user=User(email='retry@example.com',password_hash='fixture');db.add(user);db.flush()
        course=Course(owner_id=user.id,name='retry');db.add(course);db.flush()
        payload={'action':'lesson','parent_id':'outline','topic_index':0,'fingerprint':'source'}
        first=queue_work(db,course.id,'speed_lesson','outline',payload)
        first.state='failed';first.error='课程核对未通过：余子式计算错误'
        first.result={'rejection':{'reason':first.error}};db.commit()
        retry=queue_work(db,course.id,'speed_lesson','outline',payload)
        assert retry.input['_course_attempt']!=first.input['_course_attempt']
        assert '余子式' in retry.input['_course_feedback']
        # Force the 15.625 ms Windows clock collision, even on high resolution hosts.
        retry.created_at=first.created_at
        retry.state='failed';retry.error='模型服务响应超时';db.commit()
        resume=queue_work(db,course.id,'speed_lesson','outline',payload)
        assert resume.input['_course_attempt']==retry.input['_course_attempt']
        assert resume.input['_course_feedback']==retry.input['_course_feedback']
        resume.created_at=first.created_at
        resume.state='failed';resume.error='课程来源引用无法定位，请重试生成';db.commit()
        corrected=queue_work(db,course.id,'speed_lesson','outline',payload)
        assert corrected.input['_course_attempt']!=resume.input['_course_attempt']
        assert '引用' in corrected.input['_course_feedback']
    engine.dispose()


def test_isolated_durable_course_flow(monkeypatch):
    """Exercise real persistence and fenced worker in isolated SQLite; PostgreSQL concurrency remains a separate integration test."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.models import Base,User,Course,Document as StoredDocument,Job
    from app.speed_courses import create,read as read_courses,process,Command
    engine=create_engine('sqlite:///:memory:');Base.metadata.create_all(engine)
    factory=sessionmaker(engine,expire_on_commit=False)
    monkeypatch.setattr('app.db.SessionLocal',factory)
    monkeypatch.setattr('app.document_tasks.admit_job',lambda db,user:None)
    chat_calls=[]
    def model(course_id,purpose,instruction,data,schema):
        """Return source-bound fixtures for a model call; reject leaked solution in default tutor context."""
        refs=[{'evidence_id':data['evidence'][0]['id'],'quote':'Cache'}]
        if schema is Outline:return Outline(topics=[{'title':'Cache','concept':'临时存放区','requirement':'理解','why_priority':'资料重点','task':'计算','citations':refs}],notice='非必考')
        if schema is Lesson:return Lesson(**{k:'内容' for k in ['concept','essentials','recognition','method','worked_example','pitfalls','self_check','practice','hints','solution']},citations=refs)
        if schema is LessonReview:return LessonReview(passed=True,reason='受控复核')
        assert 'solution' not in data['lesson']
        assert purpose=='speed-chat-v4'
        assert '问候、感谢、确认只需简短自然回应' in instruction
        assert '不主动复述课程' in instruction and '固定使用' in instruction
        assert 'retry_feedback是上次质量失败原因' not in instruction
        chat_calls.append(data)
        return ChatAnswer(answer='先检查单位',citations=refs)
    monkeypatch.setattr('app.speed_courses.structured',model)
    with factory() as db:
        user=User(email='local@example.com',password_hash='fixture');db.add(user);db.flush()
        course=Course(owner_id=user.id,name='本地验收');db.add(course);db.flush()
        doc=StoredDocument(course_id=course.id,filename='复习.docx',storage_key='fixture',sha256='fixture',kind='other',confirmed=True,state='ready',pages=[{'page':1,'text':'Cache'}]);db.add(doc);db.commit()
        uid,cid,did=user.id,course.id,doc.id
    parent=''
    for action in ('outline','lesson','chat'):
        with factory() as db:
            command=Command(action=action,document_ids=[did] if action=='outline' else [],parent_id=parent,message='解释概念' if action=='chat' else '')
            result=create(cid,command,db,uid)
            assert create(cid,command,db,uid)==result
            job=db.get(Job,result['job_id']);job.state='running';job.lease_token='test-lease';db.commit()
        process(result['job_id'],'test-lease')
        with factory() as db:
            job=db.get(Job,result['job_id']);assert job.state=='succeeded'
            parent=job.id
    with factory() as db:
        assert len(read_courses(cid,db,uid))==3
        lesson_id=db.get(Job,parent).input['parent_id']
    repeated=[]
    for turn in ('hello-1','hello-2'):
        with factory() as db:
            command=Command(action='chat',parent_id=lesson_id,message='你好',turn_id=turn)
            result=create(cid,command,db,uid)
            assert create(cid,command,db,uid)==result
            assert result['job_id'] not in repeated
            repeated.append(result['job_id'])
            job=db.get(Job,result['job_id']);job.state='running';job.lease_token='test-lease';db.commit()
        process(result['job_id'],'test-lease')
        with factory() as db:
            assert create(cid,command,db,uid)==result
    assert len(chat_calls)==3
    assert chat_calls[-1]['history'][-1]['question']=='你好'
    assert len(chat_calls[-1]['history'])==2
    assert chat_calls[-1]['generation_attempt']!=chat_calls[-2]['generation_attempt']
    with factory() as db:
        doc=db.get(StoredDocument,did);doc.revision+=1;db.commit()
        assert all(j['stale'] and not j['result'] for j in read_courses(cid,db,uid))
    engine.dispose()


def test_course_worker_chat_and_source_invalidation(clients,monkeypatch):
    """Use real API/queue with mocked models; verify scope, deduplication, course, tutor and stale-source gates."""
    from test_course_material_feedback import material
    from test_automatic_preparation import authorize
    from app.db import SessionLocal
    from app.models import Document as StoredDocument
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'速通课验收'}).json();base='/api/v1/courses/'+course['id']
    doc=material(a,base,'knowledge.pdf',[{'page':1,'text':'理解 Cache 映射，计算地址字段。','method':'manual'}],{},confirmed=True)
    authorize(a,monkeypatch)
    def model(course_id,purpose,instruction,data,schema):
        """Return bounded schema fixtures for supplied course call, and inspect tutor's hidden solution policy."""
        refs=[{'evidence_id':data['evidence'][0]['id'],'quote':'Cache'}]
        if schema is Outline:return Outline(topics=[{'title':'Cache地址拆分','concept':'CPU身边的存储区','requirement':'理解','why_priority':'资料要求','task':'计算地址','citations':refs}],notice='资料重点，不代表必考')
        if schema is Lesson:return Lesson(**{k:'讲解或练习' for k in ['concept','essentials','recognition','method','worked_example','pitfalls','self_check','practice','hints','solution']},citations=refs)
        if schema is LessonReview:return LessonReview(passed=True,reason='受控测试')
        assert schema is ChatAnswer and 'solution' not in data['lesson']
        return ChatAnswer(answer='先确认编址单位。',citations=refs)
    monkeypatch.setattr('app.speed_courses.structured',model)
    request={'action':'outline','document_ids':[doc['id']]}
    first=a.post(base+'/speed-courses',json=request);assert first.status_code==202,first.text
    assert a.post(base+'/speed-courses',json=request).json()==first.json()
    assert b.get(base+'/speed-courses').status_code==404
    drain();rows=a.get(base+'/speed-courses').json()
    outline=next(j for j in rows if j['kind']=='speed_outline');assert outline['state']=='succeeded',outline
    lessons=[j for j in rows if j['kind']=='speed_lesson']
    assert len(lessons)==1 and lessons[0]['topic_index']==0 and lessons[0]['state']=='succeeded'
    result=a.post(base+'/speed-courses',json={'action':'lesson','parent_id':outline['id'],'topic_index':0});assert result.status_code==202,result.text
    assert result.json()['job_id']==lessons[0]['id']
    drain();lesson=a.get(base+'/speed-courses').json()[0];assert lesson['state']=='succeeded',lesson
    assert a.post(base+'/speed-courses',json={'action':'chat','parent_id':lesson['id'],'message':'怎么开始？','selection':'地址拆分'}).status_code==202
    drain();chat=a.get(base+'/speed-courses').json()[0];assert chat['state']=='succeeded',chat
    with SessionLocal() as db:
        stored=db.get(StoredDocument,doc['id']);stored.revision+=1;db.commit()
    assert all(row['stale'] and row['result']=={} for row in a.get(base+'/speed-courses').json())
    assert a.post(base+'/speed-courses',json={'action':'chat','parent_id':lesson['id'],'message':'继续'}).status_code==422


def test_rejected_lesson_regenerates_with_feedback(clients,monkeypatch):
    """Run real queue and simulated model cache: reject first lesson, retry through generic API, publish corrected lesson."""
    from test_course_material_feedback import material
    from test_automatic_preparation import authorize
    import json
    a,_=clients;course=a.post('/api/v1/courses',json={'name':'重试缓存回归'}).json();base='/api/v1/courses/'+course['id']
    doc=material(a,base,'retry.pdf',[{'page':1,'text':'Cache','method':'manual'}],{},confirmed=True)
    authorize(a,monkeypatch);cache={};attempts=[]
    def model(course_id,purpose,instruction,data,schema):
        """Simulate gateway caching by full request; record distinct lesson attempts and return a correcting review."""
        key=json.dumps([purpose,data],sort_keys=True)
        if key in cache:return cache[key]
        refs=[{'evidence_id':data['evidence'][0]['id'],'quote':'Cache'}]
        if schema is Outline:result=Outline(topics=[{'title':'Cache','concept':'存储区','requirement':'理解','why_priority':'资料','task':'计算','citations':refs}],notice='目录')
        elif schema is Lesson:
            attempts.append(data)
            result=Lesson(**{k:('正确' if data['retry_feedback'] else '错误') for k in ['concept','essentials','recognition','method','worked_example','pitfalls','self_check','practice','hints','solution']},citations=refs)
        else:result=LessonReview(passed=data['lesson']['solution']=='正确',reason='例题计算错误，请重新计算')
        cache[key]=result;return result
    monkeypatch.setattr('app.speed_courses.structured',model)
    a.post(base+'/speed-courses',json={'action':'outline','document_ids':[doc['id']]});drain()
    failed=next(j for j in a.get(base+'/speed-courses').json() if j['kind']=='speed_lesson')
    assert failed['state']=='failed' and failed['result']['rejection']['draft']['solution']=='错误'
    retried=a.post(base+'/jobs/'+failed['id']+'/retry',json={});assert retried.status_code==202,retried.text
    drain();fixed=next(j for j in a.get(base+'/speed-courses').json() if j['id']==retried.json()['job_id'])
    assert fixed['state']=='succeeded' and fixed['result']['content']['solution']=='正确'
    assert len(attempts)==2 and attempts[0]['generation_attempt']!=attempts[1]['generation_attempt']
    assert '计算错误' in attempts[1]['retry_feedback']
