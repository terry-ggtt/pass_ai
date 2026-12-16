"""Conservative source-answer boundary checks; question commands and exam furniture are not solutions."""
from copy import deepcopy
import re
import unicodedata

VERSION='answer-tutor-v2'
LAYOUT=re.compile(r'(?m)^\s*(?:\[[^\]\n]*(?:页脚|页眉|左侧|左栏|密封|装订|得分)[^\]\n]*\]|[【（(]?(?:密封线|装订线|密封线内|专业班级|专业班别|本题得分|左栏\s*[:：]|得分\s*[\[【])|第\s*[（(]?\s*\d+\s*[)）]?\s*页\s*共|.*课程名称\s*[:：].*考试(?:形式|类型))')


def compact(text):
    """Normalize text presentation for literal echo comparison; return symbols unchanged except whitespace/punctuation."""
    return re.sub(r'[\s。；;：:]','',unicodedata.normalize('NFKC',text or ''))


def echo(answer,stem):
    """Return whether answer only restates a literal part of stem after its proof/solution label; no mathematical truth is inferred."""
    if not re.search(r'证明|求证|试证',stem or '') and not re.match(r'^\s*(?:证明|求证|证)\s*[:：]',answer or ''):
        return False
    value=re.sub(r'^\s*(?:证明|求证|证|解)\s*[:：]?','',answer or '').strip()
    return len(compact(value))>=5 and compact(value) in compact(stem)


def invalid(answer,stem=''):
    """Return a concrete rejection reason for answer containing page furniture or merely echoing stem; empty answers are not failures."""
    if not answer:return ''
    if re.fullmatch(r'\s*(?:证明|求证|证|解)\s*[:：]?\s*',answer):return '只识别到解答标题，缺少解题过程'
    if LAYOUT.search(answer):return '答案混入页眉、页脚或装订信息'
    if echo(answer,stem):return '答案仅重复题目或待证结论，未包含解题过程'
    return ''


def source_block(text,leading=False):
    """Return a contiguous solution span from text, cutting layout boundaries; leading removes only leading continuation headers, never inner mathematical lines."""
    if leading:
        lines=text.splitlines(keepends=True)
        while lines and (not lines[0].strip() or LAYOUT.search(lines[0]) or re.fullmatch(r'.*(?:大学|学院)\s*',lines[0].strip())
            or re.match(r'\s*(?:19|20)\d{2}\s*[~～—–-].*学年',lines[0])):
            lines.pop(0)
        text=''.join(lines)
    boundary=LAYOUT.search(text)
    return (text[:boundary.start()] if boundary else text).strip()


def draft_issue(bundle,stem):
    """Return reason for an answer bundle echoing stem or containing layout lines in any nested output field; read-only, no semantic correctness claim."""
    reason=invalid(bundle.get('full',''),stem)
    if reason:return reason
    stack=[bundle]
    while stack:
        value=stack.pop()
        if isinstance(value,dict):stack.extend(value.values())
        elif isinstance(value,list):stack.extend(value)
        elif isinstance(value,str) and LAYOUT.search(value):return '生成解答包含无关卷面信息，未发布新结果'
    return ''


def sanitize(content):
    """Return copied question content with invalid source answers/links/AI bundles isolated recursively; original stems, source pages and valid answers are preserved."""
    result=deepcopy(content)
    reason=invalid(result.get('reference_answer',''),result.get('stem',''))
    if reason:
        result.update(reference_answer='',answer_source=None,answer_sources=[],rubric=[],reference_answer_issue=reason)
    matches=[]
    for match in result.get('answer_matches',[]):
        ref=match.get('reference',{})
        if not invalid(ref.get('answer') or ref.get('text',''),result.get('stem','')):matches.append(match)
    if 'answer_matches' in result:result['answer_matches']=matches
    ref=result.get('linked_reference',{})
    if ref and invalid(ref.get('answer') or ref.get('text',''),result.get('stem','')):result.pop('linked_reference',None)
    bundle=result.get('answer_bundle')
    if bundle and draft_issue(bundle,result.get('stem','')):
        result.pop('answer_bundle',None)
        result.pop('answer_provenance',None)
        result['auto_solution']={'state':'failed','error':'旧解答包含无关卷面信息或未给出解题过程，请重新生成'}
    if 'children' in result:result['children']=[sanitize(child) for child in result['children']]
    return result
