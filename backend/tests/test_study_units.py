"""Cross-subject organization, conserved source marks, revision fences and real owner API flow."""
from copy import deepcopy
import pytest
from app.study_units import propose,summarize
from test_api import clients


@pytest.mark.parametrize('names,stems',[
    (['特征值','特征向量'],['求给定矩阵的特征值并分析特征向量','求另一矩阵的特征向量与特征值']),
    (['激励因素','保健因素'],['分析企业薪酬案例中的因素','比较晋升与工作环境的作用']),
    (['需求弹性','价格变化'],['解释某商品价格调整后的需求','分析另一商品的降价策略']),
    (['请求权基础','构成要件'],['分析甲乙交易中的请求依据','分析合同案例的责任构成']),
    (['叙事视角','人物塑造'],['分析小说中的叙述者与人物','比较作品中的视角和人物形象']),
])
def test_subject_neutral_cooccurrence(names,stems):
    """Group stable co-assessed labels across five disciplines without any mathematics keyword or paid model dependency."""
    points=[{'id':str(i),'name':name,'aliases':[]} for i,name in enumerate(names)]
    questions=[{'content':{'type':'short','stem':stem,'knowledge':names}} for stem in stems]
    units=propose(points,questions)
    assert len(units)==1 and set(units[0]['knowledge_ids'])=={'0','1'}
    assert len(points)==2 and points[0]['name']==names[0]
    # Uploading the identical problem twice cannot supply two independent support examples.
    assert len(propose(points,[questions[0],deepcopy(questions[0])]))==2


def test_composite_union_roles_unknown_marks_and_duplicate_sources():
    """Preserve actual children/conditions, union repeated uploads and never divide parent's marks across concepts or unknown children."""
    points=[{'id':'a','name':'理论比较','aliases':[]},{'id':'b','name':'案例应用','aliases':[]}]
    units=[{'id':'u','knowledge_ids':['a','b']}]
    content={'stem':'请结合给定企业背景回答','score':15,'children':[
        {'stem':'比较两种理论','type':'short','score':5,'knowledge':['理论比较','案例应用']},
        {'stem':'提出方案','type':'essay','score':None,'knowledge':['案例应用']} ]}
    questions=[{'id':'q1','document_id':'d1','content':content,'confirmed':True},
        {'id':'q2','document_id':'d2','content':deepcopy(content),'confirmed':True}]
    docs=[{'id':'d1','revision':1,'filename':'管理2024.pdf','sha256':'same','year':2024},
        {'id':'d2','revision':1,'filename':'副本.pdf','sha256':'same','year':2024}]
    result=summarize(units,points,questions,docs,[])[0]
    assert result['question_count']==2 and result['paper_count']==1
    assert result['known_coverage_score']==5 and result['unknown_score_count']==1
    assert result['evidence'][0]['path']==[0] and result['evidence'][0]['parent_context']==content['stem']
    assert result['evidence'][1]['root_score']==15 and result['evidence'][1]['score'] is None
    split=[{'id':'u1','knowledge_ids':['a']},{'id':'u2','knowledge_ids':['b']}]
    result=summarize(split,points,questions[:1],docs,[])
    assert all(u['shared_score_count']==1 for u in result)
    mapping={'question_id':'q1','path':[0],'source_revision':1,'roles':{'a':'prerequisite','b':'primary'}}
    result=summarize(split,points,questions[:1],docs,[mapping])
    assert result[0]['question_count']==0 and result[0]['known_coverage_score']==0
    assert result[0]['evidence'][0]['directly_assessed'] is False
    assert result[1]['question_count']==2 and result[1]['shared_score_count']==0
    mapping['source_revision']=2
    assert summarize(split,points,questions[:1],docs,[mapping])[0]['question_count']==1


def test_no_transitive_hub_merge():
    """A broadly used bridge concept cannot transitively merge every neighboring concept into one unit."""
    points=[{'id':key,'name':key,'aliases':[]} for key in 'abc']
    questions=[{'content':{'stem':str(i),'type':'short','knowledge':labels}} for i,labels in enumerate([['a','b'],['a','b'],['b','c'],['b','c']])]
    assert len(propose(points,questions))==3


