"""Restore reading order and printed exam identity before matching; never infer mathematical answers."""
import re
import unicodedata
import pymupdf


SECTION_PATTERN=r'(?im)^\s*(?:#{1,6}\s*)?([一二三四五六七八九十]+)\s*[、.．]|^\s*((?:Part|Section)\s+(?:[IVXLCDM]+|[A-Z]|\d+))\b'


def section_headings(text):
    """Return ordered (offset, printed label) pairs from text for Chinese and English sections."""
    return [(m.start(),m[1] or m[2]) for m in re.finditer(SECTION_PATTERN,text)]


def page_layout(page):
    """Return printed variant, role and conservative column rectangles for a PyMuPDF page, without external calls."""
    width,height=page.rect.width,page.rect.height
    header=page.get_text(clip=pymupdf.Rect(0,0,width,min(65,height*.14)),sort=True)
    text=page.get_text()
    match=re.search(r'试\s*卷(?:\s*类\s*型)?\s*[：:]?\s*[（(]?\s*([ABCD])\s*[)）]?',header,re.I)
    sheet=bool(len(re.sub(r'\s+','',text))<900 and re.search(r'学号|姓名',text)
        and re.search(r'评卷人|答题纸',text) and len(re.findall(r'_{3,}',text))>=3)
    boxes=[item[1] for drawing in page.get_drawings() for item in drawing['items'] if item[0]=='re'
        and item[1].height>height*.4 and width*.3<item[1].width<width*.65]
    pair=next(((left,right) for left in boxes for right in boxes if left.x0<right.x0 and abs(left.x1-right.x0)<3
        and abs(left.y0-right.y0)<10 and abs(left.y1-right.y1)<10),None)
    if not pair and not sheet:
        # Some producers draw each table border as separate lines instead of PDF rectangle operators.
        vertical=[]
        for drawing in page.get_drawings():
            for item in drawing['items']:
                if item[0]=='l' and abs(item[1].x-item[2].x)<1 and abs(item[1].y-item[2].y)>height*.65:
                    x=(item[1].x+item[2].x)/2
                    if not any(abs(x-old[0])<3 for old in vertical):
                        vertical.append((x,min(item[1].y,item[2].y),max(item[1].y,item[2].y)))
        for middle in vertical:
            if not width*.4<middle[0]<width*.65:continue
            left=next((v for v in vertical if width*.04<v[0]<width*.2 and abs(v[1]-middle[1])<6 and abs(v[2]-middle[2])<6),None)
            right=next((v for v in vertical if v[0]>width*.85 and abs(v[1]-middle[1])<6 and abs(v[2]-middle[2])<6),None)
            if left and right and abs((middle[0]-left[0])-(right[0]-middle[0]))<width*.08:
                pair=(pymupdf.Rect(left[0]+2,middle[1],middle[0]-2,middle[2]),pymupdf.Rect(middle[0]+2,middle[1],right[0]-2,middle[2]))
                header=page.get_text(clip=pymupdf.Rect(0,0,width,middle[1]-2),sort=True)
                break
    columns=2 if pair and not sheet else 1
    regions=[list(rect) for rect in pair] if columns==2 else [[0,0,width,height]]
    variant=re.search(r'考试类型\s*[：:]\s*([ABCD])\s*卷',header,re.I)
    return {'version':'paper-layout-v3','columns':columns,'variant':variant[1].upper() if variant else match[1].upper() if match else '',
        'role':'answer_sheet' if sheet else 'content','header':header.strip(),'regions':regions}


def normalized(value):
    """Normalize value's Unicode presentation/spacing for literal positions, preserving mathematical symbols and digits."""
    return re.sub(r'\s+','',unicodedata.normalize('NFKC',value))


def section_at(page,quote):
    """Return the last printed Chinese section before literal quote in page, or empty for unknown positions/headings."""
    text=page['text']
    positions=[(char,i) for i,value in enumerate(text) for char in unicodedata.normalize('NFKC',value) if not char.isspace()]
    offset=''.join(char for char,i in positions).find(normalized(quote))
    if offset<0:
        return ''
    prefix=text[:positions[offset][1]+1]
    headings=section_headings(prefix)
    return headings[-1][1] if headings else ''


