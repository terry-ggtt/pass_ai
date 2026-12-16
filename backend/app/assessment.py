"""Subject-neutral structure and assessment checks shared by generation and editing."""
from .schemas import ExamQuestion


def nodes(question):
    """Yield question and descendants from a serialized question tree; does not mutate it."""
    yield question
    for child in question.get('children',[]):
        yield from nodes(child)


def validate_variant(question, spec=None):
    """Validate generated question against optional server spec; raise ValueError on incomplete leaves/materials."""
    ExamQuestion.model_validate(question)
    from .figures import validate_figures
    validate_figures(question,generated=True)
    tree=list(nodes(question))
    leaves=[q for q in tree if not q.get('children')]
    if len(tree)>60 or len(leaves)>30:
        raise ValueError('变式题缺少受控结构：最多 30 个小问')
    if spec:
        if bool(question.get('children'))!=(spec.get('organization','single')=='group'):
            raise ValueError('变式题型/难度不符：单题与题组结构不匹配')
        if len(leaves)!=spec.get('leaf_count',1):
            raise ValueError('变式题缺少完整小问：数量与命题规格不符')
        if spec.get('leaf_paths'):
            from .study_automation import leaf_entries
            if [path for path,leaf in leaf_entries(question)]!=spec['leaf_paths']:
                raise ValueError('变式题型/难度不符：小问层级与命题规格不符')
    for q in tree:
        if any(not m.get('complete',True) for m in q.get('materials',[])):
            raise ValueError('变式题缺少完整材料，请补全图表或正文后生成')
        if not q.get('reference_answer') or not q.get('rubric') or q.get('score') is None:
            raise ValueError('变式题缺少明确答案、分值或评分点（含每个小问）')
        if q.get('children') and any(c.get('score') is None for c in q['children']):
            raise ValueError('变式题缺少小问分值')


def verification_requirements(subject):
    """Return bounded review instructions for explicit subject text; unknown subjects use generic evidence checks."""
    common=['独立求解并逐小问检查答案、条件、评分点','核对共享材料充分性、题组一致性及小问间答案泄露','按能力、路径、条件和作答负担判断同频，不按题干长度判断']
    if any(k in subject for k in ('物理','physics')):
        common.append('核对单位量纲、数量级、守恒条件；不能自动验算时待人工核对')
    elif any(k in subject for k in ('化学','chemistry')):
        common.append('核对元素、电荷守恒及反应条件；不能自动验算时待人工核对')
    elif any(k in subject for k in ('英语','语文','english','历史','history')):
        common.append('核对材料证据、事实、干扰项依据及开放答案评分边界')
    return common
