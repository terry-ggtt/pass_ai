"""Explainable per-page routing and conservative transcript acceptance; no model or database calls."""
from hashlib import sha256
import json
import re
import unicodedata

VERSION='page-route-v2'


def repair_native(page,text,features):
    """Reorder rotated page's substantial text blocks using features; return text/features, preserving uncertain formula fragments. Never mutate PDF."""
    features={**features,'local_repair_attempted':bool(features.get('rotation')),'local_repair_applied':False}
    if not features.get('rotation') or features.get('possible_columns') or any(unicodedata.category(c)=='Co' for c in text):return text,features
    import pymupdf
    transform=pymupdf.Matrix(1,1).prerotate(features['rotation'])
    blocks=[(pymupdf.Rect(b[:4])*transform,b[4]) for b in page.get_text('blocks') if b[6]==0 and b[4].strip()]
    if not blocks or sum(len(''.join(t.split()))<10 for _,t in blocks)>len(blocks)*.3:return text,features
    result='\n'.join(t for rect,t in sorted(blocks,key=lambda b:(round(b[0].y0/5),b[0].x0)))
    if sorted(text.split())!=sorted(result.split()):return text,features
    features.update(rotation=0,local_repair_applied=True)
    return result,features


def text_fingerprint(pages):
    """Hash pages' authoritative page/text pairs; return a checkpoint identity independent of diagnostics."""
    return sha256(json.dumps([(p['page'],p['text']) for p in pages],ensure_ascii=False).encode()).hexdigest()


def pdf_features(page):
    """Inspect a PyMuPDF page's native lines/images; return bounded geometry signals without rendering or mutation."""
    from .vision_recovery import reading_rotation
    blocks=page.get_text('dict')['blocks']
    lines=[line for block in blocks for line in block.get('lines',[])]
    width=page.rect.width
    left=sum(line['bbox'][2]<width*.52 for line in lines)
    right=sum(line['bbox'][0]>width*.48 for line in lines)
    images=[b for b in blocks if b.get('type')==1]
    area=max(1,page.rect.width*page.rect.height)
    image_ratio=min(1,sum((b['bbox'][2]-b['bbox'][0])*(b['bbox'][3]-b['bbox'][1]) for b in images)/area)
    return {'rotation':reading_rotation(page),'possible_columns':left>=4 and right>=4,
            'blank':not lines and not images and not page.get_drawings(),
            'image_ratio':round(image_ratio,3)}


def assess_page(page):
    """Assess stored page text/layout/features; return a recommendation, reasons and priority, without changing page."""
    text=page.get('text','');compact=''.join(text.split())
    features=page.get('quality_features',{})
    reasons=[];priority=0
    if features.get('blank'):
        return {'decision':'text','reasons':['blank_page'],'priority':0}
    if page.get('layout',{}).get('role')=='answer_sheet':
        return {'decision':'text','reasons':['answer_sheet'],'priority':0}
    if not compact or len(compact)<20:
        reasons.append('sparse_text');priority+=80
    if text.count('\ufffd')>max(2,len(text)*.02):
        reasons.append('replacement_characters');priority+=90
    if sum(unicodedata.category(c)=='Co' for c in text)>=3:
        reasons.append('private_font_symbols');priority+=90
    if features.get('rotation'):
        reasons.append('rotated_reading_order');priority+=70
    if features.get('possible_columns') and page.get('layout',{}).get('columns')!=2:
        reasons.append('unresolved_columns');priority+=50
    if features.get('image_ratio',0)>.2 and page.get('method')=='pdf_text':
        reasons.append('image_content');priority+=50
    lines=[s.strip() for s in text.splitlines() if s.strip()]
    if len(lines)>=15 and sum(len(s)<=3 for s in lines)/len(lines)>.45:
        reasons.append('fragmented_text');priority+=40
    if page.get('method')=='ocr':
        reasons.append('ocr_uncertainty');priority+=35
    return {'decision':'vision' if reasons else 'text','reasons':reasons or ['text_usable'],'priority':priority}