def restore_identity(extraction,pages):
    """Mutate typed extraction from original page headers/sections and return it; never infer year or missing numbers."""
    lookup={}
    prior={}
    for page in sorted(pages,key=lambda p:p['page']):
        layout={**page.get('layout',{})}
        variant=layout.get('variant','')
        layout['section']=prior.get(variant,layout.get('section',''))
        lookup[page['page']]={**page,'layout':layout}
        headings=section_headings(page['text'])
        if headings:
            prior[variant]=headings[-1][1]
    def restore(item,answer=False):
        """Restore item's original identity; answer chooses fragment numbering, children retain explicit hierarchical paths."""
        page=lookup.get(item.source.page,{})
        variant=page.get('layout',{}).get('variant','')
        if variant:
            item.paper_label=variant+'卷'
        field='question_number' if answer else 'number'
        number=getattr(item,field)
        section=(section_at(page,item.source.quote) or page.get('layout',{}).get('section','')) if page else ''
        if section and re.fullmatch(r'\d{1,3}',number.strip()):
            setattr(item,field,section+'.'+number.strip())
        if not answer:
            for child in item.children:
                restore(child)
                child.paper_label=child.paper_label or item.paper_label
    for question in extraction.questions:
        restore(question)
    for fragment in extraction.answer_fragments:
        restore(fragment,True)
    return extraction


def bind_inline_answers(extraction,pages):
    """Bind literal adjacent solutions, including bounded page continuations, in extraction; pages provide exact spans, never generated answers."""
    from .schemas import Evidence
    from .answer_quality import invalid,source_block,echo
    lookup={p['page']:p for p in pages}
    for question in extraction.questions:
        page=lookup.get(question.source.page)
        if not page:
            continue
        if question.reference_answer and question.answer_source:
            if invalid(question.reference_answer,question.stem):
                question.reference_answer=''
                question.answer_source=None
                question.answer_sources=[]
                question.rubric=[]
            original=lookup.get(question.answer_source.page,{}) if question.answer_source else {}
            if question.reference_answer and not question.children and normalized(question.reference_answer) in normalized(original.get('text','')):
                continue
        text=page['text']
        start=text.find(question.source.quote)
        if start<0:
            continue
        tail=text[start+len(question.source.quote):]
        stop=re.search(r'(?m)^\s*(?:\d{1,3}[.．、]|[一二三四五六七八九十]+[、．])\s*',tail)
        block=tail[:stop.start()] if stop else tail
        solution=re.search(r'(?m)^\s*(?:解(?:法\s*\d+)?|证明)\s*[：:]?',block)
        if not solution:
            continue
        initial=source_block(block[solution.start():])
        if not initial or echo(initial,question.stem):
            continue
        parts=[(page['page'],initial)]
        if not stop:
            for number in range(page['page']+1,page['page']+3):
                following=lookup.get(number)
                if not following or following.get('layout',{}).get('variant','')!=page.get('layout',{}).get('variant',''):
                    break
                continuation=following['text'].strip()
                lines=continuation.splitlines()
                while lines and lines[0].strip() and normalized(lines[0]) in normalized(following.get('layout',{}).get('header','')):
                    lines.pop(0)
                continuation=source_block('\n'.join(lines),leading=True)
                boundary=re.search(r'(?m)^\s*(?:\d{1,3}[.．、]|[一二三四五六七八九十]+[、．])\s*',continuation)
                continuation=continuation[:boundary.start()].strip() if boundary else continuation
                if continuation:
                    parts.append((number,continuation))
                if boundary:
                    break
        answer='\n'.join(text for number,text in parts)
        if not answer or len(answer)>15000 or '[无法辨认]' in answer or invalid(answer,question.stem):
            continue
        if question.type=='choice':
            direct=re.search(r'(?:故|所以|因此|选|答案[为是：:]?)\s*\(?([ABCD])\)?(?:\s|[.。；;]|$)',answer)
            if not direct or direct[1] not in question.options:
                continue
            question.reference_answer=direct[1]
        else:
            question.reference_answer=answer
        question.answer_source=Evidence(page=page['page'],quote=parts[0][1][:160])
        question.answer_sources=[Evidence(page=number,quote=text[start:start+1900])
            for number,text in parts for start in range(0,len(text),1900)]
        if question.children and all(not child.children for child in question.children):
            labels=list(re.finditer(r'(?m)^\s*(?:解\s*)?[（(](\d+)[）)]\s*',answer))
            if [int(label[1]) for label in labels]==list(range(1,len(question.children)+1)):
                for index,child in enumerate(question.children):
                    if child.type=='choice':
                        continue
                    start=labels[index].start()
                    end=labels[index+1].start() if index+1<len(labels) else len(answer)
                    spans=[]
                    offset=0
                    for number,text in parts:
                        left,right=max(start,offset),min(end,offset+len(text))
                        if right>left:
                            fragment=text[left-offset:right-offset]
                            spans.extend(Evidence(page=number,quote=fragment[i:i+1900]) for i in range(0,len(fragment),1900))
                        offset+=len(text)+1
                    if spans:
                        child.reference_answer=answer[start:end].strip()
                        child.answer_source=Evidence(page=spans[0].page,quote=spans[0].quote[:150])
                        child.answer_sources=spans
    return extraction


