"""Shared variant scaffolding is useful practice; unchanged reprints remain rejected."""
import re
import unicodedata
import json
from hashlib import sha256

VERSION='variant-spec-v6'


def literal(value):
    """Normalize value's whitespace/typographic punctuation, preserving mathematical numbers and operators for literal reprint checks."""
    text=re.sub(r'[\s。？?]','',unicodedata.normalize('NFKC',value or ''))
    return re.sub(r'(?<![A-Za-z0-9)\]}])!','',text)


def exact_reprint(original,candidate):
    """Return whether candidate repeats original's type/stem/options; changed parameters and requested cross-type conversion remain eligible for independent review."""
    return question_hash(original)==question_hash(candidate)


def question_hash(question):
    """Hash question's normalized type/stem/option values for exact repeats, ignoring option labels and whitespace but preserving mathematical signs/data."""
    value=[question['type'],literal(question['stem']),sorted(literal(v) for v in question.get('options',{}).values())]
    if question.get('children') or question.get('materials'):
        value += [[literal(m['text']) for m in question.get('materials',[])],[question_hash(c) for c in question.get('children',[])]]
    from .figures import all_figures,without_previews
    figures=list(all_figures(question))
    if figures:value.append(without_previews(figures))
    return sha256(json.dumps(value,ensure_ascii=False).encode()).hexdigest()


def calculation_shape(question):
    """Return question's literal stem with numerical data abstracted; preserve mathematical operators and variables to detect only-parameter template changes, not general semantic similarity."""
    text=literal(question['stem'])
    return re.sub(r'(?<![A-Za-z])[-+]?\d+(?:\.\d+)?','#',text)


def key_data(question):
    """Extract explicit determinant values and literal matrices from question stem for local data-reuse checks; do not invent or evaluate mathematical constraints."""
    text=unicodedata.normalize('NFKC',question['stem']).replace('−','-')
    for token in (r'\left',r'\right'):text=text.replace(token,'')
    for token in (r'\lvert',r'\rvert',r'\vert'):text=text.replace(token,'|')
    values={f'det:{re.sub(chr(32),"",m[1])}':m[2] for m in re.finditer(r'\|([^|\n]{1,24})\|\s*=\s*([+-]?\d+(?:\.\d+)?)',text)}
    for i,match in enumerate(re.finditer(r'\\begin\{[pbvV]?matrix\}(.+?)\\end\{[pbvV]?matrix\}',text,re.S)):
        values[f'matrix:{i}']=re.sub(r'\s+','',match[1])
    return values


def variation_issue(original,candidate,previous=(),mode='structure'):
    """Return candidate's literal/wording repeat reason against original/previous; mode permits useful parameter edits only for consolidation, leaving semantic quality to review."""
    for index,other in enumerate([original,*previous]):
        if exact_reprint(other,candidate):return '变式题与原题或已有练习完全重复，请改变设问或解题路径'
        if candidate.get('children') or other.get('children') or candidate.get('materials') or other.get('materials'):
            continue  # Full-tree hashes reject repeats; semantic group comparison belongs to review.
        if calculation_shape(other)==calculation_shape(candidate) and mode!='consolidation':
            return '变式题仅替换数字或参数，解题结构未改变，请改变所求量、条件关系或推理方向'
        def wording(q):
            """Remove common instructional synonyms from q's literal stem for wording-only detection; preserve all mathematical parameters."""
            return re.sub(r'请|试求|求出|求|计算|的值|设|已知','',literal(q['stem']))
        if wording(other)==wording(candidate) and sorted(literal(v) for v in other.get('options',{}).values())==sorted(literal(v) for v in candidate.get('options',{}).values()):return '变式题仅换措辞，没有实际变化'
    return ''


def quality_failure(message):
    """Classify known quality rejection message prefixes; network interruptions are not quality failures and can resume review."""
    return message.startswith(('生成质量检查未通过','答案独立验算失败','与原题过度重复','变式题与原题','变式题仅','变式题沿用','变式题型/难度不符','变式题偏离','变式题缺少','生成结果引用','生成解答包含','答案混入','答案仅重复','只识别到解答','这道变式与','选择题','完整解答','单题解答'))
