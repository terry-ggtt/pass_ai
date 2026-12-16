"""Budget the evidence portion of prompts only. Offsets always refer to the parsed page."""
from math import ceil
import json
import re
from .chunking import PROTECTED
from .config import settings


def tokens(text):
    # Conservative estimate for mixed Chinese, latin words and mathematical notation.
    return sum(ceil(len(t)/3) if t.isascii() and t.isalnum() else 1
               for t in re.findall(r'[a-zA-Z0-9]+|.',text,re.S))


def excerpt(item, budget):
    text = item['text']
    start = item.get('start',0)
    hit = item.get('matched',{})
    anchor = max(0,hit.get('start',start)-start) if hit.get('page')==item['page'] else 0
    if tokens(text)<=budget:
        return item
    a = max(0,anchor-budget//4)
    b = min(len(text),a+budget)
    for obj in PROTECTED.finditer(text):
        if obj.start()<a<obj.end():
            a = obj.start() if obj.end()-obj.start()<=budget else obj.end()
        if obj.start()<b<obj.end():
            b = obj.start()
    if not a<=anchor<b or not text[a:b].strip():
        return None
    return {**item,'text':text[a:b],'start':start+a,'end':start+b,'truncated':True}


def compact(item):
    return {key:item[key] for key in ('id','page','text','filename') if key in item}


def assemble(items,kind):
    """Prefer original grounding, reserve space for supporting evidence and deduplicate near overlaps."""
    budget = settings.answer_context_tokens if kind=='answer' else settings.variant_context_tokens
    selected = []
    limit = 3 if kind=='answer' else 6
    for item in items:
        if len(selected)>=limit or budget<32:
            break
        text = item.get('text','').strip()
        if not text or any(text in r['text'] or (len(r['text'])>len(text)*.7 and r['text'] in text)
                           or r['id']==item['id'] for r in selected):
            continue
        overhead = tokens(json.dumps(compact({**item,'text':''}),ensure_ascii=False))+4
        available = budget-overhead
        if available<16:
            continue
        piece = excerpt(item,available)
        if not piece:
            continue
        if any(piece['text'] in r['text'] for r in selected):
            continue
        used = tokens(json.dumps(compact(piece),ensure_ascii=False))+1
        if used<=budget:
            selected.append(piece)
            budget -= used
    return selected