def extract_numbered_answers(extraction,pages):
    """Extract literal numbered solution blocks from answer-only pages and expand explicit compact option runs; return extraction without guessed content."""
    from .schemas import AnswerFragment,Evidence
    from .answer_quality import invalid
    def key(number):
        """Normalize printed section/question number for local duplicate checks; number is not inferred from list order."""
        return normalized(number).replace('、','.').replace('．','.')
    known={(normalized(q.paper_label),key(q.number)):q for q in extraction.questions}
    existing={(normalized(f.paper_label),key(f.question_number)) for f in extraction.answer_fragments}
    question_pages={q.source.page for q in extraction.questions}
    def add(variant,section,number,text,page,quote=None):
        """Append a source-bound answer for one printed identity when a matching question exists; text/page remain literal."""
        identity=(normalized(variant),section+'.'+str(number))
        if identity not in known or not text.strip() or len(text)>15000:
            return
        if identity in existing:
            extraction.answer_fragments=[f for f in extraction.answer_fragments if not (
                normalized(f.paper_label)==identity[0] and key(f.question_number)==identity[1] and f.source.page==page)]
        q=known[identity]
        answer=text.strip(' ；;。\n')
        if invalid(answer,q.stem):
            return
        if q.type=='choice':
            match=re.fullmatch(r'\$?\s*([ABCD])\s*\$?',answer)
            if not match or match[1] not in q.options:
                return
            answer=match[1]
        q.reference_answer=answer
        q.answer_source=Evidence(page=page,quote=(quote or text.strip())[:150])
        # The literal numbered block is authoritative over a model's inferred answer label.
        q.answer_sources=[Evidence(page=page,quote=text.strip()[i:i+1900]) for i in range(0,len(text.strip()),1900)]
        extraction.answer_fragments.append(AnswerFragment(question_number=identity[1],paper_label=variant,text=text.strip(),answer=answer,
            source=Evidence(page=page,quote=(quote or text.strip())[:150])))
        existing.add(identity)
    for page in pages:
        variant=page.get('layout',{}).get('variant','')+'卷'
        if page['page'] in question_pages or variant=='卷' or page.get('layout',{}).get('role')=='answer_sheet':
            continue
        text=page['text']
        section=''
        number=None
        buffer=[]
        for line in text.splitlines()+[None]:
            heading=re.match(r'^\s*(?:#{1,6}\s*)?([一二三四五六七八九十]+)\s*[、．.]\s*(.*)',line or '')
            small=re.match(r'^\s*(\d{1,3})[.．、]\s*(.*)',line or '')
            if heading or small or line is None:
                if number is not None and buffer:
                    add(variant,section,number,'\n'.join(buffer),page['page'])
                if heading:
                    section=heading[1]
                    small=re.match(r'^(\d{1,3})[.．、]\s*(.*)',heading[2])
                number=int(small[1]) if small else None
                buffer=[small[2]] if small else []
                if small and re.search(r'[；;]\s*\d+[.．、]',small[2]):
                    # Condensed fill answers and a final option run, e.g. 一、1. ...；2. ...；4. ...；DCDD.
                    items=list(re.finditer(r'(?:^|[；;])\s*(\d{1,3})[.．、]\s*', (small[1]+'. '+small[2])))
                    source=small[1]+'. '+small[2]
                    run=re.search(r'[；;]\s*([ABCD]{2,20})\s*[.。]?\s*$',source)
                    for index,item in enumerate(items):
                        end=items[index+1].start() if index+1<len(items) else (run.start() if run else len(source))
                        add(variant,section,int(item[1]),source[item.end():end],page['page'])
                    if run and items:
                        begin=int(items[-1][1])+1
                        expected=[known.get((normalized(variant),section+'.'+str(begin+i))) for i in range(len(run[1]))]
                        if all(q and q.type=='choice' and letter in q.options for q,letter in zip(expected,run[1])):
                            for i,letter in enumerate(run[1]):
                                add(variant,section,begin+i,letter,page['page'],run[1])
                    number=None
                    buffer=[]
            elif number is not None:
                buffer.append(line)
    # A fragment may explicitly encode a numbered run; expand only against existing choice identities.
    for fragment in list(extraction.answer_fragments):
        match=re.fullmatch(r'([一二三四五六七八九十]+)[、．.](\d+)[—–\-~～至](\d+)',fragment.question_number)
        if match and re.fullmatch(r'[ABCD]{2,20}',fragment.answer) and int(match[3])-int(match[2])+1==len(fragment.answer):
            for i,letter in enumerate(fragment.answer):
                add(fragment.paper_label,match[1],int(match[2])+i,letter,fragment.source.page,fragment.text[:150])
    return extraction


