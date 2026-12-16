"""Owner-scoped study organization, with optimistic revision checks and no implicit source edits."""
from typing import Literal
from fastapi import APIRouter,HTTPException
from pydantic import BaseModel,Field,ConfigDict,model_validator
from sqlalchemy import select
from .sharing_api import DB,USER
from .auth import course_owned
from .models import StudyOrganization,KnowledgePoint,Question,Document
from .study_units import propose,summarize,leaf_nodes

router=APIRouter(prefix='/api/v1/courses/{course_id}/study-units',tags=['study-units'])


class Family(BaseModel):
    """Course-specific problem family; constraints distinguish it from a generic answer format."""
    model_config=ConfigDict(extra='forbid')
    id:str=Field(min_length=1,max_length=64)
    name:str=Field(min_length=1,max_length=120)
    task:str=Field(default='',max_length=500)
    constraints:str=Field(default='',max_length=500)


class Unit(BaseModel):
    """Reversible grouping of existing points, without changing original concept identities."""
    model_config=ConfigDict(extra='forbid')
    id:str=Field(min_length=1,max_length=64)
    name:str=Field(min_length=1,max_length=120)
    knowledge_ids:list[str]=Field(min_length=1,max_length=200)
    families:list[Family]=Field(default_factory=list,max_length=40)
    basis:str=Field(default='organized',max_length=40)


class Mapping(BaseModel):
    """Source-revision-bound actual leaf roles; inferred solution steps are never source children."""
    model_config=ConfigDict(extra='forbid')
    question_id:str
    path:list[int]=Field(default_factory=list,max_length=12)
    source_revision:int=Field(ge=1)
    roles:dict[str,Literal['primary','associated','prerequisite']]=Field(default_factory=dict,max_length=30)
    family_id:str|None=None


class OrganizationInput(BaseModel):
    """Complete metadata replacement using current revision; no original questions or scores are edited."""
    model_config=ConfigDict(extra='forbid')
    expected_revision:int=Field(ge=0)
    units:list[Unit]=Field(max_length=500)
    mappings:list[Mapping]=Field(default_factory=list,max_length=3000)

    @model_validator(mode='after')
    def unique(self):
        """Reject overlapping units and duplicate IDs/paths; return the validated organization."""
        ids=[u.id for u in self.units];members=[k for u in self.units for k in u.knowledge_ids]
        families=[f.id for u in self.units for f in u.families]
        paths=[(m.question_id,tuple(m.path)) for m in self.mappings]
        if any(len(values)!=len(set(values)) for values in (ids,members,families,paths)):
            raise ValueError('单元、题型、小问不可重复；每个考点只能归属一个备考单元')
        return self


def current(db,course):
    """Read owned course rows and current live historical sources only; return config, points, questions, documents."""
    config=db.scalar(select(StudyOrganization).where(StudyOrganization.course_id==course.id))
    points=[{'id':p.id,'name':p.name,'aliases':p.aliases} for p in db.scalars(select(KnowledgePoint).where(KnowledgePoint.course_id==course.id))]
    documents=[{'id':d.id,'filename':d.filename,'revision':d.revision,'year':d.year,'sha256':d.sha256,'paper_key':d.paper_key}
        for d in db.scalars(select(Document).where(Document.course_id==course.id,Document.state!='deleted'))]
    live={d['id'] for d in documents}
    questions=[{'id':q.id,'content':q.content,'confirmed':q.confirmed,'document_id':q.document_id}
        for q in db.scalars(select(Question).where(Question.course_id==course.id,Question.origin=='historical'))
        if q.document_id in live and not q.content.get('_source_stale') and not q.content.get('lifecycle',{}).get('discarded')]
    return config,points,questions,documents


@router.get('')
def read(course_id:str,db:DB,user:USER):
    """Return source-derived organization for owned course_id; missing/new concepts remain visible, no model or write on reads."""
    course=course_owned(db,course_id,user);config,points,questions,documents=current(db,course)
    saved=config.payload if config else {};valid={p['id'] for p in points};units=[]
    for unit in saved.get('units',[]):
        kept=[key for key in unit['knowledge_ids'] if key in valid]
        if kept:units.append({**unit,'knowledge_ids':kept})
    covered={key for u in units for key in u['knowledge_ids']}
    units+=propose([p for p in points if p['id'] not in covered],questions)
    mappings=saved.get('mappings',[])
    revisions={q['id']:next(d['revision'] for d in documents if d['id']==q['document_id']) for q in questions}
    paths={q['id']:[p for p,_,_ in leaf_nodes(q['content'])] for q in questions}
    stale=[m for m in mappings if revisions.get(m['question_id'])!=m['source_revision'] or any(k not in valid for k in m['roles']) or m['path'] not in paths.get(m['question_id'],[])]
    usable=[m for m in mappings if m not in stale]
    return {'revision':config.revision if config else 0,'points':points,
        'units':summarize(units,points,questions,documents,usable),'mappings':usable,'stale_mapping_count':len(stale),
        'notice':'分组用于组织复习，不代表概念同义；覆盖分值按单元去重，跨单元不可相加。未分配主次的标签不会自动冒充主考点。'}


@router.put('')
def save(course_id:str,command:OrganizationInput,db:DB,user:USER):
    """Replace owned course metadata under course lock/version fence; reject foreign IDs, stale revisions or nonexistent child paths before committing."""
    course=course_owned(db,course_id,user,True);config,points,questions,documents=current(db,course)
    if command.expected_revision!=(config.revision if config else 0):raise HTTPException(409,'归并方案已更新，请重新读取后保存')
    valid={p['id'] for p in points};roots={q['id']:q for q in questions};docs={d['id']:d for d in documents}
    if any(k not in valid for u in command.units for k in u.knowledge_ids):raise HTTPException(422,'存在不属于本课程的考点，请重新读取')
    families={f.id:set(u.knowledge_ids) for u in command.units for f in u.families}
    for mapping in command.mappings:
        root=roots.get(mapping.question_id)
        if not root or docs[root['document_id']]['revision']!=mapping.source_revision:raise HTTPException(409,'原题来源已更新，请重新定位小问')
        if mapping.path not in [p for p,_,_ in leaf_nodes(root['content'])]:raise HTTPException(422,'小问路径不存在；不能用解题步骤替代原卷小问')
        if any(k not in valid for k in mapping.roles):raise HTTPException(422,'小问考点不属于本课程')
        direct={k for k,role in mapping.roles.items() if role!='prerequisite'}
        if mapping.family_id and (mapping.family_id not in families or not direct.intersection(families[mapping.family_id])):
            raise HTTPException(422,'常考题型必须属于该小问涉及的备考单元')
    if not config:config=StudyOrganization(course_id=course.id,revision=0,payload={});db.add(config)
    config.payload={'units':[u.model_dump() for u in command.units],'mappings':[m.model_dump() for m in command.mappings]}
    config.revision+=1;course.version+=1;db.commit()
    return read(course_id,db,user)