@pytest.mark.parametrize('names',[
    ['行列式','行列式计算','行列式的性质'],
    ['需求弹性','需求弹性的计算','需求弹性应用'],
    ['请求权基础','请求权基础的识别','请求权基础分析'],
    ['叙事视角','叙事视角与人物塑造','叙事视角分析'],
    ['motivation','intrinsic motivation','motivation theory'],
])
def test_informative_name_grouping_without_source_cooccurrence(names):
    """Related informative names can form one reversible unit across disciplines, without aliases or mathematical dictionaries."""
    points=[{'id':str(i),'name':name,'aliases':[]} for i,name in enumerate(names)]
    result=propose(points,[])
    assert len(result)==1 and len(result[0]['knowledge_ids'])==3
    assert all(p['aliases']==[] for p in points)


def test_short_and_embedded_english_names_do_not_swallow_course():
    """Generic two-character names and partial Latin-word matches cannot form broad accidental groups."""
    from app.study_units import contains_topic
    assert not contains_topic('矩阵','矩阵特征值')
    assert not contains_topic('案例','案例分析方法')
    assert not contains_topic('value','eigenvalue')


def test_owned_file_to_organization_family_revision_and_isolation(clients):
    """Upload a real PDF, publish non-math multi-part material, group/edit/assign family, fence stale/foreign writes and preserve original questions."""
    from test_course_material_feedback import material
    from app.db import SessionLocal
    from app.models import Document,StudyOrganization
    a,b=clients;course=a.post('/api/v1/courses',json={'name':'组织行为学'}).json();base='/api/v1/courses/'+course['id']
    text='请结合企业背景回答。比较保健因素与激励因素。分析案例中的管理方案。'
    content={'type':'short','stem':'请结合企业背景回答。','score':10,'knowledge':[],
        'source':{'page':1,'quote':'请结合企业背景回答。'},'children':[
            {'type':'short','stem':'比较保健因素与激励因素。','knowledge':['保健因素','激励因素'],'score':None,'source':{'page':1,'quote':'比较保健因素与激励因素。'}},
            {'type':'essay','stem':'分析案例中的管理方案。','knowledge':['激励因素'],'score':None,'source':{'page':1,'quote':'分析案例中的管理方案。'}}]}
    doc=material(a,base,'管理2024.pdf',[{'page':1,'text':text,'method':'manual'}],{'questions':[content]},confirmed=True)
    before=a.get(base+'/questions').json();original=before[0]
    response=a.get(base+'/study-units');assert response.status_code==200,response.text
    data=response.json();assert len(data['units'])==2
    assert b.get(base+'/study-units').status_code==404
    ids=[p['id'] for p in data['points']]
    command={'expected_revision':0,'units':[{'id':'management','name':'激励理论与案例应用','knowledge_ids':ids,
        'families':[{'id':'compare','name':'理论比较与案例诊断','task':'比较并说明管理措施','constraints':'结合企业背景，避免脱离案例'}]}],
        'mappings':[{'question_id':original['id'],'path':[0],'source_revision':doc['revision'],'roles':{ids[0]:'primary',ids[1]:'associated'},'family_id':'compare'}]}
    assert b.put(base+'/study-units',json=command).status_code==404
    saved=a.put(base+'/study-units',json=command);assert saved.status_code==200,saved.text
    assert saved.json()['revision']==1 and saved.json()['units'][0]['question_count']==2
    assert saved.json()['units'][0]['known_coverage_score']==0
    assert a.get(base+'/questions').json()==before
    from app.generation_specs import build
    from app.models import Question
    with SessionLocal() as db:
        spec=build(db,course['id'],db.get(Question,original['id']),{'type':'short','difficulty':'medium'})
        assert spec['problem_families'][0]['constraints']=='结合企业背景，避免脱离案例'
        assert spec['source_revision']==doc['revision']
    assert a.put(base+'/study-units',json=command).status_code==409
    command['expected_revision']=1
    invalid=deepcopy(command);invalid['units'][0]['knowledge_ids']=['foreign']
    assert a.put(base+'/study-units',json=invalid).status_code==422
    invalid=deepcopy(command);invalid['mappings'][0]['path']=[99]
    assert a.put(base+'/study-units',json=invalid).status_code==422
    invalid=deepcopy(command);invalid['units'].append(deepcopy(command['units'][0]))
    assert a.put(base+'/study-units',json=invalid).status_code==422
    with SessionLocal() as db:
        db.get(Document,doc['id']).revision+=1;db.commit()
    data=a.get(base+'/study-units').json()
    assert data['stale_mapping_count']==1 and data['mappings']==[]
    assert a.put(base+'/study-units',json=command).status_code==409
    assert a.delete(base).status_code==202
    from test_api import drain
    drain()
    with SessionLocal() as db:assert db.scalar(__import__('sqlalchemy').select(StudyOrganization).where(StudyOrganization.course_id==course['id'])) is None
