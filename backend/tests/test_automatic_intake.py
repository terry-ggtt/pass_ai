"""Automatic intake boundaries and real-file processing without external AI or implicit permissions."""
from datetime import datetime,timezone
from pathlib import Path
from fastapi.testclient import TestClient
from test_api import clients,drain
from test_campus import campus,bind_and_verify,setup_shared
from app.main import app
from app.course_options import current_semester
from app.material_classification import classify_material


def test_semester_boundaries_and_suggestions():
    """Check China-time year/semester boundaries and ambiguous course abbreviations without provider calls."""
    from app.course_names import name_options
    assert current_semester(datetime(2026,1,31,15,59,tzinfo=timezone.utc))=='2025秋'
    assert current_semester(datetime(2026,1,31,16,tzinfo=timezone.utc))=='2026春'
    assert current_semester(datetime(2026,7,31,16,tzinfo=timezone.utc))=='2026秋'
    assert name_options('计网')==['计算机网络']
    assert set(name_options('数据库'))=={'数据库系统概论','数据库原理'}


def test_classification_mixed_materials():
    """Prioritize explicit document titles/formats over embedded exercises; uncertain content remains other."""
    exercise=[{'page':1,'text':'简答题：解释数据库事务。'}]
    cases={'数据库试卷含答案.pdf':'paper','参考答案.docx':'reference_answer','教学课件.pptx':'slides',
           '考试重点.docx':'teacher_focus','数据库教材.pdf':'textbook'}
    for filename,kind in cases.items():
        assert classify_material(filename,exercise)['kind']==kind
    assert classify_material('scan.png',[{'page':1,'text':'会议安排'}])['kind']=='other'
    assert classify_material('scan.png',exercise)['kind']=='paper'


def test_real_upload_classification_and_manual_override(clients):
    """Parse actual PDF files, auto-classify by content/title, preserve manual types and protect private uploads."""
    a,b=clients
    course=a.post('/api/v1/courses',json={'name':'自动整理测试'}).json()
    assert course['semester']==current_semester()
    base='/api/v1/courses/'+course['id']
    data=Path('samples/calculus/calculus-2023.pdf').read_bytes()
    for name,kind in [('扫描资料.pdf',None),('参考答案.pdf','auto'),('教材.pdf','other')]:
        response=a.post(base+'/documents',files={'file':(name,data,'application/pdf')},data={} if kind is None else {'kind':kind})
        assert response.status_code==202,response.text
    drain()
    docs=a.get(base+'/documents').json()
    assert [d['kind'] for d in docs]==['paper','reference_answer','other']
    assert any(w.startswith('自动分类：') for w in docs[0]['warnings'])
    assert not any(w.startswith('自动分类：') for w in docs[2]['warnings'])
    assert b.get(base+'/documents').status_code==404
    edited=a.put(base+'/documents/'+docs[0]['id'],json={**docs[0],'kind':'textbook','expected_revision':docs[0]['revision'],'confirm':False})
    assert edited.status_code==200,edited.text
    drain()
    assert a.get(base+'/documents').json()[0]['kind']=='textbook'
    assert a.put(base,json={**course,'semester':'2024秋','exam_date':None}).json()['semester']=='2024秋'
    assert a.get('/api/v1/course-options/names?q=计网').json()['items'][0]['name']=='计算机网络'
    assert TestClient(app).get('/api/v1/course-options/names?q=计网').status_code==401


def test_shared_abbreviation_candidates_stay_scoped(campus):
    """Return verified same-campus candidates with full identity hints; suggestions never join/link or expose private course names."""
    operator,a,b,unverified,school=campus
    bind_and_verify(a,operator,school['id'])
    base,shared=setup_shared(a,school['id'])
    a.post('/api/v1/courses',json={'name':'只属于A的私人课程'})
    assert unverified.get('/api/v1/course-options/names?q=高数').json()['shared_courses']==[]
    bind_and_verify(b,operator,school['id'])
    result=b.get('/api/v1/course-options/names?q=高数').json()
    assert result['shared_courses'][0]['id']==shared['id']
    assert result['shared_courses'][0]['course_code']=='MATH-101'
    assert not result['shared_courses'][0]['joined']
    assert b.get('/api/v1/shared-courses?q=高数').json()[0]['id']==shared['id']
    assert b.get('/api/v1/course-options/names?q=只属于A').json()['shared_courses']==[]
    assert b.get(base).status_code==404
    assert unverified.get('/api/v1/shared-courses?q=高数').status_code==403
