"""Small server-owned generation contracts, difficulty rules and private same-topic negative retrieval."""
from difflib import SequenceMatcher
from sqlalchemy import select
from .models import KnowledgePoint,Question,Document,Course,StudyOrganization
from .schemas import GenerationSpec

RULES={
    'choice':['单考点；唯一正确选项；干扰项有明确错误依据','概念比较或简单情境应用；解释干扰项','多个条件或相关考点；列条件推理链'],
    'fill':['单一明确空格与直接应用','增加条件转换，确保每空唯一','多步推导后填写，明确答案域'],
    'true_false':['单一命题；明确范围','比较概念的适用条件','复合条件或反例辨析，不用模糊措辞'],
    'calculation':['保留基本方法，合理换参数且重新计算','调整约束或计算条件，展示转换','改变所求量或多步推理，列出各步依据'],
    'short':['定义与关键要点','解释、比较或简单应用','多条件分析及适用边界'],
    'proof':['直接应用一个定义或定理','必要中间结论与完整证明链','多个相关结论协同，禁止循环论证'],
    'essay':['核心观点与资料支持','原理与情境分析','多观点综合论证与适用限制'],
}


def build(db,course_id,source,payload,evidence=()):
    """Resolve source's actual owned knowledge/document IDs using db/course_id; construct validated immutable spec from target payload and authorized evidence or raise ValueError before generation."""
    from .content import knowledge_names
    names=set(knowledge_names(source.content))
    ids=[p.id for p in db.scalars(select(KnowledgePoint).where(KnowledgePoint.course_id==course_id)) if names&{p.name,*p.aliases}]
    requested={source.document_id,*[e.get('document_id') for e in evidence],*(source.content.get('generation_spec') or {}).get('source_document_ids',[])}-{None}
    documents=list(db.scalars(select(Document.id).where(Document.course_id==course_id,Document.id.in_(requested),Document.state!='deleted')))
    if source.content.get('_shared_grants'):
        from .campus_policy import readable
        owner=db.get(Course,course_id).owner_id
        for ref in source.content['_shared_grants']:
            _,doc,_=readable(db,owner,ref['grant_id'])
            if doc.revision!=ref['revision']:raise ValueError('共享来源修订已变更，请重新选择原题')
            documents.append(doc.id)
    documents=list(dict.fromkeys(documents))
    if not ids or not documents:raise ValueError('生成来源未就绪：请先关联知识点并确认可读资料，继续重试不会修复来源')
    mode=payload.get('variation_mode','integrated_structure');kind=payload['type'];difficulty=payload['difficulty']
    changes={'consolidation':['合理改变参数或情境，产生实际练习价值并重新计算答案'],
        'structure':['改变设问目标、条件约束或求解路径至少一项'],
        'integrated':['引入课程范围内真实多步骤推理或相关知识综合'],
        'integrated_structure':['改变设问目标、条件约束或求解路径至少一项，不能仅替换参数或措辞','在课程范围内结合相关知识进行真实多步骤推理，保持标准难度，不强行引入超纲知识']}[mode]
    organization=db.scalar(select(StudyOrganization).where(StudyOrganization.course_id==course_id))
    source_doc=db.get(Document,source.document_id) if source.document_id else None
    families=[]
    if organization and source_doc:
        mapping_ids={m.get('family_id') for m in organization.payload.get('mappings',[]) if m['question_id']==source.id and m['source_revision']==source_doc.revision}
        families=[f for unit in organization.payload.get('units',[]) for f in unit.get('families',[]) if f['id'] in mapping_ids][:10]
    from .assessment import nodes,verification_requirements
    course=db.get(Course,course_id)
    profile=source.content.get('assessment',{})
    scope=' / '.join(filter(None,[course.name,course.syllabus_version]))[:500]
    leaf_count=sum(not q.get('children') for q in nodes(source.content))
    from .study_automation import leaf_entries
    paths=[path for path,leaf in leaf_entries(source.content)]
    if leaf_count>30:raise ValueError('生成来源未就绪：题组超过 30 个小问，请先拆分')
    return GenerationSpec(knowledge_point_ids=ids,question_type=kind,difficulty=difficulty,variation_mode=mode,
        organization='group' if source.content.get('children') else 'single',leaf_count=leaf_count,leaf_paths=paths,
        assessment=profile,course_scope=scope,verification_requirements=verification_requirements(profile.get('subject') or course.name),
        preserved_structure=['目标课程知识点','课程资料范围','基础巩固可保留核心方法'],required_changes=changes,
        forbidden_changes=['仅换措辞或无意义数字','编造缺失条件或资料','继承原题的答案和分值分配','用题干长度判断难度'],
        source_question_id=source.id,source_document_ids=documents,source_revision=source_doc.revision if source_doc else None,
        problem_families=families,difficulty_rule=RULES[kind][['easy','medium','hard'].index(difficulty)]).model_dump()


def neighbors(db,course_id,source,limit=5):
    """Retrieve up to limit (bounded 10) private same-knowledge historical/generated negatives, ranked lexically; semantic judgment remains separate, no extra embedding/model call."""
    from .content import knowledge_names
    names=set(knowledge_names(source.content));items=[]
    for row in db.scalars(select(Question).where(Question.course_id==course_id).order_by(Question.created_at.desc())):
        if row.id==source.id or row.content.get('_exam_id') or row.content.get('_source_stale') or row.content.get('lifecycle',{}).get('discarded') or not names.intersection(knowledge_names(row.content)):continue
        if row.content.get('_shared_grants'):
            from .shared_kb import shared_evidence
            from fastapi import HTTPException
            try:shared_evidence(db,db.get(Course,course_id).owner_id,row.content['_shared_grants'],external=True)
            except HTTPException:continue
        score=SequenceMatcher(None,source.content['stem'][:500],row.content['stem'][:500]).ratio()
        items.append((score,row.id,row.content))
    return [{'id':ident,'type':q['type'],'stem':q['stem'],'options':q.get('options',{}),'knowledge':q.get('knowledge',[]),'lexical_similarity':round(score,4)} for score,ident,q in sorted(items,key=lambda item:(item[0],item[1]),reverse=True)[:min(10,max(1,limit))]]