def build_plan(pages,revision,limit,eligible,mode='active',force=False):
    """Plan pages for revision with limit/capability eligible; shadow retains legacy selection, force requests failed-extraction recovery. Return JSON plan."""
    entries=[]
    for page in pages:
        assessment=assess_page(page)
        prior=page.get('routing',{})
        attempted=prior.get('source_revision')==revision and prior.get('status') in ('accepted','rejected')
        wanted=assessment['decision']=='vision' or (force and assessment['reasons'] not in (['answer_sheet'],['blank_page']))
        if mode=='shadow':wanted=assessment['reasons']!=['answer_sheet']
        entries.append({'page':page['page'],**assessment,'source_revision':revision,'policy_version':VERSION,
                        'selected_method':page.get('method','pdf_text'),'wanted':wanted and not attempted,
                        'status':prior.get('status') if attempted else 'pending' if wanted else 'skipped'})
    ranked=sorted([e for e in entries if e['wanted']],key=lambda e:(0 if mode=='shadow' else -e['priority'],e['page']))
    selected={e['page'] for e in ranked[:limit]} if eligible else set()
    for entry in entries:
        if entry['wanted']:
            entry['status']='queued' if entry['page'] in selected else 'deferred_budget' if eligible else 'blocked_capability_or_consent'
        entry.pop('wanted')
    return {'policy_version':VERSION,'revision':revision,'mode':mode,'pages':entries,
            'targets':sorted(selected),'input_fingerprint':text_fingerprint(pages)}


def evaluate_transcript(source,candidate):
    """Check candidate text against source page; return accepted/reasons without replacing source. Geometry and mathematical truth remain unverified."""
    text=candidate.strip();reasons=[]
    if len(''.join(text.split()))<10:reasons.append('empty_or_sparse_transcript')
    if '[无法辨认]' in text or text.count('\ufffd')>2:reasons.append('unreadable_transcript')
    compact=''.join(text.split())
    if len(compact)>120 and any(compact.count(compact[i:i+40])>=4 for i in range(0,min(len(compact)-39,400),40)):
        reasons.append('repeated_transcript')
    old=source.get('text','')
    metadata=re.compile(r'出卷人|填写|装订|密封|姓名|学号|专业班级|课程名称|考试形式|试卷|学年|学期|大学|批阅|评卷|页脚|页眉')
    anchors={a[:8] for line in old.splitlines() if not metadata.search(line)
             for a in re.findall(r'[\u4e00-\u9fff]{8,}',unicodedata.normalize('NFKC',line))}
    normalized=''.join(unicodedata.normalize('NFKC',text).split())
    missing=bool(anchors) and not any(a in normalized for a in anchors)
    # Corrupt native text cannot veto its own replacement. Sparse anchors are weak evidence too.
    reliable=assess_page(source)['decision']=='text' and source.get('method')=='pdf_text'
    warnings=['source_anchors_missing'] if missing else []
    if missing and reliable and len(anchors)>=2:
        reasons.append('source_anchors_missing')
    return {'accepted':not reasons,'reasons':reasons,'warnings':warnings,'policy_version':VERSION}


def choose_transcript(source,candidate,revision,model,source_sha256,checked_at):
    """Select candidate for source under revision/model/provenance; return copied page with acceptance and fingerprint, preserving rejected text for inspection."""
    verdict=evaluate_transcript(source,candidate)
    page={**source}
    route={**source.get('routing',{}),'source_revision':revision,'policy_version':VERSION,
           'status':'accepted' if verdict['accepted'] else 'rejected','acceptance':verdict}
    if verdict['accepted']:
        route.pop('candidate_text',None)
        page.update(text=candidate,method='ai_vision',original_text=source.get('original_text') or source.get('text',''),
                    vision={'model':model,'source_sha256':source_sha256,'checked_at':checked_at})
    else:
        route['candidate_text']=candidate[:20000]
    route['selected_method']=page.get('method','pdf_text')
    route['selected_fingerprint']=sha256(page.get('text','').encode()).hexdigest()
    page['routing']=route
    return page
