"""Local, auditable exam dating independent of question extraction and paid model calls."""
from copy import deepcopy
from io import BytesIO
import re
import unicodedata

VERSION='exam-dates-v1'
YEAR=r'(?<!\d)((?:19|20)\d{2})(?!\d)'


def candidates(text,source,page=None,filename=False):
    """Extract dated evidence from text/source/page; filename enables bare years. Return typed bounded candidates, never interpret cohorts as exam dates."""
    text=unicodedata.normalize('NFKC',text or '')
    result=[]
    occupied=[]
    period_suffix=r'(?:学年度?|年度?)?' if filename else r'学年度?'
    patterns=[('academic_period',r'(?<!\d)((?:19|20)\d{2})\s*[-—–~～至到]\s*((?:19|20)\d{2})(?!\d)\s*'+period_suffix),
              ('cohort',YEAR+r'\s*(?:年\s*)?级'),
              ('exam_year',r'(?:考试(?:年份|年度|时间|日期)|考试年|试卷年份)\s*[:：]?\s*'+YEAR),
              ('exam_year',YEAR+r'\s*年\s*(?:\d{1,2}\s*月(?:\s*\d{1,2}\s*日)?|(?:春|秋|夏|冬)季?|(?:第[一二12]学期)?\s*(?:期末|期中|考试|试卷|统考))')]
    for kind,pattern in patterns:
        for match in re.finditer(pattern,text):
            if any(a<match.end() and match.start()<b for a,b in occupied):continue
            first=int(match[1])
            last=int(match[2]) if kind=='academic_period' else first
            if not 1950<=first<=2100 or not 1950<=last<=2100:continue
            if kind=='academic_period' and last!=first+1:continue
            occupied.append(match.span())
            result.append({'kind':kind,'year':last if kind!='cohort' else None,'start_year':first,
                'source':source,'page':page,'quote':match[0][:180]})
    if filename:
        for match in re.finditer(YEAR,text):
            if 1950<=int(match[1])<=2100 and not any(a<match.end() and match.start()<b for a,b in occupied):
                result.append({'kind':'filename_year','year':int(match[1]),'start_year':int(match[1]),
                    'source':source,'page':page,'quote':text[max(0,match.start()-16):match.end()+24]})
    return result[:40]


def assess(filename,pages,provided_year=None,explicit=False):
    """Resolve filename/pages date evidence with provided_year fallback; explicit authorizes a human override. Return year/status/basis/conflicts without mutating inputs or calling models."""
    found=candidates(filename,'filename',filename=True)
    for page in pages:
        number=page['page']
        # Metadata is independent of the question reading order, including rotated margins.
        for region in page.get('layout',{}).get('date_regions',[]):
            found.extend(candidates(region['text'],region['source'],number))
        found.extend(candidates(page.get('text',''),'body',number))
        if page.get('original_text'):
            found.extend(candidates(page['original_text'],'original_text',number))
    unique=[]
    for item in found:
        if item not in unique:unique.append(item)
    valid=[x for x in unique if x['year'] is not None]
    periods=[x for x in valid if x['kind']=='academic_period']
    exams=[x for x in valid if x['kind']=='exam_year']
    names=[x for x in valid if x['kind']=='filename_year']
    picked=exams or periods or names
    years={x['year'] for x in picked}
    conflict=len(years)>1
    if len(years)==1:
        year=next(iter(years))
        conflict=conflict or any(not (x['start_year']<=year<=x['year']) for x in periods)
        conflict=conflict or any(x['year']!=year for x in names)
    else:year=None
    status='conflict' if conflict else 'resolved' if year else 'unknown'
    if not valid and provided_year and not any(x['kind']=='cohort' for x in unique):
        year=provided_year
        status='provided'
    basis=dict(picked[0]) if picked and not conflict else {'kind':'provided_year' if status=='provided' else status,'year':year}
    if basis['kind']=='academic_period':basis['kind']='academic_period_end'
    if conflict:year=None
    if explicit and provided_year:
        year=provided_year
        status='manual'
        basis={'kind':'manual_year','year':year,'source':'user'}
    return {'version':VERSION,'year':year,'status':status,'basis':basis,'candidates':unique[:80],
        'confidence':'unknown' if not year else 'manual' if explicit else 'medium' if basis.get('source')=='filename' else 'high',
        'message':'使用用户明确指定的年份；自动识别依据仍保留' if status=='manual' else
            '年份证据冲突或文件包含多个学年，请按独立试卷拆分或核对年份' if conflict else
            '仅识别到入学年级，不能据此确定考试年份' if not year and any(x['kind']=='cohort' for x in unique) else
            '未识别到可靠考试日期' if not year else '学年按结束年保守分组' if basis['kind']=='academic_period_end' else '已识别年份依据'}