def missing_printed_questions(extraction,pages):
    """Return source-bound candidates for printed questions missing from extraction; limit to pages already identified as questions, not answer-only pages."""
    from .schemas import CandidateQuestion,UnresolvedQuestion,Evidence
    known_pages={q.source.page for q in extraction.questions}
    existing={(q.source.page,normalized(q.paper_label),normalized(q.number).replace('、','.')) for q in extraction.questions}
    issues=[]
    previous={}
    for page in pages:
        variant=page.get('layout',{}).get('variant','')
        if page['page'] not in known_pages or page.get('method')!='ai_vision':
            continue
        text=page['text']
        matches=list(re.finditer(r'(?m)^\s*(?:#{1,6}\s*)?(?:([一二三四五六七八九十]+)[、．.]([^\n]*)|(\d{1,3})[.．、]\s*)',text))
        section=previous.get(variant,'')
        for index,match in enumerate(matches):
            if match[1]:
                section=match[1]
                continue
            if not section:
                continue
            number=section+'.'+match[3]
            label=variant+'卷' if variant else next((q.paper_label for q in extraction.questions if q.source.page==page['page']),'')
            identity=(page['page'],normalized(label),number)
            if identity in existing:
                continue
            end=matches[index+1].start() if index+1<len(matches) else len(text)
            block=text[match.end():end].strip()
            solution=re.search(r'(?m)^\s*(?:解(?:法\s*\d+)?|证明)\s*[：:]?',block)
            if solution:
                block=block[:solution.start()].strip()
            if not block or len(block)>15000:
                continue
            options={}
            labels=list(re.finditer(r'(?:^|\s)[（(]?([ABCD])[）).、]\s*',block))
            for i,item in enumerate(labels):
                options[item[1]]=block[item.end():labels[i+1].start() if i+1<len(labels) else len(block)].strip()
            kind='choice' if len(options)>=2 else 'calculation' if section!='一' else 'fill'
            candidate=CandidateQuestion(number=number,paper_label=label,type=kind,stem=block,options=options,
                source=Evidence(page=page['page'],quote=block[:150]))
            issues.append(UnresolvedQuestion(page=page['page'],stem=block,reason='原文题号清点发现遗漏，需按原页补提取',candidate=candidate))
        previous[variant]=section
    return issues