def edge_text(page):
    """Read all four text-layer edge strips of PyMuPDF page; return region texts including vertical writing, with no OCR or mutation."""
    import pymupdf
    r=page.rect
    strips=[('top',(r.x0,r.y0,r.x1,r.y0+r.height*.23)),('bottom',(r.x0,r.y1-r.height*.18,r.x1,r.y1)),
        ('left',(r.x0,r.y0,r.x0+r.width*.18,r.y1)),('right',(r.x1-r.width*.18,r.y0,r.x1,r.y1))]
    output=[]
    for name,rect in strips:
        text=page.get_text(clip=pymupdf.Rect(rect),sort=True)
        # Retain only nearby date lines, not another copy of exam content or student identity fields.
        lines=text.splitlines()
        keep=set()
        for i,line in enumerate(lines):
            if re.search(YEAR,unicodedata.normalize('NFKC',line)):
                keep.update(range(max(0,i-1),min(len(lines),i+3)))
        if keep:output.append({'source':'edge_text_'+name,'text':'\n'.join(lines[i] for i in sorted(keep))[:2500]})
    return output


def enrich(path,filename,pages,allow_ocr=True):
    """Return copied pages with date metadata from private path/filename; optional bounded local edge OCR supplements missing evidence. Never edit page text or call models; OCR failure is nonfatal."""
    import pymupdf
    from PIL import Image
    from .parsing import ocr_text
    result=deepcopy(pages)
    if path.suffix.lower()!='.pdf' or not result:return result
    if result[0].get('layout',{}).get('exam_date',{}).get('version')==VERSION:return result
    errors=0
    with pymupdf.open(path) as pdf:
        # Text-layer edge lookup is cheap; inspect every page to detect mixed-year bundles.
        for item in result:
            if 1<=item['page']<=len(pdf):
                item['layout']={**item.get('layout',{}),'date_regions':edge_text(pdf[item['page']-1])}
        report=assess(filename,result)
        if allow_ocr and report['status']=='unknown':
            # At most two pages, four strips each; rotate vertical margins into reading direction.
            for item in result[:2]:
                if item.get('quality_features',{}).get('blank'):continue
                page=pdf[item['page']-1]
                # A healthy digital page without embedded images already exposed its edge text.
                # Cropping it repeatedly cannot add a missing date and slows large uploads.
                if len(page.get_text().strip())>=20 and not page.get_images():continue
                if page.rect.width*page.rect.height*(200/72)**2>25_000_000:continue
                image=Image.open(BytesIO(page.get_pixmap(dpi=200).tobytes('png')))
                w,h=image.size
                strips=[('top',image.crop((0,0,w,int(h*.23)))),('bottom',image.crop((0,int(h*.82),w,h))),
                    ('left',image.crop((0,0,int(w*.18),h)).rotate(90,expand=True)),
                    ('right',image.crop((int(w*.82),0,w,h)).rotate(270,expand=True))]
                for name,crop in strips:
                    buffer=BytesIO()
                    crop.save(buffer,format='PNG')
                    try:text=ocr_text(buffer.getvalue())
                    except (ValueError,RuntimeError):
                        errors+=1
                        continue
                    item['layout']['date_regions'].append({'source':'edge_ocr_'+name,'text':text[:2500]})
                if assess(filename,result)['status']=='resolved':break
    report=assess(filename,result)
    report['ocr_empty_or_failed']=errors
    result[0]['layout']={**result[0].get('layout',{}),'exam_date':report}
    return result
